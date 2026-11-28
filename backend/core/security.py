import base64
import hashlib
import json
from typing import Any, Dict
from cryptography.fernet import Fernet, InvalidToken
from fastapi import Header, HTTPException, status
from backend.core.config import settings


def _build_fernet(secret: str) -> Fernet:
    if settings.fernet_key:
        try:
            return Fernet(settings.fernet_key.encode("utf-8"))
        except Exception:
            pass
    digest = hashlib.sha256(secret.encode("utf-8")).digest()
    key = base64.urlsafe_b64encode(digest)
    return Fernet(key)


def encrypt_credentials(payload: Dict[str, Any]) -> str:
    fernet = _build_fernet(settings.api_secret_key)
    raw = json.dumps(payload, separators=(",", ":")).encode("utf-8")
    return fernet.encrypt(raw).decode("utf-8")


def decrypt_credentials(token: str) -> Dict[str, Any]:
    if not token:
        return {}
    candidates = [settings.api_secret_key, "apple-trader-default-secret-key"]
    for secret in candidates:
        try:
            fernet = _build_fernet(secret)
            decrypted = fernet.decrypt(token.encode("utf-8")).decode("utf-8")
            data = json.loads(decrypted)
            if isinstance(data, dict):
                return data
        except (InvalidToken, Exception):
            continue
    return {}


def mask_secret(value: str) -> str:
    if not value:
        return "****"
    clean = str(value).strip()
    if len(clean) <= 4:
        return "****"
    return f"{'*' * min(8, len(clean) - 4)}{clean[-4:]}"


async def verify_api_key(x_api_key: str | None = Header(default=None, alias="X-API-Key")) -> str:
    expected = (settings.api_secret_key or "").strip()
    if not expected:
        return "open-mode"
    if not x_api_key or x_api_key.strip() != expected:
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Clave API_SECRET_KEY inválida o ausente.",
        )
    return x_api_key.strip()
