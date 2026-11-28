import os
import base64
import hashlib
from cryptography.fernet import Fernet
from fastapi import Header, HTTPException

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

async def verify_api_key(x_api_key: str | None = Header(default=None)):
    expected = get_secret_key()
    if expected and expected != "apple-trader-default-key-2026":
        if not x_api_key or x_api_key.strip() != expected:
            raise HTTPException(status_code=401, detail="API_SECRET_KEY inválida o ausente")
    return True
