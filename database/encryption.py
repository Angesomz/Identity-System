"""
database/encryption.py — Authenticated encryption for metadata and facial templates (Fernet)

Rules:
- On invalid or missing ENCRYPTION_KEY: raises a RuntimeError at startup.
  NEVER silently falls back to a random key — that would render all previously
  encrypted records permanently unreadable after a server restart.
- Fernet = AES-128-CBC + HMAC-SHA256 with authenticated encryption (tamper-proof).
- Key must be a URL-safe base64-encoded 32-byte string (Fernet.generate_key() output).
  Generate with: python -c "from cryptography.fernet import Fernet; print(Fernet.generate_key().decode())"
"""
import logging
from cryptography.fernet import Fernet, InvalidToken

logger = logging.getLogger(__name__)


class EncryptionService:
    """
    Thread-safe Fernet encryption service.
    Fernet is inherently stateless and thread-safe for concurrent reads.
    """

    def __init__(self, key: str):
        """
        Args:
            key: URL-safe base64-encoded 32-byte Fernet key (str or bytes).
        Raises:
            RuntimeError: If the key is invalid. This is intentional: a wrong
                          key should crash the application on startup, not silently
                          generate a new ephemeral key and destroy all stored data.
        """
        if not key or key.startswith("CHANGE_THIS"):
            raise RuntimeError(
                "[EncryptionService] ENCRYPTION_KEY is not configured. "
                "Set a valid Fernet key in your .env file.\n"
                "Generate one with: python -c \"from cryptography.fernet import Fernet; print(Fernet.generate_key().decode())\""
            )
        try:
            key_bytes = key.encode("utf-8") if isinstance(key, str) else key
            self.cipher = Fernet(key_bytes)
            logger.info("[EncryptionService] Fernet cipher initialised successfully.")
        except (ValueError, Exception) as exc:
            raise RuntimeError(
                f"[EncryptionService] Invalid ENCRYPTION_KEY format: {exc}\n"
                "The key must be a URL-safe base64-encoded 32-byte string."
            ) from exc

    def encrypt(self, plaintext: bytes) -> bytes:
        """
        Encrypt raw bytes. Returns Fernet token (authenticated ciphertext).
        Raises ValueError if plaintext is empty.
        """
        if not plaintext:
            raise ValueError("Cannot encrypt empty bytes.")
        return self.cipher.encrypt(plaintext)

    def decrypt(self, token: bytes) -> bytes:
        """
        Decrypt a Fernet token. Returns plaintext bytes.
        Raises cryptography.fernet.InvalidToken if the token has been tampered
        with, is malformed, or was encrypted with a different key.
        """
        try:
            return self.cipher.decrypt(token)
        except InvalidToken as exc:
            logger.error("[EncryptionService] Decryption failed — invalid token or wrong key.")
            raise ValueError("Decryption failed: token is invalid or key mismatch.") from exc

    def encrypt_str(self, plaintext: str, encoding: str = "utf-8") -> bytes:
        """Convenience: encrypt a string, return Fernet token bytes."""
        return self.encrypt(plaintext.encode(encoding))

    def decrypt_str(self, token: bytes, encoding: str = "utf-8") -> str:
        """Convenience: decrypt a Fernet token, return decoded string."""
        return self.decrypt(token).decode(encoding)


# ---------------------------------------------------------------------------
# Module-level singleton factory — imported by engine.py and main.py
# ---------------------------------------------------------------------------

_service: "EncryptionService | None" = None


def get_encryption_service() -> EncryptionService:
    """
    Returns a process-wide singleton EncryptionService.
    Crashes on startup if ENCRYPTION_KEY is invalid — by design.
    """
    global _service
    if _service is None:
        from configs.settings import get_settings
        settings = get_settings()
        _service = EncryptionService(settings.ENCRYPTION_KEY)
    return _service
