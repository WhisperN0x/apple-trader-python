import hashlib
import uuid
from typing import Any, Dict, List, Optional
from backend.adapters.broker_adapter import MarketSimulationAdapter
from backend.core.config import settings
from backend.core.domain import BotAssetStatus, TradeSide
from backend.repositories.state_repository import TradingStateRepository
from backend.services.ml_gemini_service import (
    GeminiAssistantService,
    MLSignalAndNotificationService,
    RankAndTerrorEngine,
)


class TradingOrchestrator:
    """Coordina registro Gmail, seguridad PIN/FaceID/Remy, cuentas, activos y rankings."""

    def __init__(self, repo: TradingStateRepository) -> None:
        self._repo = repo
        self._broker = MarketSimulationAdapter()
        self._ml = MLSignalAndNotificationService()
        self._gemini = GeminiAssistantService()
        self._rank_engine = RankAndTerrorEngine()

    @staticmethod
    def _hash_pin(pin: str) -> str:
        return hashlib.sha256(pin.encode("utf-8")).hexdigest()

    def _push_notification(self, event_type: str, message: str, tag: str = "ML+IA") -> None:
        notif = self._gemini.craft_light_notification(event_type, message, tag=tag)
        notifs = self._repo.get_state().setdefault("notifications", [])
        notifs.insert(0, {"id": str(uuid.uuid4())[:8], **notif})
        self._repo.get_state()["notifications"] = notifs[:25]

    def _calculate_user_lp(self) -> int:
        trades = self._repo.get_state().get("trades", [])
        total_lp = sum(int(t.get("lp_delta", 0)) for t in trades)
        return max(0, total_lp)

    def _build_trade_ranking(self) -> List[Dict[str, Any]]:
        trades = list(self._repo.get_state().get("trades", []))
        sorted_trades = sorted(trades, key=lambda item: float(item.get("pnl_usd", 0.0)), reverse=True)
        ranked = []
        for idx, tr in enumerate(sorted_trades, start=1):
            ranked.append({**tr, "rank_position": idx})
        return ranked

    def tick_background_market(self) -> None:
        """Actualiza precios y ML en segundo plano respetando activos en pausa."""
        state = self._repo.get_state()
        for asset in state.get("assets", []):
            if asset.get("status") == BotAssetStatus.PAUSED.value:
                continue
            series = self._broker.get_price_series(asset["symbol"], points=36)
            ml_info = self._ml.score_asset(asset["symbol"], series)
            asset["series"] = series
            asset["current_price"] = series[-1]
            asset["ml_bias"] = ml_info["bias"]
            asset["ml_confidence"] = ml_info["confidence"]
            if asset.get("position"):
                pos = asset["position"]
                pos["current_price"] = series[-1]
                diff = (
                    (series[-1] - pos["entry_price"])
                    if pos["side"] == TradeSide.LONG.value
                    else (pos["entry_price"] - series[-1])
                )
                pos["pnl_usd"] = round(diff * pos["size"], 2)
                pos["pnl_percent"] = round((diff / max(0.0001, pos["entry_price"])) * 100.0, 2)

    def get_full_snapshot(self) -> Dict[str, Any]:
        self.tick_background_market()
        state = self._repo.get_state()
        lp = self._calculate_user_lp()
        rank_tier = self._rank_engine.resolve_lol_tier(lp)
        trade_ranking = self._build_trade_ranking()

        profile = state.get("user_profile")
        user_leaderboard = list(state.get("user_leaderboard", []))
        if profile:
            user_entry = {
                "rank_pos": 0,
                "alias": profile.get("display_name") or profile.get("gmail", "").split("@")[0],
                "email_masked": self._mask_email(profile.get("gmail", "")),
                "lp": lp,
                "tier": rank_tier["name"],
                "win_rate": self._compute_win_rate(state.get("trades", [])),
                "terror_nft": trade_ranking[0]["terror_nft_code"] + " · " + trade_ranking[0]["terror_nft_name"]
                if trade_ranking
                else "NFT-TERROR-01 · Centinela Inicial",
                "is_current_user": True,
            }
            combined = [u for u in user_leaderboard if not u.get("is_current_user")] + [user_entry]
            combined.sort(key=lambda x: int(x.get("lp", 0)), reverse=True)
            for idx, item in enumerate(combined, start=1):
                item["rank_pos"] = idx
            user_leaderboard = combined

        return {
            "user_profile": profile,
            "security": {
                "pin_enabled": state["security"].get("pin_enabled", False),
                "face_id_enabled": state["security"].get("face_id_enabled", False),
                "failed_attempts": state["security"].get("failed_attempts", 0),
                "max_attempts": settings.max_pin_attempts,
                "locked": state["security"].get("locked", False),
            },
            "accounts": state.get("accounts", []),
            "assets": state.get("assets", []),
            "trades": state.get("trades", []),
            "trade_ranking": trade_ranking,
            "user_leaderboard": user_leaderboard,
            "rank": rank_tier,
            "notifications": state.get("notifications", []),
        }

    @staticmethod
    def _mask_email(email: str) -> str:
        if "@" not in email:
            return email
        user, domain = email.split("@", 1)
        prefix = user[:2] if len(user) >= 2 else user[:1]
        return f"{prefix}***@{domain}"

    @staticmethod
    def _compute_win_rate(trades: List[Dict[str, Any]]) -> str:
        if not trades:
            return "0.0%"
        wins = sum(1 for t in trades if float(t.get("pnl_usd", 0.0)) > 0)
        return f"{round((wins / len(trades)) * 100.0, 1)}%"

    def register_gmail(self, gmail: str, display_name: Optional[str] = None) -> Dict[str, Any]:
        clean_email = gmail.strip().lower()
        if not clean_email.endswith("@gmail.com"):
            raise ValueError("Debe ingresar una dirección válida de @gmail.com para registrarse.")
        name = (display_name or clean_email.split("@")[0]).strip()
        self._repo.get_state()["user_profile"] = {
            "gmail": clean_email,
            "display_name": name,
            "avatar_nft": "NFT-TERROR-01 · Centinela del Abismo",
        }
        self._push_notification("GMAIL_LINKED", f"Perfil vinculado a {clean_email}. Listo para operar.", "ACCESO")
        self._repo.save_state()
        return self.get_full_snapshot()

    def configure_security(self, pin: Optional[str], face_id_enabled: bool, disable_pin: bool = False) -> Dict[str, Any]:
        sec = self._repo.get_state()["security"]
        if disable_pin:
            sec["pin_enabled"] = False
            sec["pin_hash"] = None
            sec["failed_attempts"] = 0
            sec["locked"] = False
        elif pin:
            if len(pin.strip()) < 4:
                raise ValueError("El PIN debe tener al menos 4 dígitos.")
            sec["pin_enabled"] = True
            sec["pin_hash"] = self._hash_pin(pin.strip())
            sec["failed_attempts"] = 0
            sec["locked"] = False
        sec["face_id_enabled"] = bool(face_id_enabled)
        self._push_notification("SECURITY_UPDATED", "Seguridad de acceso actualizada.", "SEGURIDAD")
        self._repo.save_state()
        return self.get_full_snapshot()

    def verify_pin(self, pin: str) -> Dict[str, Any]:
        sec = self._repo.get_state()["security"]
        if not sec.get("pin_enabled"):
            return {"unlocked": True, "snapshot": self.get_full_snapshot()}
        if sec.get("locked"):
            raise PermissionError("PIN bloqueado tras 10 intentos fallidos. Use la clave maestra 'Remy'.")
        if self._hash_pin(pin.strip()) == sec.get("pin_hash"):
            sec["failed_attempts"] = 0
            sec["locked"] = False
            self._repo.save_state()
            return {"unlocked": True, "snapshot": self.get_full_snapshot()}

        sec["failed_attempts"] = int(sec.get("failed_attempts", 0)) + 1
        if sec["failed_attempts"] >= settings.max_pin_attempts:
            sec["locked"] = True
            self._push_notification(
                "PIN_LOCKED",
                "10 intentos fallidos. Bloqueo activo; use clave maestra 'Remy'.",
                "ALERTA",
            )
        self._repo.save_state()
        remaining = max(0, settings.max_pin_attempts - sec["failed_attempts"])
        raise PermissionError(f"PIN incorrecto. Intentos restantes antes de bloqueo: {remaining}.")

    def recover_with_master_key(self, master_key: str, new_pin: Optional[str] = None) -> Dict[str, Any]:
        if master_key.strip() != settings.master_recovery_key:
            raise PermissionError("Clave maestra de recuperación inválida.")
        sec = self._repo.get_state()["security"]
        sec["failed_attempts"] = 0
        sec["locked"] = False
        if new_pin and len(new_pin.strip()) >= 4:
            sec["pin_hash"] = self._hash_pin(new_pin.strip())
            sec["pin_enabled"] = True
        self._push_notification("RECOVERY_OK", "Acceso recuperado con clave maestra 'Remy'.", "SEGURIDAD")
        self._repo.save_state()
        return self.get_full_snapshot()

    def save_account(
        self,
        label: str,
        broker: str,
        mode: str,
        balance: float,
        api_key: Optional[str] = None,
    ) -> Dict[str, Any]:
        account = {
            "id": f"acc_{str(uuid.uuid4())[:6]}",
            "label": label.strip(),
            "broker": broker.strip().upper(),
            "mode": mode.strip().upper(),
            "balance": round(float(balance), 2),
            "bot_status": "GUARDADA · EN ESPERA",
            "auto_started": False,
            "encrypted_key_preview": self._repo.encrypt_secret(api_key or f"{broker}-demo-key")[:16] + "...",
        }
        self._repo.get_state()["accounts"].append(account)
        self._push_notification(
            "ACCOUNT_SAVED",
            f"Cuenta '{account['label']}' guardada. Pulsa Operar para iniciar.",
            "CUENTA",
        )
        self._repo.save_state()
        return self.get_full_snapshot()

    def add_asset(self, symbol: str, account_id: str, sl_percent: Optional[float] = None) -> Dict[str, Any]:
        clean_symbol = symbol.strip().upper()
        if not clean_symbol:
            raise ValueError("Ingrese un símbolo de activo válido (ej. BTC/USD, AAPL).")
        accounts = self._repo.get_state().get("accounts", [])
        resolved_account_id = account_id or (accounts[0]["id"] if accounts else "acc_default")

        series = self._broker.get_price_series(clean_symbol, points=36)
        ml_info = self._ml.score_asset(clean_symbol, series)
        sl_pct = float(sl_percent) if sl_percent is not None else ml_info["suggested_sl_pct"]

        asset = {
            "id": f"ast_{str(uuid.uuid4())[:6]}",
            "symbol": clean_symbol,
            "account_id": resolved_account_id,
            "status": BotAssetStatus.STANDBY.value,
            "current_price": series[-1],
            "sl_percent": sl_pct,
            "ml_bias": ml_info["bias"],
            "ml_confidence": ml_info["confidence"],
            "series": series,
            "position": None,
        }
        self._repo.get_state()["assets"].append(asset)
        self._push_notification(
            "ASSET_ADDED",
            f"{clean_symbol} agregado en espera. Gráfico generado; pulsa Operar para activar.",
            "ACTIVO",
        )
        self._repo.save_state()
        return self.get_full_snapshot()

    def _find_asset(self, asset_id: str) -> Dict[str, Any]:
        for asset in self._repo.get_state().get("assets", []):
            if asset["id"] == asset_id:
                return asset
        raise LookupError("Activo no encontrado.")

    def start_asset_bot(self, asset_id: str, side: str = "LONG", size: float = 1.0) -> Dict[str, Any]:
        asset = self._find_asset(asset_id)
        entry_price = float(asset["current_price"])
        sl_pct = float(asset.get("sl_percent", settings.default_sl_percent))
        tp_pct = settings.default_tp_percent
        normalized_side = TradeSide.SHORT.value if side.upper() == "SHORT" else TradeSide.LONG.value

        if normalized_side == TradeSide.LONG.value:
            stop_loss = round(entry_price * (1.0 - sl_pct / 100.0), 4)
            take_profit = round(entry_price * (1.0 + tp_pct / 100.0), 4)
        else:
            stop_loss = round(entry_price * (1.0 + sl_pct / 100.0), 4)
            take_profit = round(entry_price * (1.0 - tp_pct / 100.0), 4)

        asset["status"] = BotAssetStatus.IN_POSITION.value
        asset["position"] = {
            "side": normalized_side,
            "size": float(size),
            "entry_price": entry_price,
            "current_price": entry_price,
            "stop_loss": stop_loss,
            "take_profit": take_profit,
            "pnl_usd": 0.0,
            "pnl_percent": 0.0,
        }
        for acc in self._repo.get_state().get("accounts", []):
            if acc["id"] == asset.get("account_id"):
                acc["bot_status"] = "OPERANDO"
                acc["auto_started"] = True

        self._push_notification(
            "BOT_OPERATING",
            f"{asset['symbol']} OPERANDO ({normalized_side}) · SL en {stop_loss}.",
            "BOT",
        )
        self._repo.save_state()
        return self.get_full_snapshot()

    def pause_asset_bot(self, asset_id: str) -> Dict[str, Any]:
        asset = self._find_asset(asset_id)
        asset["status"] = BotAssetStatus.PAUSED.value
        self._push_notification(
            "ASSET_PAUSED",
            f"{asset['symbol']} en PAUSA independiente. Resto de activos sin cambios.",
            "PAUSA",
        )
        self._repo.save_state()
        return self.get_full_snapshot()

    def close_and_rank_position(self, asset_id: str, simulated_pnl_usd: Optional[float] = None) -> Dict[str, Any]:
        asset = self._find_asset(asset_id)
        pos = asset.get("position") or {
            "side": TradeSide.LONG.value,
            "size": 1.0,
            "entry_price": float(asset["current_price"]),
            "current_price": float(asset["current_price"]) * 1.018,
            "stop_loss": float(asset["current_price"]) * 0.988,
            "take_profit": float(asset["current_price"]) * 1.026,
            "pnl_usd": 42.5,
            "pnl_percent": 1.8,
        }
        pnl_usd = (
            float(simulated_pnl_usd)
            if simulated_pnl_usd is not None
            else float(pos.get("pnl_usd", 25.0))
        )
        respected_sl = pnl_usd > -120.0
        lp_delta = self._ml.compute_lp_delta(pnl_usd, respected_sl)
        trade_id = f"trd_{str(uuid.uuid4())[:6]}"
        identity = self._rank_engine.assign_trade_identity(trade_id, pnl_usd, respected_sl)

        record = {
            "trade_id": trade_id,
            "symbol": asset["symbol"],
            "account_id": asset.get("account_id", "acc_default"),
            "side": pos.get("side", TradeSide.LONG.value),
            "entry_price": pos.get("entry_price"),
            "exit_price": pos.get("current_price"),
            "stop_loss": pos.get("stop_loss"),
            "take_profit": pos.get("take_profit"),
            "size": pos.get("size", 1.0),
            "pnl_usd": round(pnl_usd, 2),
            "pnl_percent": pos.get("pnl_percent", 0.0),
            "lp_delta": lp_delta,
            "roast_title": identity["roast_title"],
            "terror_nft_code": identity["terror_nft_code"],
            "terror_nft_name": identity["terror_nft_name"],
            "visual_motif": identity["visual_motif"],
            "status": "CLOSED",
        }
        self._repo.get_state().setdefault("trades", []).append(record)
        asset["position"] = None
        asset["status"] = BotAssetStatus.STANDBY.value

        sign = "+" if lp_delta >= 0 else ""
        self._push_notification(
            "TRADE_CLOSED",
            f"{asset['symbol']} cerrado (${pnl_usd:+.2f}) · {sign}{lp_delta} LP · {identity['roast_title'][:36]}.",
            "RANKING",
        )
        self._repo.save_state()
        return self.get_full_snapshot()

    def delete_asset(self, asset_id: str) -> Dict[str, Any]:
        assets = self._repo.get_state().get("assets", [])
        target = self._find_asset(asset_id)
        self._repo.get_state()["assets"] = [a for a in assets if a["id"] != asset_id]
        self._push_notification(
            "ASSET_DELETED",
            f"Activo {target['symbol']} eliminado del panel de activos.",
            "ACTIVO",
        )
        self._repo.save_state()
        return self.get_full_snapshot()

    async def chat_with_gemini(
        self, message: str, attachment: Optional[Dict[str, Any]] = None
    ) -> Dict[str, Any]:
        snapshot = self.get_full_snapshot()
        context_payload = {
            "assets": [
                {
                    "symbol": a["symbol"],
                    "status": a["status"],
                    "current_price": a["current_price"],
                    "sl_percent": a["sl_percent"],
                    "position": a.get("position"),
                }
                for a in snapshot["assets"]
            ],
            "trades": snapshot["trades"][-10:],
            "rank": snapshot["rank"],
        }
        reply, engine = await self._gemini.ask_professional(message, context_payload, attachment)
        return {"reply": reply, "engine": engine, "snapshot": snapshot}
