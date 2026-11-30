import uuid
from dataclasses import asdict
from datetime import datetime, timezone
from typing import Any, Dict, List, Optional
from motor.motor_asyncio import AsyncIOMotorClient

from app.domain.models import AccountMode, BotState, RiskParameters, TradeExecution, TradingAccount
from app.domain.ports import AccountRepositoryPort, BotStateRepositoryPort, TradeRepositoryPort


class InMemoryStore:
    def __init__(self):
        self.accounts: Dict[str, Dict[str, Any]] = {}
        self.trades: List[Dict[str, Any]] = []
        self.bot_state: Optional[Dict[str, Any]] = None
        self.idempotency: Dict[str, Dict[str, Any]] = {}
        self.outbox: List[Dict[str, Any]] = []
        self.chat: List[Dict[str, Any]] = []


class MongoConnectionManager:
    def __init__(self, mongo_uri: str, db_name: str):
        self._uri = mongo_uri
        self._db_name = db_name
        self.client: Optional[AsyncIOMotorClient] = None
        self.db = None
        self.memory = InMemoryStore()

    async def connect(self) -> bool:
        if not self._uri:
            return False
        try:
            self.client = AsyncIOMotorClient(self._uri, serverSelectionTimeoutMS=5000)
            self.db = self.client[self._db_name]
            await self.client.admin.command("ping")
            return True
        except Exception:
            self.client = None
            self.db = None
            return False


class MongoAccountRepository(AccountRepositoryPort):
    def __init__(self, conn: MongoConnectionManager):
        self._conn = conn

    @staticmethod
    def _to_domain(doc: Dict[str, Any]) -> TradingAccount:
        return TradingAccount(
            id=str(doc.get("id") or doc.get("_id")),
            name=doc.get("name", "Cuenta"),
            broker=doc.get("broker", "SIMULATOR"),
            mode=AccountMode.LIVE if doc.get("mode") == "LIVE" else AccountMode.PAPER,
            initial_balance=float(doc.get("initial_balance", 1000.0)),
            balance=float(doc.get("balance", 1000.0)),
            equity=float(doc.get("equity", 1000.0)),
            daily_pnl=float(doc.get("daily_pnl", 0.0)),
            default_symbol=doc.get("default_symbol", "AAPL"),
            is_active=bool(doc.get("is_active", False)),
            api_key_enc=doc.get("api_key_enc", ""),
            api_secret_enc=doc.get("api_secret_enc", ""),
            created_at=doc.get("created_at", datetime.now(timezone.utc).isoformat()),
        )

    async def list_accounts(self) -> List[TradingAccount]:
        if self._conn.db is not None:
            docs = []
            async for raw in self._conn.db.accounts.find({}):
                docs.append(self._to_domain(raw))
            return docs
        return [self._to_domain(d) for d in self._conn.memory.accounts.values()]

    async def get_account(self, account_id: str) -> Optional[TradingAccount]:
        for acc in await self.list_accounts():
            if acc.id == account_id:
                return acc
        return None

    async def save_account(self, account: TradingAccount) -> TradingAccount:
        payload = asdict(account)
        payload["mode"] = account.mode.value
        if self._conn.db is not None:
            await self._conn.db.accounts.update_one({"id": account.id}, {"$set": payload}, upsert=True)
        else:
            self._conn.memory.accounts[account.id] = payload
        return account

    async def delete_account(self, account_id: str) -> bool:
        if self._conn.db is not None:
            res = await self._conn.db.accounts.delete_one({"id": account_id})
            return res.deleted_count > 0
        return self._conn.memory.accounts.pop(account_id, None) is not None


class MongoTradeRepository(TradeRepositoryPort):
    def __init__(self, conn: MongoConnectionManager):
        self._conn = conn

    @staticmethod
    def _to_domain(doc: Dict[str, Any]) -> TradeExecution:
        return TradeExecution(
            id=str(doc.get("id") or doc.get("_id")),
            order_id=doc.get("order_id", ""),
            account_id=doc.get("account_id", ""),
            account_name=doc.get("account_name", ""),
            broker=doc.get("broker", ""),
            mode=doc.get("mode", "PAPER"),
            symbol=doc.get("symbol", ""),
            side=doc.get("side", "BUY"),
            amount_usd=float(doc.get("amount_usd", 0.0)),
            entry_price=float(doc.get("entry_price", 0.0)),
            stop_loss=float(doc.get("stop_loss", 0.0)),
            take_profit=float(doc.get("take_profit", 0.0)),
            pnl_usd=float(doc.get("pnl_usd", 0.0)),
            pattern=doc.get("pattern", ""),
            neural_confidence=float(doc.get("neural_confidence", 0.0)),
            status=doc.get("status", "FILLED"),
            broker_sync_note=doc.get("broker_sync_note", ""),
            timestamp=doc.get("timestamp", ""),
        )

    async def list_trades(self, limit: int = 80) -> List[TradeExecution]:
        if self._conn.db is not None:
            items = []
            async for raw in self._conn.db.trades.find({}).sort("timestamp", -1).limit(limit):
                items.append(self._to_domain(raw))
            return items
        return [self._to_domain(d) for d in reversed(self._conn.memory.trades)][:limit]

    async def record_trade(self, trade: TradeExecution) -> TradeExecution:
        payload = asdict(trade)
        if self._conn.db is not None:
            await self._conn.db.trades.insert_one(dict(payload))
        else:
            self._conn.memory.trades.append(payload)
        return trade


