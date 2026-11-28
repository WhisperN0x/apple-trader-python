from typing import Any, Dict, List, Optional
from motor.motor_asyncio import AsyncIOMotorClient
from app.config.settings import MONGO_DB_NAME, MONGO_URI

_client: Optional[AsyncIOMotorClient] = None
_db = None

memory_accounts: List[Dict[str, Any]] = []
memory_trades: List[Dict[str, Any]] = []
memory_state: Dict[str, Any] = {}
memory_psych_logs: List[Dict[str, Any]] = []


async def connect_db():
    global _client, _db
    if not MONGO_URI:
        return None
    try:
        _client = AsyncIOMotorClient(MONGO_URI, serverSelectionTimeoutMS=5000)
        await _client.admin.command("ping")
        _db = _client[MONGO_DB_NAME]
        return _db
    except Exception:
        _client = None
        _db = None
        return None


def get_db():
    return _db
