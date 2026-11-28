import base64
import hashlib
from cryptography.fernet import Fernet


class FernetCipherService:
    """Servicio de cifrado simétrico Fernet (AES-256) para datos sensibles."""

    def __init__(self, secret_key: str) -> None:
        self._fernet = Fernet(self._normalize_key(secret_key))

    @staticmethod
    def _normalize_key(raw_key: str) -> bytes:
        if raw_key:
            try:
                decoded = base64.urlsafe_b64decode(raw_key.encode("utf-8"))
                if len(decoded) == 32:
                    return raw_key.encode("utf-8")
            except Exception:
                pass
        digest = hashlib.sha256((raw_key or "apple-trader-fallback-key").encode("utf-8")).digest()
        return base64.urlsafe_b64encode(digest)

    def encrypt_text(self, plain_text: str) -> str:
        if not plain_text:
            return ""
        return self._fernet.encrypt(plain_text.encode("utf-8")).decode("utf-8")

    def decrypt_text(self, cipher_text: str) -> str:
        if not cipher_text:
            return ""
        return self._fernet.decrypt(cipher_text.encode("utf-8")).decode("utf-8")
