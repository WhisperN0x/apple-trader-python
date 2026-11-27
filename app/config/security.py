import base64
import hashlib
from cryptography.fernet import Fernet
from app.config.settings import API_SECRET_KEY


def _build_fernet() -> Fernet:
    digest = hashlib.sha256(API_SECRET_KEY.encode("utf-8")).digest()
    key = base64.urlsafe_b64encode(digest)
    return Fernet(key)


def encrypt_secret(plain_text: str) -> str:
    if not plain_text:
        return ""
    return _build_fernet().encrypt(plain_text.encode("utf-8")).decode("utf-8")


def decrypt_secret(cipher_text: str) -> str:
    if not cipher_text:
        return ""
    try:
        return _build_fernet().decrypt(cipher_text.encode("utf-8")).decode("utf-8")
    except Exception:
        return cipher_text


def mask_secret(plain_text: str) -> str:
    if not plain_text:
        return "••••••••"
    if len(plain_text) <= 6:
        return "•" * len(plain_text)
    return f"{plain_text[:3]}••••{plain_text[-3:]}"
