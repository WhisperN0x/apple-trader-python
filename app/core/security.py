import os
import base64
import hashlib
from cryptography.fernet import Fernet

def get_secret_key() -> str:
    return os.getenv("API_SECRET_KEY", "apple-trader-default-key-2026").strip()

def _derive_fernet_key(secret: str) -> bytes:
    digest = hashlib.sha256(secret.encode("utf-8")).digest()
    return base64.urlsafe_b64encode(digest)

def encrypt_credential(plain_text: str) -> str:
    if not plain_text:
        return ""
    f = Fernet(_derive_fernet_key(get_secret_key()))
    return f.encrypt(plain_text.encode("utf-8")).decode("utf-8")

def decrypt_credential(cipher_text: str) -> str:
    if not cipher_text:
        return ""
    f = Fernet(_derive_fernet_key(get_secret_key()))
    return f.decrypt(cipher_text.encode("utf-8")).decode("utf-8")
