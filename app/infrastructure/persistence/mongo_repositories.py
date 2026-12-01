from datetime import datetime, timezone
from typing import Any, Dict, List
import uuid

try:
    from motor.motor_asyncio import AsyncIOMotorClient
except ImportError:
    AsyncIOMotorClient = None


class MongoConnectionManager:
    def __init__(self, mongo_uri: str, db_name: str):
        self.mongo_uri = mongo_uri
        self.db_name = db_name
        self.client = None
        self.db = None
        self._memory: Dict[str, List[Dict[str, Any]]] = {
            "accounts": [],
            "trades": [],
            "bot_state": [],
            "chat_history": [],
        }

    async def connect(self):
        if self.mongo_uri and AsyncIOMotorClient is not None:
            try:
                self.client = AsyncIOMotorClient(self.mongo_uri, serverSelectionTimeoutMS=4000)
                await self.client.admin.command("ping")
                self.db = self.client[self.db_name]
            except Exception:
                self.db = None


class MongoAccountRepository:
    def __init__(self, conn: MongoConnectionManager):
        self.conn = conn

    async def list_accounts(self) -> List[Dict[str, Any]]:
        if self.conn.db is not None:
            cursor = self.conn.db["accounts"].find({}, {"_id": 0})
            return await cursor.to_list(length=100)
        return list(self.conn._memory["accounts"])

    async def save_account(self, account_doc: Dict[str, Any]) -> Dict[str, Any]:
        account_doc.setdefault("id", f"acc_{uuid.uuid4().hex[:10]}")
        if self.conn.db is not None:
            await self.conn.db["accounts"].update_one(
                {"id": account_doc["id"]}, {"$set": account_doc}, upsert=True
            )
        else:
            self.conn._memory["accounts"] = [
                a for a in self.conn._memory["accounts"] if a.get("id") != account_doc["id"]
            ]
            self.conn._memory["accounts"].append(account_doc)
        return account_doc

    async def delete_account(self, account_id: str) -> bool:
        if self.conn.db is not None:
            res = await self.conn.db["accounts"].delete_one({"id": account_id})
            return res.deleted_count > 0
        before = len(self.conn._memory["accounts"])
        self.conn._memory["accounts"] = [
            a for a in self.conn._memory["accounts"] if a.get("id") != account_id
        ]
        return len(self.conn._memory["accounts"]) < before

    async def update_balances(self, account_id: str, equity: float, free_balance: float, in_use: float, latency_ms: int):
        now_utc_day = datetime.now(timezone.utc).strftime("%Y-%m-%d")
        accounts = await self.list_accounts()
        for acc in accounts:
            if acc.get("id") == account_id:
                if acc.get("last_utc_day") != now_utc_day or acc.get("daily_start_equity") is None:
                    acc["last_utc_day"] = now_utc_day
                    acc["daily_start_equity"] = equity
                start_eq = float(acc.get("daily_start_equity") or equity)
                daily_pnl = round(equity - start_eq, 2)
                daily_pnl_pct = round((daily_pnl / start_eq) * 100, 2) if start_eq > 0 else 0.0
                acc.update({
                    "equity": round(equity, 2),
                    "free_balance": round(free_balance, 2),
                    "in_use_balance": round(in_use, 2),
                    "daily_pnl": daily_pnl,
                    "daily_pnl_pct": daily_pnl_pct,
                    "latency_ms": latency_ms,
                })
                await self.save_account(acc)
                break


class MongoTradeRepository:
    def __init__(self, conn: MongoConnectionManager):
        self.conn = conn

    async def list_trades(self, limit: int = 100) -> List[Dict[str, Any]]:
        if self.conn.db is not None:
            cursor = self.conn.db["trades"].find({}, {"_id": 0}).sort("timestamp", -1).limit(limit)
            return await cursor.to_list(length=limit)
        return list(reversed(self.conn._memory["trades"]))[:limit]

    async def record_trade(self, trade_doc: Dict[str, Any]) -> Dict[str, Any]:
        now = datetime.now(timezone.utc)
        trade_doc.setdefault("id", f"tx_{uuid.uuid4().hex[:10]}")
        trade_doc.setdefault("date", now.strftime("%Y-%m-%d"))
        trade_doc.setdefault("time", now.strftime("%H:%M"))
        trade_doc.setdefault("timestamp", now.isoformat())
        if self.conn.db is not None:
            await self.conn.db["trades"].insert_one(dict(trade_doc))
        else:
            self.conn._memory["trades"].append(trade_doc)
        return trade_doc


class MongoBotStateRepository:
    def __init__(self, conn: MongoConnectionManager, default_sl: float = 1.5, default_tp: float = 3.0):
        self.conn = conn
        self.default_sl = default_sl
        self.default_tp = default_tp

    def _initial_doc(self) -> Dict[str, Any]:
        now = datetime.now(timezone.utc)
        return {
            "key": "singleton",
            "active": False,
            "scan_speed": "15s Ciclo Autónomo (AsyncIOScheduler)",
            "risk_mode": f"SMC + ML • SL {self.default_sl}% / TP {self.default_tp}%",
            "strategy_name": "Apple Trader SMC Multi-Timeframe + Hybrid Neural Engine",
            "last_heartbeat": now.isoformat(),
            "last_activity_text": "Esperando vinculación de cuenta API para iniciar escaneo multi-activo",
            "watchlist": [
                {"symbol": "BTC/USDT", "broker_id": "binance"},
                {"symbol": "AAPL", "broker_id": "alpaca"},
                {"symbol": "NVDA", "broker_id": "alpaca"},
                {"symbol": "EUR/USD", "broker_id": "oanda"},
                {"symbol": "XAU/USD", "broker_id": "oanda"},
            ],
            "error_logs": [
                {
                    "timestamp": now.strftime("%Y-%m-%d %H:%M:%S UTC"),
                    "level": "INFO",
                    "source": "Apple Trader Core",
                    "message": "Sistema iniciado limpiamente. Sin saldos ficticios; sincronización directa por API."
                }
            ],
            "user_profile": {
                "name": "Fabián • Quant Desk",
                "initials": "FQ",
                "email": "operaciones@appletrader.io",
                "tier": "APPLE TRADER PRO • v10.2",
                "days_operating": 1
            }
        }

    async def get_state(self) -> Dict[str, Any]:
        if self.conn.db is not None:
            doc = await self.conn.db["bot_state"].find_one({"key": "singleton"}, {"_id": 0})
            if not doc:
                doc = self._initial_doc()
                await self.conn.db["bot_state"].insert_one(dict(doc))
            return doc
        if not self.conn._memory["bot_state"]:
            self.conn._memory["bot_state"].append(self._initial_doc())
        return self.conn._memory["bot_state"][0]

    async def update_state(self, patch: Dict[str, Any]) -> Dict[str, Any]:
        current = await self.get_state()
        current.update(patch)
        if self.conn.db is not None:
            await self.conn.db["bot_state"].update_one(
                {"key": "singleton"}, {"$set": current}, upsert=True
            )
        else:
            self.conn._memory["bot_state"][0] = current
        return current


class IdempotencyAndChatStore:
    def __init__(self, conn: MongoConnectionManager):
        self.conn = conn

    async def append_chat(self, role: str, text: str):
        entry = {"role": role, "text": text, "ts": datetime.now(timezone.utc).isoformat()}
        if self.conn.db is not None:
            await self.conn.db["chat_history"].insert_one(dict(entry))
        else:
            self.conn._memory["chat_history"].append(entry)