class MongoBotStateRepository(BotStateRepositoryPort):
    def __init__(self, conn: MongoConnectionManager, default_sl: float = 1.25, default_tp: float = 2.60):
        self._conn = conn
        self._default_risk = RiskParameters(sl_percent=default_sl, tp_percent=default_tp)

    def _to_domain(self, doc: Optional[Dict[str, Any]]) -> BotState:
        if not doc:
            return BotState(risk=self._default_risk)
        r = doc.get("risk", {})
        risk = RiskParameters(
            risk_per_trade_usd=float(r.get("risk_per_trade_usd", self._default_risk.risk_per_trade_usd)),
            sl_percent=float(r.get("sl_percent", self._default_risk.sl_percent)),
            tp_percent=float(r.get("tp_percent", self._default_risk.tp_percent)),
            min_ml_confidence=float(r.get("min_ml_confidence", self._default_risk.min_ml_confidence)),
            daily_target_usd=float(r.get("daily_target_usd", self._default_risk.daily_target_usd)),
            daily_stop_loss_usd=float(r.get("daily_stop_loss_usd", self._default_risk.daily_stop_loss_usd)),
        )
        return BotState(
            is_running=bool(doc.get("is_running", False)),
            pause_reason=doc.get("pause_reason", ""),
            selected_symbol=doc.get("selected_symbol", "AAPL"),
            last_scan_at=doc.get("last_scan_at"),
            last_signal_summary=doc.get("last_signal_summary", ""),
            risk=risk,
        )

    async def get_state(self) -> BotState:
        if self._conn.db is not None:
            doc = await self._conn.db.settings.find_one({"id": "global_bot_state"})
            return self._to_domain(doc)
        return self._to_domain(self._conn.memory.bot_state)

    async def save_state(self, state: BotState) -> BotState:
        payload = asdict(state)
        payload["id"] = "global_bot_state"
        if self._conn.db is not None:
            await self._conn.db.settings.update_one({"id": "global_bot_state"}, {"$set": payload}, upsert=True)
        else:
            self._conn.memory.bot_state = payload
        return state


class IdempotencyAndChatStore:
    def __init__(self, conn: MongoConnectionManager):
        self._conn = conn

    async def get_cached_response(self, key: Optional[str]) -> Optional[Dict[str, Any]]:
        if not key:
            return None
        if self._conn.db is not None:
            doc = await self._conn.db.idempotency_keys.find_one({"key": key})
            return doc.get("response") if doc else None
        return self._conn.memory.idempotency.get(key)

    async def save_cached_response(self, key: Optional[str], response: Dict[str, Any]) -> None:
        if not key:
            return
        if self._conn.db is not None:
            await self._conn.db.idempotency_keys.update_one(
                {"key": key},
                {"$set": {"key": key, "response": response, "created_at": datetime.now(timezone.utc).isoformat()}},
                upsert=True,
            )
        else:
            self._conn.memory.idempotency[key] = response

    async def save_message(self, role: str, content: str, meta: Optional[Dict[str, Any]] = None) -> None:
        msg = {
            "id": str(uuid.uuid4()),
            "role": role,
            "content": content,
            "meta": meta or {},
            "timestamp": datetime.now(timezone.utc).isoformat(),
        }
        if self._conn.db is not None:
            await self._conn.db.chat_history.insert_one(dict(msg))
        else:
            self._conn.memory.chat.append(msg)

    async def get_history(self, limit: int = 20) -> List[Dict[str, Any]]:
        if self._conn.db is not None:
            items = []
            async for raw in self._conn.db.chat_history.find({}).sort("timestamp", -1).limit(limit):
                raw.pop("_id", None)
                items.append(raw)
            return list(reversed(items))
        return self._conn.memory.chat[-limit:]
