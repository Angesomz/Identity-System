import logging
from abc import ABC, abstractmethod
from dataclasses import dataclass, field
from typing import Optional
import json

from fastapi import HTTPException
from urllib.parse import quote
import httpx
from sqlalchemy.orm import Session

from configs.settings import get_settings
from services.identity_resolver.identifiers import find_identity, canonical_id
from database.encryption import get_encryption_service
from database.models import FaceTemplate

logger   = logging.getLogger(__name__)
settings = get_settings()


# ─── Data Contract ────────────────────────────────────────────────────────────

@dataclass
class RegistryRecord:
    """Normalised identity record returned by all registry adapters."""
    national_id:   str
    full_name:     Optional[str]     = None
    date_of_birth: Optional[str]     = None
    sex:           Optional[str]     = None
    nationality:   Optional[str]     = None
    is_enrolled:   bool              = False
    is_active:     bool              = True
    template_available: bool             = False
    source:        str               = "local_db"
    metadata:      dict              = field(default_factory=dict)


# ─── Abstract Base ────────────────────────────────────────────────────────────

class NationalRegistryAdapter(ABC):
    """Abstract interface that every registry adapter must implement."""

    @abstractmethod
    async def lookup(self, national_id: str) -> Optional[RegistryRecord]:
        """
        Resolve a National ID to a RegistryRecord.
        Returns None if the ID is completely unknown (404-equivalent).
        """
        ...


# ─── Adapter 1: Local DB (used today) ────────────────────────────────────────

class LocalDBAdapter(NationalRegistryAdapter):
    """
    Queries the local UserIdentity SQLAlchemy table.
    Used in development and before the Fayda API is accessible.

    Decrypts the Fernet-encrypted metadata_blob to expose all
    OCR-extracted fields (DOB, sex, nationality, document_type, etc.)
    """

    def __init__(self, db: Session):
        self._db  = db
        self._enc = get_encryption_service()

    async def lookup(self, national_id: str) -> Optional[RegistryRecord]:
        identity = find_identity(self._db, national_id)

        if identity is None:
            return None

        # Decrypt the metadata blob stored at enrollment time
        meta: dict = {}
        if identity.metadata_blob:
            try:
                raw = self._enc.decrypt(identity.metadata_blob)
                meta = json.loads(raw) if raw else {}
            except Exception as exc:
                logger.warning(f"[Registry/LocalDB] metadata decrypt failed: {exc}")

        record = RegistryRecord(
            national_id   = identity.national_id,
            full_name     = identity.full_name,
            date_of_birth = meta.get("date_of_birth"),
            sex           = meta.get("sex"),
            nationality   = meta.get("nationality"),
            is_enrolled   = True,
            is_active     = identity.is_active,
            template_available = self._db.get(FaceTemplate, identity.id) is not None,
            source        = "local_db",
            metadata      = meta,
        )


        return record


# ─── Adapter 2: Fayda API (future-ready stub) ─────────────────────────────────

class FaydaAPIAdapter(NationalRegistryAdapter):
    """
    Connects to the Ethiopian Fayda National ID REST API.

    CURRENT STATUS: Stub — the Fayda API is not yet publicly accessible.
    When the API becomes available:
      1. Set FAYDA_API_BASE_URL=https://api.fayda.gov.et/v1  in .env
      2. Set FAYDA_API_KEY=<your_api_key>  in .env
      3. Set NATIONAL_REGISTRY_ADAPTER=fayda  in .env
    No code changes required.

    Configuration and availability failures are surfaced explicitly.
    """

    FAYDA_LOOKUP_PATH = "/identity/lookup/{national_id}"

    def __init__(self, db: Session):
        self._local = LocalDBAdapter(db)
        self._base_url = settings.FAYDA_API_BASE_URL
        self._api_key  = settings.FAYDA_API_KEY

    async def lookup(self, national_id: str) -> Optional[RegistryRecord]:
        # ── Fallback if not yet configured ───────────────────────────────
        if not self._api_key or not self._base_url:
            raise HTTPException(503, "National registry is not configured.")

        # ── Live Fayda API call ───────────────────────────────────────────
        url = self._base_url.rstrip("/") + self.FAYDA_LOOKUP_PATH.format(
            national_id=quote(national_id, safe="")
        )
        headers = {
            "Authorization": f"Bearer {self._api_key}",
            "Accept":        "application/json",
            "X-Client-ID":   "INSA-IDS-v2",
        }

        try:
            async with httpx.AsyncClient(timeout=10.0) as client:
                resp = await client.get(url, headers=headers)

            if resp.status_code == 404:
                return None

            resp.raise_for_status()
            data = resp.json()

            if not isinstance(data.get("national_id"), str) or canonical_id(data["national_id"]) != national_id:
                raise ValueError("Registry returned a different or missing identity")
            local = await self._local.lookup(national_id)
            return RegistryRecord(
                national_id   = national_id,
                full_name     = data.get("full_name"),
                date_of_birth = data.get("date_of_birth"),
                sex           = data.get("sex"),
                nationality   = data.get("nationality"),
                is_enrolled   = local is not None,
                is_active     = bool(local and local.is_active and data.get("is_active") is True),
                template_available = bool(local and local.template_available),
                source        = "fayda_registry",
                metadata      = data.get("metadata", {}),
            )

        except (ValueError, httpx.HTTPError, AttributeError) as exc:
            raise HTTPException(503, "National registry unavailable or returned an invalid record.") from exc


# ─── Factory ─────────────────────────────────────────────────────────────────

def get_registry_adapter(db: Session) -> NationalRegistryAdapter:
    """
    Factory: returns the correct adapter based on settings.NATIONAL_REGISTRY_ADAPTER.

    "local"  → LocalDBAdapter   (default, used in development)
    "fayda"  → FaydaAPIAdapter
    """
    adapter_name = (settings.NATIONAL_REGISTRY_ADAPTER or "local").lower()

    if adapter_name == "fayda":
        logger.debug("[Registry] Using FaydaAPIAdapter")
        return FaydaAPIAdapter(db)

    logger.debug("[Registry] Using LocalDBAdapter")
    return LocalDBAdapter(db)
