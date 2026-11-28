import logging
import re
from typing import Any, Dict, List, Optional
from motor.motor_asyncio import AsyncIOMotorClient, AsyncIOMotorDatabase
from backend.core.config import settings
from backend.core.security import decrypt_credentials, encrypt_credentials, mask_secret

logger = logging.getLogger("apple_trader.db")


def _extract_db_name_from_uri(uri: str) -> Optional[str]:
    match = re.search(r"mongodb(?:\+srv)?://[^/]+/([^?]+)", uri or "")
    if match:
        db_part = match.group(1).strip()
        if db_part:
            return db_part
    return None


class MongoManager:
    def __init__(self) -> None:
        self.client: Optional[AsyncIOMotorClient] = None
        self.db: Optional[AsyncIOMotorDatabase] = None
        self.active_db_name: str = settings.mongo_db_name
        self.connected: bool = False
        self.last_error: Optional[str] = None
        self.consolidation_report: Dict[str, Any] = {
            "accounts_collection_found": 0,
            "broker_accounts_collection_found": 0,
            "total_unified": 0,
        }
        self.memory_store: Dict[str, List[Dict[str, Any]]] = {
            "broker_accounts": [],
            "bot_settings": [],
            "watchlist": [],
            "trades": [],
        }

    async def connect(self) -> bool:
        if not settings.mongo_uri:
            self.connected = False
            self.last_error = "MONGO_URI no está configurado en Render."
            logger.warning(self.last_error)
            return False
        try:
            self.client = AsyncIOMotorClient(
                settings.mongo_uri,
                serverSelectionTimeoutMS=7000,
                connectTimeoutMS=7000,
            )
            await self.client.admin.command("ping")

            uri_db = _extract_db_name_from_uri(settings.mongo_uri)
            db_names = await self.client.list_database_names()
            if "apple_trader_v6_7" in db_names:
                self.active_db_name = "apple_trader_v6_7"
            elif uri_db and uri_db in db_names:
                self.active_db_name = uri_db
            else:
                self.active_db_name = settings.mongo_db_name or "apple_trader_v6_7"

            self.db = self.client[self.active_db_name]
            self.connected = True
            self.last_error = None
            await self._ensure_indexes()
            await self._consolidate_all_account_collections()
            logger.info("Conectado a MongoDB Atlas (DB activa: %s).", self.active_db_name)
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
            await self.db["trades"].create_index("trade_id", unique=True)
        except Exception as exc:
            logger.debug("Aviso índices MongoDB: %s", exc)

    def _normalize_legacy_account(self, raw: Dict[str, Any], source_coll: str) -> Dict[str, Any]:
        acc_id = (
            raw.get("account_id")
            or raw.get("id")
            or str(raw.get("_id") or f"acc-{abs(hash(str(raw))) % 1000000}")
        )
        broker = str(raw.get("broker") or raw.get("broker_name") or raw.get("provider") or "ALPACA").upper()
        alias = (
            raw.get("alias")
            or raw.get("name")
            or raw.get("account_name")
            or raw.get("label")
            or f"{broker} · {acc_id[:6]}"
        )
        env_raw = str(raw.get("environment") or raw.get("mode") or raw.get("account_type") or "DEMO").upper()
        environment = "REAL" if env_raw in ("REAL", "LIVE", "PRODUCTION") else "DEMO"

        enc_token = (
            raw.get("encrypted_credentials")
            or raw.get("credentials_encrypted")
            or raw.get("api_key_enc")
            or ""
        )
        plain_creds: Dict[str, str] = {}
        if isinstance(raw.get("credentials"), dict):
            plain_creds = {str(k): str(v) for k, v in raw["credentials"].items() if v}
        else:
            for key_name in ("api_key", "api_secret", "secret_key", "account_id_broker", "access_token"):
                if raw.get(key_name):
                    mapped = "api_secret" if key_name == "secret_key" else key_name
                    plain_creds[mapped] = str(raw[key_name])

        if not enc_token and plain_creds:
            enc_token = encrypt_credentials(plain_creds)

        decrypted = decrypt_credentials(enc_token) if enc_token else plain_creds
        first_hint = next(iter(decrypted.values()), "") if decrypted else ""
        masked = raw.get("masked_key") or mask_secret(first_hint)

        balance = float(raw.get("balance") or raw.get("cash") or raw.get("initial_balance") or 0.0)
        equity = float(raw.get("equity") or raw.get("nav") or balance)

        return {
            "account_id": str(acc_id),
            "alias": str(alias),
            "broker": broker,
            "environment": environment,
            "asset_classes": raw.get("asset_classes") or ["ACCIONES", "CRIPTO", "FOREX", "METALES"],
            "encrypted_credentials": enc_token,
            "masked_key": masked,
            "active": bool(raw.get("active", raw.get("enabled", True))),
            "balance": round(balance, 2),
            "equity": round(equity, 2),
            "currency": str(raw.get("currency") or "USD").upper(),
            "connection_status": raw.get("connection_status") or "SINCRONIZADA",
            "source_collection": source_coll,
            "last_sync": raw.get("last_sync"),
            "created_at": raw.get("created_at"),
        }

    async def _consolidate_all_account_collections(self) -> None:
        if self.db is None:
            return

        broker_docs = await self.db["broker_accounts"].find({}).to_list(length=300)
        legacy_docs = await self.db["accounts"].find({}).to_list(length=300)

        self.consolidation_report["broker_accounts_collection_found"] = len(broker_docs)
        self.consolidation_report["accounts_collection_found"] = len(legacy_docs)

        unified_map: Dict[str, Dict[str, Any]] = {}
        seen_signatures: set[tuple[str, str]] = set()

        for raw in broker_docs:
            norm = self._normalize_legacy_account(raw, "broker_accounts")
            unified_map[norm["account_id"]] = norm
            seen_signatures.add((norm["broker"], norm["alias"].lower()))

        for raw in legacy_docs:
            norm = self._normalize_legacy_account(raw, "accounts")
            sig = (norm["broker"], norm["alias"].lower())
            if norm["account_id"] in unified_map or sig in seen_signatures:
                continue
            unified_map[norm["account_id"]] = norm
            seen_signatures.add(sig)
            await self.db["broker_accounts"].update_one(
                {"account_id": norm["account_id"]},
                {"$set": norm},
                upsert=True,
            )

        self.consolidation_report["total_unified"] = len(unified_map)
        logger.info(
            "Consolidación MongoDB (%s): %s en accounts + %s en broker_accounts -> %s cuentas unificadas.",
            self.active_db_name,
            len(legacy_docs),
            len(broker_docs),
            len(unified_map),
        )


db_manager = MongoManager()
