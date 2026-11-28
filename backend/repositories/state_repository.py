import json
import os
from typing import Any, Dict, List
from motor.motor_asyncio import AsyncIOMotorClient
from backend.core.config import settings
from backend.core.security import FernetCipherService


class TradingStateRepository:
    """Patrón Repository para persistir perfil, cuentas, activos, operaciones y seguridad."""

    def __init__(self, cipher: FernetCipherService) -> None:
        self._cipher = cipher
        self._store_file = os.path.join(os.path.dirname(__file__), "local_state_store.json")
        self._state: Dict[str, Any] = self._load_initial_state()
        self._mongo_client: AsyncIOMotorClient | None = None

    def _default_state(self) -> Dict[str, Any]:
        return {
            "user_profile": None,
            "security": {
                "pin_enabled": False,
                "face_id_enabled": False,
                "pin_hash": None,
                "failed_attempts": 0,
                "locked": False,
            },
            "accounts": [],
            "assets": [],
            "trades": [],
            "notifications": [],
            "user_leaderboard": [
                {
                    "rank_pos": 1,
                    "alias": "ShadowReaper_99",
                    "email_masked": "s***@gmail.com",
                    "lp": 2640,
                    "tier": "Challenger",
                    "win_rate": "68.4%",
                    "terror_nft": "NFT-TERROR-09 · Cosechador de Velas",
                },
                {
                    "rank_pos": 2,
                    "alias": "NightmarePip",
                    "email_masked": "n***@gmail.com",
                    "lp": 1520,
                    "tier": "Diamante",
                    "win_rate": "61.2%",
                    "terror_nft": "NFT-TERROR-07 · Espectro del Ticker",
                },
                {
                    "rank_pos": 3,
                    "alias": "CursedSpread",
                    "email_masked": "c***@gmail.com",
                    "lp": 540,
                    "tier": "Oro",
                    "win_rate": "54.0%",
                    "terror_nft": "NFT-TERROR-04 · Gárgola del Gráfico",
                },
            ],
        }

    def _load_initial_state(self) -> Dict[str, Any]:
        if os.path.exists(self._store_file):
            try:
                with open(self._store_file, "r", encoding="utf-8") as fh:
                    data = json.load(fh)
                    if isinstance(data, dict) and "accounts" in data:
                        return data
            except Exception:
                pass
        return self._default_state()

    def _persist(self) -> None:
        try:
            with open(self._store_file, "w", encoding="utf-8") as fh:
                json.dump(self._state, fh, indent=2, ensure_ascii=False)
        except Exception:
            pass

    async def sync_to_mongo_if_configured(self) -> None:
        if not self.has_mongodb_configured():
            return
        try:
            if self._mongo_client is None:
                self._mongo_client = AsyncIOMotorClient(
                    settings.mongodb_uri, serverSelectionTimeoutMS=2500
                )
            db = self._mongo_client[settings.mongodb_db_name]
            await db["app_state"].update_one(
                {"_id": "primary_snapshot"},
                {"$set": {"snapshot": self._state}},
                upsert=True,
            )
        except Exception:
            pass

    def get_state(self) -> Dict[str, Any]:
        return self._state

    def save_state(self) -> Dict[str, Any]:
        self._persist()
        return self._state

    def encrypt_secret(self, value: str) -> str:
        return self._cipher.encrypt_text(value)

    def decrypt_secret(self, encrypted_value: str) -> str:
        return self._cipher.decrypt_text(encrypted_value)

    def has_mongodb_configured(self) -> bool:
        return bool(settings.mongodb_uri and "<usuario>" not in settings.mongodb_uri)

    def list_trades(self) -> List[Dict[str, Any]]:
        return self._state.get("trades", [])
