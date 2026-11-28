import os
from datetime import datetime
import pytz
from motor.motor_asyncio import AsyncIOMotorClient

BOGOTA_TZ = pytz.timezone("America/Bogota")

class DatabaseManager:
    def __init__(self):
        self.client = None
        self.db = None
        self.memory_accounts: list[dict] = []
        self.memory_trades: list[dict] = []
        self.memory_logs: list[dict] = []
        self.memory_state: dict = {
            "kill_switch": False,
            "daily_pnl": 0.0,
            "daily_target": 7.0,
            "good_day_target": 14.0,
            "floor_lock": 0.0,
            "max_daily_loss": -3.50,
            "good_day_mode": False,
            "last_reset_date": datetime.now(BOGOTA_TZ).strftime("%Y-%m-%d"),
        }

    async def connect(self):
        mongo_uri = os.getenv("MONGO_URI", "").strip()
        if mongo_uri:
            try:
                self.client = AsyncIOMotorClient(mongo_uri, serverSelectionTimeoutMS=5000)
                await self.client.admin.command("ping")
                self.db = self.client.get_default_database() if "/" in mongo_uri.split("@")[-1] and len(mongo_uri.split("@")[-1].split("/")[1].split("?")[0]) > 0 else self.client["apple_trader"]
                await self.log_event("SYSTEM", "Conectado exitosamente a MongoDB Atlas")
            except Exception as e:
                self.db = None
                await self.log_event("WARNING", f"MongoDB no disponible, usando memoria persistente temporal: {e}")
        else:
            await self.log_event("INFO", "MONGO_URI no configurado; operando en modo memoria limpia")

    async def get_state(self) -> dict:
        today_str = datetime.now(BOGOTA_TZ).strftime("%Y-%m-%d")
        if self.db is not None:
            doc = await self.db.system_state.find_one({"_id": "global_state"})
            if not doc:
                doc = {"_id": "global_state", **self.memory_state}
                await self.db.system_state.insert_one(doc)
            if doc.get("last_reset_date") != today_str:
                reset_fields = {
                    "daily_pnl": 0.0,
                    "floor_lock": 0.0,
                    "good_day_mode": False,
                    "kill_switch": False,
                    "last_reset_date": today_str,
                }
                await self.db.system_state.update_one({"_id": "global_state"}, {"$set": reset_fields})
                doc.update(reset_fields)
            doc.pop("_id", None)
            return doc
        if self.memory_state.get("last_reset_date") != today_str:
            self.memory_state.update({
                "daily_pnl": 0.0,
                "floor_lock": 0.0,
                "good_day_mode": False,
                "kill_switch": False,
                "last_reset_date": today_str,
            })
        return dict(self.memory_state)

    async def update_state(self, updates: dict):
        if self.db is not None:
            await self.db.system_state.update_one({"_id": "global_state"}, {"$set": updates}, upsert=True)
        self.memory_state.update(updates)

    async def list_accounts(self) -> list[dict]:
        if self.db is not None:
            cursor = self.db.accounts.find({})
            items = []
            async for doc in cursor:
                doc["id"] = str(doc.pop("_id"))
                items.append(doc)
            return items
        return list(self.memory_accounts)

    async def save_account(self, account_doc: dict) -> dict:
        if self.db is not None:
            res = await self.db.accounts.insert_one(account_doc)
            account_doc["id"] = str(res.inserted_id)
            account_doc.pop("_id", None)
            return account_doc
        account_doc["id"] = f"acc_{len(self.memory_accounts)+1}_{int(datetime.now().timestamp())}"
        self.memory_accounts.append(account_doc)
        return account_doc

    async def toggle_account(self, account_id: str, enabled: bool):
        from bson import ObjectId
        if self.db is not None:
            await self.db.accounts.update_one({"_id": ObjectId(account_id)}, {"$set": {"enabled": enabled}})
        for acc in self.memory_accounts:
            if acc.get("id") == account_id:
                acc["enabled"] = enabled

    async def delete_account(self, account_id: str):
        from bson import ObjectId
        if self.db is not None:
            await self.db.accounts.delete_one({"_id": ObjectId(account_id)})
        self.memory_accounts = [a for a in self.memory_accounts if a.get("id") != account_id]

    async def record_trade(self, trade: dict):
        trade["timestamp"] = datetime.now(BOGOTA_TZ).isoformat()
        if self.db is not None:
            await self.db.trades.insert_one(dict(trade))
        self.memory_trades.insert(0, trade)
        self.memory_trades = self.memory_trades[:200]

    async def list_trades(self, limit: int = 50) -> list[dict]:
        if self.db is not None:
            cursor = self.db.trades.find({}).sort("timestamp", -1).limit(limit)
            items = []
            async for doc in cursor:
                doc["id"] = str(doc.pop("_id"))
                items.append(doc)
            return items
        return self.memory_trades[:limit]

    async def log_event(self, level: str, message: str):
        entry = {
            "time": datetime.now(BOGOTA_TZ).strftime("%H:%M:%S"),
            "level": level,
            "message": message,
        }
        self.memory_logs.insert(0, entry)
        self.memory_logs = self.memory_logs[:100]
        if self.db is not None:
            try:
                await self.db.logs.insert_one(dict(entry))
            except Exception:
                pass

db_manager = DatabaseManager()
