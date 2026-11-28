from typing import Any, Dict
from fastapi import APIRouter, Depends, HTTPException
from backend.core.config import settings
from backend.core.database import db_manager
from backend.core.domain import (
    AccountCreateRequest,
    AccountUpdateRequest,
    BotSettingsPayload,
    ChatRequest,
    WatchlistItemRequest,
)
from backend.core.security import verify_api_key
from backend.services.broker_connectors import BROKER_CATALOG
from backend.services.ml_engine import ml_neural_engine
from backend.services.ml_gemini_service import gemini_audit_service
from backend.services.notification_service import NotificationService
from backend.services.rank_terror_engine import RankAndTerrorEngine
from backend.services.trading_orchestrator import orchestrator

router = APIRouter(prefix="/api")


@router.get("/health")
async def health_check() -> Dict[str, Any]:
    return {
        "status": "ok",
        "app": settings.app_name,
        "version": settings.app_version,
        "mongodb_connected": db_manager.connected,
        "active_database": db_manager.active_db_name,
        "consolidation": db_manager.consolidation_report,
        "scheduler_running": orchestrator.scheduler_started,
    }


@router.get("/bootstrap", dependencies=[Depends(verify_api_key)])
async def get_bootstrap_state(refresh_balances: bool = False) -> Dict[str, Any]:
    accounts = await orchestrator.list_accounts(refresh_balances=refresh_balances)
    bot_cfg = await orchestrator.get_bot_settings()
    watchlist = await orchestrator.list_watchlist()
    trades = await orchestrator.list_trades(limit=120)
    owned_symbols = await orchestrator.get_owned_symbols_only()
    open_diagnostics = await orchestrator.monitor_and_evaluate_open_trades(auto_close=False)
    ml_stats = ml_neural_engine.retrain_from_trades(trades)

    total_lp = 518 + sum(int(t.get("global_rank", {}).get("lp_delta", 0)) for t in trades)
    rank_profile = RankAndTerrorEngine.resolve_lol_tier(total_lp)

    return {
        "version": settings.app_version,
        "infrastructure": {
            "mongodb_connected": db_manager.connected,
            "active_database": db_manager.active_db_name,
            "consolidation": db_manager.consolidation_report,
            "scheduler_running": orchestrator.scheduler_started,
            "notifications": NotificationService.status_summary(),
        },
        "broker_catalog": BROKER_CATALOG,
        "accounts": accounts,
        "owned_symbols": owned_symbols,
        "bot_settings": bot_cfg,
        "watchlist": watchlist,
        "trades": trades,
        "open_diagnostics": open_diagnostics,
        "ml_stats": ml_stats,
        "rank_profile": rank_profile,
    }


@router.get("/chart/{symbol}", dependencies=[Depends(verify_api_key)])
async def get_live_chart(symbol: str, timeframe: str = "15m") -> Dict[str, Any]:
    return await orchestrator.get_live_chart_snapshot(symbol=symbol, timeframe=timeframe)


@router.post("/accounts", dependencies=[Depends(verify_api_key)])
async def create_account(payload: AccountCreateRequest) -> Dict[str, Any]:
    try:
        return {"account": await orchestrator.create_account(payload)}
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc


@router.patch("/accounts/{account_id}", dependencies=[Depends(verify_api_key)])
async def update_account(account_id: str, payload: AccountUpdateRequest) -> Dict[str, Any]:
    try:
        return {"account": await orchestrator.update_account(account_id, payload)}
    except ValueError as exc:
        raise HTTPException(status_code=404, detail=str(exc)) from exc


@router.post("/accounts/{account_id}/verify", dependencies=[Depends(verify_api_key)])
async def verify_account(account_id: str) -> Dict[str, Any]:
    try:
        return {"account": await orchestrator.verify_single_account(account_id)}
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc


@router.delete("/accounts/{account_id}", dependencies=[Depends(verify_api_key)])
async def delete_account(account_id: str) -> Dict[str, Any]:
    await orchestrator.delete_account(account_id)
    return {"deleted": True, "account_id": account_id}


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


@router.post("/chat", dependencies=[Depends(verify_api_key)])
async def chat_with_gemini(payload: ChatRequest) -> Dict[str, Any]:
    accounts = await orchestrator.list_accounts(refresh_balances=False)
    trades = await orchestrator.list_trades(limit=60)
    open_trades = [t for t in trades if t.get("status") == "OPEN"]
    total_equity = sum(float(a.get("equity") or a.get("balance") or 0.0) for a in accounts)
    context = {
        "accounts_count": len(accounts),
        "active_accounts": [a.get("alias") for a in accounts if a.get("active")],
        "total_equity": round(total_equity, 2),
        "open_trades_count": len(open_trades),
        "open_symbols": [t.get("symbol") for t in open_trades],
    }
    reply, engine = await gemini_audit_service.chat_executive(
        message=payload.message,
        context_summary=context,
        attachment_meta={"name": payload.attachment_name, "kind": payload.attachment_kind}
        if payload.attachment_name
        else None,
    )
    return {"reply": reply, "engine": engine}
