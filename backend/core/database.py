import logging
from typing import Any, Dict, List, Optional
from motor.motor_asyncio import AsyncIOMotorClient, AsyncIOMotorDatabase
from backend.core.config import settings

logger = logging.getLogger("apple_trader.db")


class MongoManager:
    def __init__(self) -> None:
        self.client: Optional[AsyncIOMotorClient] = None
        self.db: Optional[AsyncIOMotorDatabase] = None
        self.connected: bool = False
        self.last_error: Optional[str] = None
        # Respaldo temporal en memoria solo si MONGO_URI no está configurado
        self.memory_store: Dict[str, List[Dict[str, Any]]] = {
            "broker_accounts": [],
            "bot_settings": [],
            "watchlist": [],
            "trades": [],
        }

    async def connect(self) -> bool:
        if not settings.mongo_uri:
            self.connected = False
            self.last_error = "MONGO_URI no está configurado en variables de entorno."
            logger.warning(self.last_error)
            return False
        try:
            self.client = AsyncIOMotorClient(
                settings.mongo_uri,
                serverSelectionTimeoutMS=6000,
                connectTimeoutMS=6000,
            )
            await self.client.admin.command("ping")
            self.db = self.client[settings.mongo_db_name]
            self.connected = True
            self.last_error = None
            await self._ensure_indexes()
            await self._consolidate_legacy_accounts()
            logger.info("Conectado a MongoDB Atlas correctamente (DB: %s).", settings.mongo_db_name)
            return True
        except Exception as exc:
            self.connected = False
            self.last_error = str(exc)
            logger.error("Error conectando a MongoDB Atlas: %s", exc)
            return False

    async def disconnect(self) -> None:
        if self.client is not None:
            self.client.close()
        self.connected = False

    async def _ensure_indexes(self) -> None:
        if self.db is None:
            return
        try:
            await self.db["broker_accounts"].create_index("account_id", unique=True)
            await self.db["watchlist"].create_index([("symbol", 1), ("timeframe", 1)], unique=True)
            await self.db["trades"].create_index("trade_id", unique=True)
        except Exception as exc:
            logger.debug("Aviso creando índices MongoDB: %s", exc)

    async def _consolidate_legacy_accounts(self) -> None:
        """Consolida cuentas guardadas en colecciones heredadas hacia broker_accounts."""
        if self.db is None:
            return
        legacy_collections = ["accounts", "trading_accounts", "cuentas"]
        existing_docs = await self.db["broker_accounts"].find({}, {"_id": 0}).to_list(length=200)
        known_ids = {doc.get("account_id") for doc in existing_docs if doc.get("account_id")}
        known_aliases = {(doc.get("broker"), doc.get("alias")) for doc in existing_docs}

        for coll_name in legacy_collections:
            try:
                docs = await self.db[coll_name].find({}, {"_id": 0}).to_list(length=200)
                for doc in docs:
                    acc_id = doc.get("account_id") or doc.get("id")
                    broker = (doc.get("broker") or "ALPACA").upper()
                    alias = doc.get("alias") or doc.get("name") or f"{broker} Cuenta"
                    if acc_id in known_ids or (broker, alias) in known_aliases:
                        continue
                    normalized = {
                        "account_id": acc_id or f"acc-{abs(hash((broker, alias))) % 1000000}",
                        "alias": alias,
                        "broker": broker,
                        "environment": (doc.get("environment") or doc.get("mode") or "DEMO").upper(),
                        "asset_classes": doc.get("asset_classes") or ["ACCIONES", "CRIPTO", "FOREX"],
                        "encrypted_credentials": doc.get("encrypted_credentials") or "",
                        "masked_key": doc.get("masked_key") or "****",
                        "active": bool(doc.get("active", True)),
                        "balance": float(doc.get("balance", 0.0)),
                        "equity": float(doc.get("equity", doc.get("balance", 0.0))),
                        "currency": doc.get("currency", "USD"),
                        "connection_status": doc.get("connection_status", "SINCRONIZADA"),
                        "last_sync": doc.get("last_sync"),
                        "created_at": doc.get("created_at"),
                    }
                    await self.db["broker_accounts"].insert_one(normalized)
                    known_ids.add(normalized["account_id"])
                    known_aliases.add((broker, alias))
            except Exception as exc:
                logger.debug("No se pudo revisar colección heredada %s: %s", coll_name, exc)


db_manager = MongoManager()
