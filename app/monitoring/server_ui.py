import asyncio
from dataclasses import asdict, replace
import time
from typing import Any, Callable, Dict, Optional
import uuid

from fastapi import APIRouter, Depends, Header, HTTPException
from pydantic import BaseModel

from app.domain.models import AccountMode, TradingAccount
from app.infrastructure.config import settings
from app.monitoring.broker_vault import (
    LightweightBrokerAdapter,
    SUPPORTED_BROKERS_META,
    verify_no_withdrawal_permissions,
)
from app.monitoring.daily_tracker import DailyAccountTracker


class VaultAccountCreateDTO(BaseModel):
    name: str
    broker: str = "ALPACA"
    mode: str = "PAPER"
    api_key: str
    api_secret: str = ""
    initial_balance: float = 1000.0
    default_symbol: str = "BTC/USD"


class SlidePauseDTO(BaseModel):
    paused: bool


def _verify_observer_key(x_api_key: Optional[str] = Header(default=None)) -> bool:
    if not settings.API_SECRET_KEY:
        return True
    if x_api_key in (settings.API_SECRET_KEY, settings.MASTER_RECOVERY_KEY):
        return True
    raise HTTPException(status_code=401, detail="Llave de seguridad inválida.")


def build_observer_ui_router(
    account_repo: Any,
    trade_repo: Any,
    state_repo: Any,
    broker_gateway: Any,
    daily_tracker: DailyAccountTracker,
    encrypt_fn: Callable[[str], str],
) -> APIRouter:
    router = APIRouter(prefix="/api/observer/v1", tags=["Passive Multi-Broker Observer"])
    adapter = LightweightBrokerAdapter(broker_gateway)
    cache_box: Dict[str, Any] = {"ts": 0.0, "payload": None}

    @router.get("/telemetry")
    async def get_observer_telemetry(force: bool = False, _: bool = Depends(_verify_observer_key)):
        now = time.monotonic()
        if not force and cache_box["payload"] is not None and (now - cache_box["ts"]) < 5.0:
            return cache_box["payload"]

        state = await state_repo.get_state()
        accounts = await account_repo.list_accounts()

        cards = await asyncio.gather(*(adapter.inspect_account(acc) for acc in accounts)) if accounts else []
        daily_stats = await daily_tracker.compute_daily_metrics(list(cards))

        symbol = state.selected_symbol or "BTC/USD"
        candles = await broker_gateway.get_candles(symbol, limit=60)
        recent_trades = await trade_repo.list_recent_trades(limit=25)

        total_equity = round(sum(c.total_equity for c in cards), 2)
        total_free = round(sum(c.free_capital for c in cards), 2)
        total_in_use = round(sum(c.capital_in_use for c in cards), 2)
        total_floating = round(sum(c.floating_pnl for c in cards), 2)

        payload = {
            "bot": {
                "is_running": bool(state.is_running),
                "selected_symbol": symbol,
                "last_scan_at": state.last_scan_at,
                "last_signal_summary": state.last_signal_summary,
                "pause_reason": state.pause_reason,
            },
            "portfolio": {
                "total_equity": total_equity,
                "free_capital": total_free,
                "capital_in_use": total_in_use,
                "floating_pnl": total_floating,
                "accounts_count": len(cards),
            },
            "daily": daily_stats,
            "supported_brokers": SUPPORTED_BROKERS_META,
            "accounts": [asdict(c) for c in cards],
            "chart": {
                "symbol": symbol,
                "candles": [
                    {
                        "time": int(c.timestamp) if isinstance(c.timestamp, (int, float)) else idx + 1,
                        "open": float(c.open),
                        "high": float(c.high),
                        "low": float(c.low),
                        "close": float(c.close),
                    }
                    for idx, c in enumerate(candles)
                ],
            },
            "activity_feed": [
                {
                    "id": str(t.id),
                    "order_id": t.order_id,
                    "account_name": t.account_name,
                    "broker": t.broker,
                    "mode": t.mode,
                    "symbol": t.symbol,
                    "side": t.side,
                    "amount_usd": round(float(t.amount_usd), 2),
                    "entry_price": round(float(t.entry_price), 4),
                    "pnl_usd": round(float(t.pnl_usd), 2),
                    "pattern": t.pattern,
                    "confidence_pct": round(float(t.neural_confidence) * 100.0, 1),
                    "status": t.status,
                    "note": t.broker_sync_note,
                    "timestamp": getattr(t, "timestamp", ""),
                }
                for t in recent_trades
            ],
        }

        cache_box["ts"] = now
        cache_box["payload"] = payload
        return payload

    @router.post("/bot/slide-pause")
    async def slide_to_pause(dto: SlidePauseDTO, _: bool = Depends(_verify_observer_key)):
        """Señal limpia Zero-Touch: solo cambia is_running sin alterar parámetros de estrategia."""
        current = await state_repo.get_state()
        updated = replace(
            current,
            is_running=not dto.paused,
            pause_reason="Pausado manualmente desde Slide-to-Pause (Obsidian Vault)." if dto.paused else "",
        )
        await state_repo.save_state(updated)
        cache_box["payload"] = None
        return {"is_running": updated.is_running, "paused": dto.paused}

    @router.post("/vault/accounts")
    async def add_vault_account(dto: VaultAccountCreateDTO, _: bool = Depends(_verify_observer_key)):
        """Valida que no existan permisos de retiro, cifra con Fernet AES-256 y guarda en Mongo."""
        audit = await verify_no_withdrawal_permissions(
            broker=dto.broker,
            mode=dto.mode,
            api_key=dto.api_key,
            api_secret=dto.api_secret,
        )
        if not audit["valid"]:
            raise HTTPException(status_code=400, detail=audit["note"])

        mode_enum = AccountMode.LIVE if dto.mode.upper() == "LIVE" else AccountMode.PAPER
        new_acc = TradingAccount(
            id=str(uuid.uuid4()),
            name=dto.name.strip() or f"{dto.broker.upper()} {mode_enum.value}",
            broker=dto.broker.upper().strip(),
            mode=mode_enum,
            encrypted_api_key=encrypt_fn(dto.api_key.strip()),
            encrypted_api_secret=encrypt_fn(dto.api_secret.strip()) if dto.api_secret.strip() else "",
            is_active=True,
            balance=float(dto.initial_balance),
            equity=float(dto.initial_balance),
            daily_pnl=0.0,
            default_symbol=dto.default_symbol.upper().strip() or "BTC/USD",
        )
        await account_repo.save_account(new_acc)
        cache_box["payload"] = None
        return {
            "id": new_acc.id,
            "name": new_acc.name,
            "broker": new_acc.broker,
            "security_audit": audit["note"],
        }

    return router
