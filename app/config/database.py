from typing import Any, Dict, List, Optional
from motor.motor_asyncio import AsyncIOMotorClient, AsyncIOMotorDatabase
from app.config.settings import MONGO_URI, MONGO_DB_NAME

_client: Optional[AsyncIOMotorClient] = None
_db: Optional[AsyncIOMotorDatabase] = None

memory_accounts: List[Dict[str, Any]] = []
memory_trades: List[Dict[str, Any]] = []
memory_promotions: List[Dict[str, Any]] = []
memory_bot_state: Dict[str, Any] = {}


async def connect_db() -> Optional[AsyncIOMotorDatabase]:
    global _client, _db
    if not MONGO_URI:
        return None
    try:
        _client = AsyncIOMotorClient(MONGO_URI, serverSelectionTimeoutMS=5000)
        _db = _client[MONGO_DB_NAME]
        await _client.admin.command("ping")
        return _db
    except Exception as exc:
        print(f"[DB] Fallback a memoria por error conectando a MongoDB: {exc}")
        _db = None
        return None


def get_db() -> Optional[AsyncIOMotorDatabase]:
    return _db
