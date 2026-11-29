import uuid
from datetime import datetime, timezone
from typing import Any, Dict, List, Optional
from motor.motor_asyncio import AsyncIOMotorClient
from app.core.config import settings


class MemoryCollection:
    def __init__(self):
        self.docs: List[Dict[str, Any]] = []

    async def find_all(self) -> List[Dict[str, Any]]:
        return [dict(d) for d in self.docs]

    async def find_one(self, query: Dict[str, Any]) -> Optional[Dict[str, Any]]:
        for d in self.docs:
            if all(d.get(k) == v for k, v in query.items()):
                return dict(d)
        return None

    async def insert_one(self, doc: Dict[str, Any]) -> Dict[str, Any]:
        item = dict(doc)
        item.setdefault("id", str(uuid.uuid4()))
        self.docs.append(item)
        return dict(item)

    async def update_one(self, query: Dict[str, Any], updates: Dict[str, Any]) -> bool:
        for d in self.docs:
            if all(d.get(k) == v for k, v in query.items()):
                d.update(updates)
                return True
        return False

    async def delete_one(self, query: Dict[str, Any]) -> bool:
        before = len(self.docs)
        self.docs = [d for d in self.docs if not all(d.get(k) == v for k, v in query.items())]
        return len(self.docs) < before


class DatabaseManager:
    def __init__(self):
        self.client: Optional[AsyncIOMotorClient] = None
        self.db = None
        self.mem_accounts = MemoryCollection()
        self.mem_trades = MemoryCollection()
        self.mem_chat = MemoryCollection()
        self.mem_settings = MemoryCollection()

    async def connect(self):
        if settings.MONGO_URI:
            try:
                self.client = AsyncIOMotorClient(settings.MONGO_URI, serverSelectionTimeoutMS=5000)
                self.db = self.client[settings.MONGO_DB_NAME]
                await self.client.admin.command("ping")
            except Exception:
                self.client = None
                self.db = None

    @staticmethod
    def normalize_doc(doc: Optional[Dict[str, Any]]) -> Optional[Dict[str, Any]]:
        if not doc:
            return None
        clean = dict(doc)
        if "id" not in clean or not clean["id"]:
            raw_id = clean.get("_id")
            clean["id"] = str(raw_id) if raw_id is not None else str(uuid.uuid4())
        clean.pop("_id", None)
        return clean

    async def list_accounts(self) -> List[Dict[str, Any]]:
        if self.db is not None:
            cursor = self.db.accounts.find({})
            items = []
            async for doc in cursor:
                norm = self.normalize_doc(doc)
                if norm:
                    items.append(norm)
            return items
        return [self.normalize_doc(d) for d in await self.mem_accounts.find_all()]

    async def get_account(self, account_id: str) -> Optional[Dict[str, Any]]:
        accounts = await self.list_accounts()
        for acc in accounts:
            if acc.get("id") == account_id:
                return acc
        return None

    async def save_account(self, account: Dict[str, Any]) -> Dict[str, Any]:
        account.setdefault("id", str(uuid.uuid4()))
        account.setdefault("created_at", datetime.now(timezone.utc).isoformat())
        if self.db is not None:
            await self.db.accounts.update_one({"id": account["id"]}, {"$set": account}, upsert=True)
            return self.normalize_doc(account)
        updated = await self.mem_accounts.update_one({"id": account["id"]}, account)
        if not updated:
            await self.mem_accounts.insert_one(account)
        return self.normalize_doc(account)

    async def update_account(self, account_id: str, updates: Dict[str, Any]) -> Optional[Dict[str, Any]]:
        acc = await self.get_account(account_id)
        if not acc:
            return None
        acc.update(updates)
        return await self.save_account(acc)

    async def delete_account(self, account_id: str) -> bool:
        if self.db is not None:
            res = await self.db.accounts.delete_one({"id": account_id})
            return res.deleted_count > 0
        return await self.mem_accounts.delete_one({"id": account_id})

    async def list_trades(self, limit: int = 100) -> List[Dict[str, Any]]:
        if self.db is not None:
            cursor = self.db.trades.find({}).sort("timestamp", -1).limit(limit)
            items = []
            async for doc in cursor:
                norm = self.normalize_doc(doc)
                if norm:
                    items.append(norm)
            return items
        all_t = [self.normalize_doc(d) for d in await self.mem_trades.find_all()]
        return list(reversed(all_t))[:limit]

    async def add_trade(self, trade: Dict[str, Any]) -> Dict[str, Any]:
        trade.setdefault("id", str(uuid.uuid4()))
        trade.setdefault("timestamp", datetime.now(timezone.utc).isoformat())
        if self.db is not None:
            await self.db.trades.insert_one(dict(trade))
            return self.normalize_doc(trade)
        return await self.mem_trades.insert_one(trade)

    async def get_bot_state(self) -> Dict[str, Any]:
        default_state = {
            "id": "global_bot_state",
            "is_running": False,
            "pause_reason": "En espera: presiona 'Operar Bot Ahora' en el panel principal o en tu cuenta para iniciar el escaneo.",
            "daily_target_usd": 7.0,
            "daily_stop_loss_usd": -3.5,
            "good_day_target_usd": 14.0,
            "sl_percent": settings.DEFAULT_SL_PERCENT,
            "tp_percent": settings.DEFAULT_TP_PERCENT,
            "risk_per_trade_usd": 2.0,
            "min_ml_confidence": 0.58,
            "use_neural_core": True,
            "selected_symbol": "AAPL",
            "watchlist": ["AAPL", "NVDA", "BTC/USD", "ETH/USD", "EUR_USD", "XAU_USD"],
            "last_scan_at": None,
            "last_signal_summary": "Sin escaneos ejecutados aún.",
        }
        if self.db is not None:
            doc = await self.db.settings.find_one({"id": "global_bot_state"})
            if doc:
                merged = dict(default_state)
                merged.update(self.normalize_doc(doc))
                return merged
            await self.db.settings.insert_one(dict(default_state))
            return default_state
        doc = await self.mem_settings.find_one({"id": "global_bot_state"})
        if doc:
            merged = dict(default_state)
            merged.update(doc)
            return merged
        await self.mem_settings.insert_one(dict(default_state))
        return default_state

    async def update_bot_state(self, updates: Dict[str, Any]) -> Dict[str, Any]:
        state = await self.get_bot_state()
        state.update(updates)
        if self.db is not None:
            await self.db.settings.update_one({"id": "global_bot_state"}, {"$set": state}, upsert=True)
        else:
            await self.mem_settings.update_one({"id": "global_bot_state"}, state)
        return state

    async def save_chat_message(self, role: str, content: str, meta: Optional[Dict[str, Any]] = None):
        msg = {
            "id": str(uuid.uuid4()),
            "role": role,
            "content": content,
            "meta": meta or {},
            "timestamp": datetime.now(timezone.utc).isoformat(),
        }
        if self.db is not None:
            await self.db.chat_history.insert_one(dict(msg))
        else:
            await self.mem_chat.insert_one(msg)

    async def get_chat_history(self, limit: int = 20) -> List[Dict[str, Any]]:
        if self.db is not None:
            cursor = self.db.chat_history.find({}).sort("timestamp", -1).limit(limit)
            items = []
            async for doc in cursor:
                norm = self.normalize_doc(doc)
                if norm:
                    items.append(norm)
            return list(reversed(items))
        msgs = [self.normalize_doc(d) for d in await self.mem_chat.find_all()]
        return msgs[-limit:]


db_manager = DatabaseManager()
