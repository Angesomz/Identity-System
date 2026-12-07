from pydantic_settings import BaseSettings, SettingsConfigDict
from pydantic import Field, model_validator
from functools import lru_cache
from typing import Optional


class Settings(BaseSettings):
    # System Info
    APP_NAME: str = "INSA Identity System"
    ENV: str = "development"
    DEBUG: bool = True

    # Database
    DATABASE_URL: str = "sqlite:///./insa_identity.db"
    DB_POOL_SIZE: int = 10
    DB_MAX_OVERFLOW: int = 20
    DB_POOL_TIMEOUT: int = 30

    # Redis (Rate limiter & session cache)
    REDIS_URL: str = "redis://localhost:6379/0"

    # -------------------------------------------------------------------------
    # Cryptographic Secrets — MUST be overridden in production via .env
    # SECRET_KEY:       JWT signing key. Generate with: openssl rand -hex 32
    # REFRESH_SECRET:   Separate key for refresh tokens to allow rotation.
    # ENCRYPTION_KEY:   Fernet key. Generate with: python -c "from cryptography.fernet import Fernet; print(Fernet.generate_key().decode())"
    # -------------------------------------------------------------------------
    SECRET_KEY: str = "CHANGE_THIS_IN_PRODUCTION_SECRET_KEY_32B"
    REFRESH_SECRET_KEY: str = "CHANGE_THIS_REFRESH_KEY_ALSO_32_BYTES"
    ALGORITHM: str = "HS256"
    ACCESS_TOKEN_EXPIRE_MINUTES: int = 60
    REFRESH_TOKEN_EXPIRE_DAYS: int = 7
    ENCRYPTION_KEY: str = "CHANGE_THIS_TO_A_VALID_FERNET_BASE64_KEY="

    # -------------------------------------------------------------------------
    # User Credentials are now stored in the system_users DB table.
    # Use scripts/seed_users.py to provision operator/admin/auditor accounts.
    # Do NOT add credential fields here — it defeats the RBAC DB model.
    # -------------------------------------------------------------------------

    # -------------------------------------------------------------------------
    # National Identity Registry Adapter
    # "local"  → query the local UserIdentity DB table (dev / default)
    # "fayda"  → call the Ethiopian Fayda National ID REST API
    # Set FAYDA_API_BASE_URL + FAYDA_API_KEY in .env to enable Fayda mode.
    # -------------------------------------------------------------------------
    NATIONAL_REGISTRY_ADAPTER: str = "local"
    FAYDA_API_BASE_URL: Optional[str] = None
    FAYDA_API_KEY: Optional[str] = None

    # -------------------------------------------------------------------------
    # Rate Limiting — stricter limits for biometric endpoints
    # -------------------------------------------------------------------------
    RATE_LIMIT_GLOBAL: int = 100          # general endpoints: req/min
    RATE_LIMIT_BIOMETRIC: int = 20        # enroll/identify/verify: req/min per IP
    RATE_LIMIT_VERIFY: int = 5            # dedicated stricter 1:1 verify limit

    # Vector Search
    VECTOR_DIMENSION: int = 512
    NUM_SHARDS: int = 3

    # Service Thresholds
    MATCH_THRESHOLD: float = 0.40
    IDENTIFY_ACCEPT: float = Field(0.55, gt=0, le=1)
    VERIFY_ACCEPT: float = Field(0.55, gt=0, le=1)
    IDENTIFY_MARGIN: float = Field(0.05, gt=0, le=1)
    ALLOW_EXTERNAL_OCR: bool = False
    CORS_ORIGINS: list[str] = ["http://localhost:5173", "http://127.0.0.1:5173"]
    REQUIRE_LIVE_CAPTURE: bool = False

    @model_validator(mode="after")
    def validate_policy(self):
        if not 0 < self.MATCH_THRESHOLD < min(self.VERIFY_ACCEPT, self.IDENTIFY_ACCEPT):
            raise ValueError("Review threshold must be positive and below both acceptance thresholds")
        if any(not key.strip() for key in (self.SECRET_KEY, self.REFRESH_SECRET_KEY)):
            raise ValueError("Set access and refresh signing keys")
        if self.ENV == "production" and any(
            len(key) < 32 or key.startswith("CHANGE_THIS")
            for key in (self.SECRET_KEY, self.REFRESH_SECRET_KEY)
        ):
            raise ValueError("Production requires strong signing keys")
        if self.ENV == "production" and self.SECRET_KEY == self.REFRESH_SECRET_KEY:
            raise ValueError("Use separate access and refresh signing keys")
        return self

    LIVENESS_THRESHOLD: float = 0.90

    # OCR / Document Scanning
    GEMINI_API_KEY: Optional[str] = None

    model_config = SettingsConfigDict(env_file=".env", extra="ignore")


@lru_cache()
def get_settings():
    return Settings()
