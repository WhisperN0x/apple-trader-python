import base64
import hashlib
import json
from typing import Any, Dict
from cryptography.fernet import Fernet, InvalidToken
from fastapi import Header, HTTPException, status
from backend.core.config import settings


def _candidate_fernets() -> list[Fernet]:
    fernets: list[Fernet] = []
    if settings.fernet_key:
        try:
            fernets.append(Fernet(settings.fernet_key.encode("utf-8")))
        except Exception:
            pass
    secrets = [
        settings.api_secret_key,
        "apple-trader-default-secret-key",
        "universal-multi-trader-secret-key",
        "apple_trader_secret_key",
    ]
    for sec in secrets:
        if not sec:
            continue
        try:
            digest = hashlib.sha256(sec.encode("utf-8")).digest()
            fernets.append(Fernet(base64.urlsafe_b64encode(digest)))
        except Exception:
            continue
    return fernets


def encrypt_credentials(payload: Dict[str, Any]) -> str:
    fernets = _candidate_fernets()
    fernet = fernets[0]
    raw = json.dumps(payload, separators=(",", ":")).encode("utf-8")
    return fernet.encrypt(raw).decode("utf-8")


def decrypt_credentials(token: str) -> Dict[str, Any]:
    if not token:
        return {}
    if isinstance(token, dict):
        return token
    for fernet in _candidate_fernets():
        try:
            decrypted = fernet.decrypt(str(token).encode("utf-8")).decode("utf-8")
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
