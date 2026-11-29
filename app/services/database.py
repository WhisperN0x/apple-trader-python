import os
from typing import Optional
from motor.motor_asyncio import AsyncIOMotorClient

MONGO_URI = os.getenv("MONGO_URI", "")
_client: Optional[AsyncIOMotorClient] = None
_db = None

DEFAULT_BOT_STATE = {
    "is_running": False,
    "direct_execution_enabled": False,
    "daily_pnl": 0.0,
    "peak_daily_pnl": 0.0,
    "trailing_floor": -3.50,
    "daily_target": 7.00,
    "max_daily_loss": -3.50,
    "trailing_lock_ratio": 0.70,
    "min_neural_confidence": 0.62,
    "max_concurrent_trades": 3,
    "max_per_correlation_group": 1,
    "break_even_r": 1.2,
    "replication_mode": "PROPORTIONAL",
    "macro_filter_enabled": True,
}

MEMORY_STORE = {
    "accounts": [],
    "assets": [],
    "trades": [],
    "bot_state": dict(DEFAULT_BOT_STATE),
}


async def get_db():
    global _client, _db
    if not MONGO_URI:
        return None
    if _db is None:
        _client = AsyncIOMotorClient(MONGO_URI, serverSelectionTimeoutMS=4000)
        _db = _client.get_default_database("apple_trader")
    return _db
