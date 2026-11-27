from typing import Any, Dict, List, Optional
from motor.motor_asyncio import AsyncIOMotorClient
from app.config.settings import MONGO_URI, MONGO_DB_NAME

_client: Optional[AsyncIOMotorClient] = None
_db = None

memory_accounts: List[Dict[str, Any]] = []
memory_trades: List[Dict[str, Any]] = []
memory_ml_metrics: Dict[str, Any] = {
    "mode": "observation",
    "samples": 0,
    "required": 20,
    "last_trained_at": None,
}
memory_system_state: Dict[str, Any] = {
    "kill_switch": False,
    "bot_enabled": True,
    "last_nightly_backtest": None,
}


async def connect_db():
    global _client, _db
    if not MONGO_URI:
        _db = None
        return None
    try:
        _client = AsyncIOMotorClient(MONGO_URI, serverSelectionTimeoutMS=5000)
        await _client.admin.command("ping")
        _db = _client[MONGO_DB_NAME]
        await _db.trades.create_index([("created_at", -1)])
        await _db.trades.create_index([("symbol", 1), ("result", 1)])
        await _db.trades.create_index([("status", 1)])
        await _db.accounts.create_index([("created_at", -1)])
        return _db
    except Exception as exc:
        print(f"[DB] Advertencia: no se pudo conectar a MongoDB Atlas ({exc}). Usando memoria temporal.")
        _db = None
        return None


def get_db():
    return _db
