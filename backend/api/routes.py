from typing import Any, Dict
from fastapi import APIRouter, Depends, HTTPException
from backend.core.config import settings
from backend.core.database import db_manager
from backend.core.domain import (
    AccountCreateRequest,
    AccountUpdateRequest,
    BotSettingsPayload,
    MarketAnalyzeRequest,
    TradeOrderRequest,
    WatchlistItemRequest,
)
from backend.core.security import verify_api_key
from backend.services.broker_connectors import BROKER_CATALOG
from backend.services.ml_engine import ml_neural_engine
from backend.services.notification_service import NotificationService
from backend.services.trading_orchestrator import orchestrator

router = APIRouter(prefix="/api")


@router.get("/health")
async def health_check() -> Dict[str, Any]:
    return {
        "status": "ok",
        "app": settings.app_name,
        "version": settings.app_version,
        "mongodb_connected": db_manager.connected,
        "mongodb_error": db_manager.last_error,
        "scheduler_running": orchestrator.scheduler_started,
    }


@router.get("/bootstrap", dependencies=[Depends(verify_api_key)])
async def get_bootstrap_state(refresh_balances: bool = False) -> Dict[str, Any]:
    accounts = await orchestrator.list_accounts(refresh_balances=refresh_balances)
    bot_cfg = await orchestrator.get_bot_settings()
    watchlist = await orchestrator.list_watchlist()
    trades = await orchestrator.list_trades(limit=100)
    ml_stats = ml_neural_engine.retrain_from_trades(trades)

    return {
        "version": settings.app_version,
        "infrastructure": {
            "mongodb_connected": db_manager.connected,
            "mongodb_error": db_manager.last_error,
            "scheduler_running": orchestrator.scheduler_started,
            "notifications": NotificationService.status_summary(),
        },
        "broker_catalog": BROKER_CATALOG,
        "accounts": accounts,
        "bot_settings": bot_cfg,
        "watchlist": watchlist,
        "trades": trades,
        "ml_stats": ml_stats,
    }


@router.get("/accounts", dependencies=[Depends(verify_api_key)])
async def list_accounts(refresh: bool = False) -> Dict[str, Any]:
    return {"accounts": await orchestrator.list_accounts(refresh_balances=refresh)}


@router.post("/accounts", dependencies=[Depends(verify_api_key)])
async def create_account(payload: AccountCreateRequest) -> Dict[str, Any]:
    try:
        account = await orchestrator.create_account(payload)
        return {"account": account}
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc


@router.patch("/accounts/{account_id}", dependencies=[Depends(verify_api_key)])
async def update_account(account_id: str, payload: AccountUpdateRequest) -> Dict[str, Any]:
    try:
        account = await orchestrator.update_account(account_id, payload)
        return {"account": account}
    except ValueError as exc:
        raise HTTPException(status_code=404, detail=str(exc)) from exc


@router.post("/accounts/{account_id}/verify", dependencies=[Depends(verify_api_key)])
async def verify_account(account_id: str) -> Dict[str, Any]:
    try:
        account = await orchestrator.verify_single_account(account_id)
        return {"account": account}
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc


@router.delete("/accounts/{account_id}", dependencies=[Depends(verify_api_key)])
async def delete_account(account_id: str) -> Dict[str, Any]:
    await orchestrator.delete_account(account_id)
    return {"deleted": True, "account_id": account_id}


@router.post("/market/analyze", dependencies=[Depends(verify_api_key)])
async def analyze_market(payload: MarketAnalyzeRequest) -> Dict[str, Any]:
    return await orchestrator.analyze_market(payload)


@router.post("/trades/execute", dependencies=[Depends(verify_api_key)])
async def execute_trade(payload: TradeOrderRequest) -> Dict[str, Any]:
    try:
        return await orchestrator.execute_trade(payload)
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc


@router.post("/trades/{trade_id}/close", dependencies=[Depends(verify_api_key)])
async def close_trade(trade_id: str) -> Dict[str, Any]:
    try:
        return {"trade": await orchestrator.close_trade(trade_id)}
    except ValueError as exc:
        raise HTTPException(status_code=404, detail=str(exc)) from exc


@router.put("/bot/settings", dependencies=[Depends(verify_api_key)])
async def save_bot_settings(payload: BotSettingsPayload) -> Dict[str, Any]:
    return {"bot_settings": await orchestrator.save_bot_settings(payload)}


@router.post("/bot/run-cycle", dependencies=[Depends(verify_api_key)])
async def trigger_autonomous_cycle() -> Dict[str, Any]:
    return await orchestrator.run_autonomous_cycle()


@router.post("/ml/retrain", dependencies=[Depends(verify_api_key)])
async def retrain_ml_models() -> Dict[str, Any]:
    trades = await orchestrator.list_trades(limit=400)
    return {"ml_stats": ml_neural_engine.retrain_from_trades(trades)}


@router.post("/watchlist", dependencies=[Depends(verify_api_key)])
async def add_watchlist(payload: WatchlistItemRequest) -> Dict[str, Any]:
    return {"item": await orchestrator.add_watchlist_item(payload)}


@router.delete("/watchlist/{symbol}/{timeframe}", dependencies=[Depends(verify_api_key)])
async def delete_watchlist(symbol: str, timeframe: str) -> Dict[str, Any]:
    await orchestrator.remove_watchlist_item(symbol, timeframe)
    return {"deleted": True}
