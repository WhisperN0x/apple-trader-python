import base64
import hashlib
from cryptography.fernet import Fernet
from app.config.settings import VAULT_MASTER_KEY


def _get_fernet() -> Fernet:
    digest = hashlib.sha256(VAULT_MASTER_KEY.encode("utf-8")).digest()
    return Fernet(base64.urlsafe_b64encode(digest))


def encrypt_secret(plain_text: str) -> str:
    if not plain_text:
        return ""
    return _get_fernet().encrypt(plain_text.encode("utf-8")).decode("utf-8")


def decrypt_secret(cipher_text: str) -> str:
    if not cipher_text:
        return ""
    try:
        return _get_fernet().decrypt(cipher_text.encode("utf-8")).decode("utf-8")
    except Exception:
        return cipher_text
