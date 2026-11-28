import base64
import hashlib
from cryptography.fernet import Fernet
from app.config.settings import API_SECRET_KEY, FERNET_KEY


def _get_cipher() -> Fernet:
    if FERNET_KEY:
        return Fernet(FERNET_KEY.encode("utf-8"))
    derived = base64.urlsafe_b64encode(hashlib.sha256(API_SECRET_KEY.encode("utf-8")).digest())
    return Fernet(derived)


def encrypt_secret(plain_text: str) -> str:
    if not plain_text:
        return ""
    return _get_cipher().encrypt(plain_text.encode("utf-8")).decode("utf-8")


def decrypt_secret(cipher_text: str) -> str:
    if not cipher_text:
        return ""
    return _get_cipher().decrypt(cipher_text.encode("utf-8")).decode("utf-8")
