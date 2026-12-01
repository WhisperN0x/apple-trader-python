from typing import Any, Dict, Optional
from fastapi import APIRouter, HTTPException, Request
from pydantic import BaseModel, Field


class ConnectAccountRequest(BaseModel):
    broker_id: str = Field(..., min_length=2, max_length=32)
    environment: str = Field(default="DEMO")
    account_type: Optional[str] = None
    credentials: Dict[str, str] = Field(default_factory=dict)


class ToggleBotRequest(BaseModel):
    active: bool


class RiskProfileRequest(BaseModel):
    deriv_stake_usd: float = Field(default=10.0, ge=1.0, le=250.0)
    equity_risk_pct: float = Field(default=2.0, ge=0.25, le=15.0)
    max_daily_loss_pct: float = Field(default=4.0, ge=0.5, le=25.0)
    sl_percent: float = Field(default=1.5, ge=0.2, le=15.0)
    tp_percent: float = Field(default=3.0, ge=0.4, le=30.0)


class WatchlistRequest(BaseModel):
    symbol: str
    broker_id: str = "alpaca"


class CopilotChatRequest(BaseModel):
    message: str = Field(..., min_length=1, max_length=2000)
    active_symbol: str = "AAPL"


def create_api_router(trading_service) -> APIRouter:
    router = APIRouter(prefix="/api", tags=["Apple Trader Unified API"])

    @router.get("/health")
    async def health_check():
        return {"status": "ok", "service": "Apple Trader Unified Multi-Broker Engine", "version": "10.8.0"}

    @router.get("/dashboard/state")
    async def get_dashboard_state():
        return await trading_service.get_full_dashboard_state()

    @router.post("/ml/retrain")
    async def retrain_ml_model():
        stats = await trading_service.retrain_neural_model_now()
        return {"status": "retrained", "ml_telemetry": stats}

    @router.post("/risk/profile")
    async def update_risk_profile(payload: RiskProfileRequest):
        bot_state = await trading_service.update_risk_profile(
            deriv_stake_usd=payload.deriv_stake_usd,
            equity_risk_pct=payload.equity_risk_pct,
            max_daily_loss_pct=payload.max_daily_loss_pct,
            sl_percent=payload.sl_percent,
            tp_percent=payload.tp_percent
        )
        return {"status": "ok", "bot": bot_state}

    @router.post("/accounts/connect")
    async def connect_broker_account(payload: ConnectAccountRequest):
        try:
            account = await trading_service.add_or_update_account(payload.model_dump())
            return {"status": "connected", "account": account}
        except ValueError as exc:
            raise HTTPException(status_code=400, detail=str(exc))

    @router.delete("/accounts/all")
    async def disconnect_all_accounts():
        count = await trading_service.clear_all_accounts()
        return {"status": "cleared", "deleted_count": count}

    @router.delete("/accounts/{account_id}")
    async def disconnect_broker_account(account_id: str):
        deleted = await trading_service.remove_account(account_id)
        if not deleted:
            raise HTTPException(status_code=404, detail="Cuenta no encontrada.")
        return {"status": "disconnected", "account_id": account_id}

    @router.post("/bot/toggle")
    async def toggle_bot(payload: ToggleBotRequest):
        try:
            bot_state = await trading_service.toggle_bot(payload.active)
            return {"status": "ok", "bot": bot_state}
        except ValueError as exc:
            raise HTTPException(status_code=400, detail=str(exc))

    @router.post("/bot/scan-now")
    async def trigger_manual_scan():
        await trading_service.run_autonomous_cycle()
        return await trading_service.get_full_dashboard_state()

    @router.get("/market/assets")
    async def get_market_assets(broker_id: Optional[str] = None, q: str = "", category: str = "Todos"):
        assets = trading_service.broker.search_assets(broker_id=broker_id, query=q, category=category)
        return {"assets": assets}

    @router.get("/market/candles")
    async def get_market_candles(symbol: str = "AAPL", timeframe: str = "15m"):
        trades = await trading_service.trades.list_trades(limit=40)
        return trading_service.broker.get_candles_and_markers(symbol=symbol, timeframe=timeframe, trades=trades)

    @router.post("/watchlist/toggle")
    async def toggle_watchlist(payload: WatchlistRequest):
        bot_state = await trading_service.toggle_watchlist_symbol(payload.symbol, payload.broker_id)
        return {"status": "ok", "watchlist": bot_state.get("watchlist", [])}

    @router.post("/copilot/chat")
    async def copilot_chat(payload: CopilotChatRequest):
        return await trading_service.ask_copilot(payload.message, payload.active_symbol)

    @router.post("/webhooks/tradingview")
    async def tradingview_webhook(request: Request):
        body: Dict[str, Any] = await request.json()
        symbol = str(body.get("symbol", body.get("ticker", "AAPL"))).upper()
        action = str(body.get("action", body.get("side", "BUY"))).upper()
        await trading_service.outbox.enqueue("Alerta TradingView Recibida", f"Activo: {symbol} | Acción: {action}")
        return {"status": "received", "symbol": symbol, "action": action}

    return router
