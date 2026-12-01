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


class WatchlistRequest(BaseModel):
    symbol: str
    broker_id: str = "binance"


class CopilotChatRequest(BaseModel):
    message: str = Field(..., min_length=1, max_length=2000)
    active_symbol: str = "BTC/USDT"


def create_api_router(trading_service) -> APIRouter:
    router = APIRouter(prefix="/api", tags=["Apple Trader Unified API"])

    @router.get("/health")
    async def health_check():
        return {"status": "ok", "service": "Apple Trader Unified Multi-Broker Engine", "version": "10.2.0"}

    @router.get("/dashboard/state")
    async def get_dashboard_state():
        return await trading_service.get_full_dashboard_state()

    @router.post("/accounts/connect")
    async def connect_broker_account(payload: ConnectAccountRequest):
        try:
            account = await trading_service.add_or_update_account(payload.model_dump())
            return {"status": "connected", "account": account}
        except ValueError as exc:
            raise HTTPException(status_code=400, detail=str(exc))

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
    async def get_market_candles(symbol: str = "BTC/USDT", timeframe: str = "15m"):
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
        symbol = str(body.get("symbol", body.get("ticker", "BTC/USDT"))).upper()
        action = str(body.get("action", body.get("side", "BUY"))).upper()
        await trading_service.outbox.enqueue("Alerta TradingView Recibida", f"Activo: {symbol} | Acción: {action}")
        return {"status": "received", "symbol": symbol, "action": action}

    return router
