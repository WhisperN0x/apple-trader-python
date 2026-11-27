import base64
import hashlib
from typing import Optional
from cryptography.fernet import Fernet, InvalidToken
from app.config.settings import API_SECRET_KEY, FERNET_KEY


def _build_fernet() -> Fernet:
    if FERNET_KEY:
        try:
            key_bytes = FERNET_KEY.encode("utf-8")
            Fernet(key_bytes)
            return Fernet(key_bytes)
        except Exception:
            digest = hashlib.sha256(FERNET_KEY.encode("utf-8")).digest()
            return Fernet(base64.urlsafe_b64encode(digest))
    digest = hashlib.sha256(API_SECRET_KEY.encode("utf-8")).digest()
    return Fernet(base64.urlsafe_b64encode(digest))


_CIPHER = _build_fernet()


def encrypt_secret(plaintext: Optional[str]) -> str:
    if not plaintext:
        return ""
    if plaintext.startswith("gAAAAAB"):
        return plaintext
    return _CIPHER.encrypt(plaintext.encode("utf-8")).decode("utf-8")


def decrypt_secret(ciphertext: Optional[str]) -> str:
    if not ciphertext:
        return ""
    try:
        return _CIPHER.decrypt(ciphertext.encode("utf-8")).decode("utf-8")
    except InvalidToken:
        return ciphertext
