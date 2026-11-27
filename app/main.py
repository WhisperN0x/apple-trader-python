from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Dict, List, Optional
from zoneinfo import ZoneInfo

from apscheduler.schedulers.asyncio import AsyncIOScheduler
from apscheduler.triggers.cron import CronTrigger
from fastapi import FastAPI, Header, HTTPException, Query
from fastapi.responses import FileResponse
from fastapi.staticfiles import StaticFiles
from pydantic import BaseModel

from app.agents.backtest_agent import run_historical_backtest_training
from app.agents.gemini_agent import ask_gemini_broker_guide, audit_signal_with_gemini
from app.agents.ml_agent import get_symbol_history, ml_neural_agent, retrain_ml_from_db
from app.agents.orchestrator_agent import run_autonomous_cycle
from app.agents.risk_agent import get_daily_pnl_status
from app.agents.smc_agent import analyze_smc_structure
from app.brokers.executor import execute_broker_order, fetch_market_candles, test_broker_connection
from app.config.database import (
    connect_db,
    get_db,
    memory_accounts,
    memory_ml_metrics,
    memory_system_state,
    memory_trades,
)
from app.config.security import encrypt_secret, mask_secret
from app.config.settings import API_SECRET_KEY
from app.data.brokers_catalog import BROKERS_CATALOG
from app.services.macro_calendar import get_macro_shield_status
from app.services.notifier import broadcast_alert, log_trade_to_notion
from app.services.telegram_bot import handle_telegram_command, register_telegram_webhook

BOGOTA_TZ = ZoneInfo("America/Bogota")

app = FastAPI(title="Apple Trader v4 — Enterprise Multi-Asset AI")
static_dir = Path(__file__).parent / "static"
app.mount("/static", StaticFiles(directory=str(static_dir)), name="static")
scheduler = AsyncIOScheduler(timezone=BOGOTA_TZ)


def verify_key(x_api_key: Optional[str] = Header(default=None), key: Optional[str] = Query(default=None)):
    token = x_api_key or key
    if not token or token != API_SECRET_KEY:
        raise HTTPException(status_code=401, detail="X-API-Key invalida o faltante.")


class AccountCreate(BaseModel):
    broker_id: str
    environment: str = "PAPER"
    api_key: str
    api_secret: str = ""
    account_id: str = ""
    bullet_usd: float = 5.0
    symbols: List[str] = []


class TradeExecuteRequest(BaseModel):
    account_id_ref: Optional[str] = None
    symbol: str
    side: str = "BUY"
    amount_usd: float = 5.0
    pattern: str = "BOS"


class TradeCloseRequest(BaseModel):
    trade_id: str
    result: str
    pnl_usd: float


class BacktestTrainRequest(BaseModel):
    symbols: List[str] = []
    candles_limit: int = 240
    clear_previous_backtest: bool = True


class BrokerGuideRequest(BaseModel):
    question: str


async def scheduled_bot_tick():
    await run_autonomous_cycle(force_ignore_window=False)


async def scheduled_nightly_backtest():
    rep = await run_historical_backtest_training(candles_limit=240, clear_previous_backtest=True)
    st = rep.get("ml_status", {})
    await broadcast_alert(
        f"🌙 <b>Auto-Calibración Nocturna Completada</b>\n"
        f"• Muestras históricas: {rep.get('generated_samples', 0)}\n"
        f"• Cerebro IA: {st.get('mode')} (Precisión: {st.get('train_accuracy') or '-'}%)"
    )


@app.on_event("startup")
async def on_startup():
    await connect_db()
    await retrain_ml_from_db()
    await register_telegram_webhook()
    if not scheduler.running:
        scheduler.add_job(scheduled_bot_tick, "interval", seconds=20, id="autonomous_multi_asset", replace_existing=True)
        scheduler.add_job(
            scheduled_nightly_backtest,
            CronTrigger(hour=23, minute=30, timezone=BOGOTA_TZ),
            id="nightly_backtest_retrain",
            replace_existing=True,
        )
        scheduler.start()


@app.get("/health")
async def health():
    return {
        "ok": True,
        "version": "4.0.0",
        "stack": "Python FastAPI + Triple ML (MLP + RF + GB) + Microfractalidad 1H/5m + Break-Even/Trailing + Macro Shield",
        "ml_mode": ml_neural_agent.mode,
        "ml_samples": ml_neural_agent.samples_count,
        "train_accuracy": ml_neural_agent.train_accuracy,
        "status": "ONLINE",
    }


@app.get("/api/status")
async def public_ios_status():
    pnl = await get_daily_pnl_status()
    return {
        "ok": True,
        "net_pnl_usd": pnl["net_pnl_usd"],
        "cumulative_pnl_usd": pnl["cumulative_pnl_usd"],
        "saving_goal_name": pnl["saving_goal_name"],
        "saving_goal_usd": pnl["saving_goal_usd"],
        "goal_progress_pct": pnl["goal_progress_pct"],
        "active_target_usd": pnl["active_target_usd"],
        "locked": pnl["locked"],
        "lock_reason": pnl["lock_reason"],
        "ml_mode": ml_neural_agent.mode,
        "ml_samples": ml_neural_agent.samples_count,
    }


@app.post("/api/v1/telegram/webhook")
async def telegram_webhook(update: Dict[str, Any]):
    return await handle_telegram_command(update)


@app.post("/api/v1/telegram/setup-webhook")
async def setup_telegram_webhook(
    x_api_key: Optional[str] = Header(default=None),
    key: Optional[str] = Query(default=None),
):
    verify_key(x_api_key, key)
    return await register_telegram_webhook()


@app.get("/api/v1/macro-calendar")
async def macro_calendar_status(
    x_api_key: Optional[str] = Header(default=None),
    key: Optional[str] = Query(default=None),
):
    verify_key(x_api_key, key)
    status = await get_macro_shield_status(window_minutes=15)
    return {"ok": True, "macro": status}


@app.get("/api/v1/chart/{symbol:path}")
async def get_symbol_chart(
    symbol: str,
    timeframe: str = "5Min",
    limit: int = 48,
    x_api_key: Optional[str] = Header(default=None),
    key: Optional[str] = Query(default=None),
):
    verify_key(x_api_key, key)
    clean_symbol = symbol.strip().upper()
    database = get_db()
    accounts = []
    if database is not None:
        async for doc in database.accounts.find().sort("created_at", -1):
            doc["_id"] = str(doc["_id"])
            accounts.append(doc)
    else:
        accounts = list(memory_accounts)

    primary = accounts[0] if accounts else {"broker_id": "coinbase", "environment": "PAPER"}
    candles = await fetch_market_candles(primary, clean_symbol, limit=max(25, min(120, limit)), timeframe=timeframe)
    candles_1h = await fetch_market_candles(primary, clean_symbol, limit=40, timeframe="1Hour")
    smc = analyze_smc_structure(clean_symbol, candles, candles_1h=candles_1h)

    open_trade = None
    if database is not None:
        doc = await database.trades.find_one({"symbol": clean_symbol, "status": "OPEN"})
        if doc:
            doc["_id"] = str(doc["_id"])
            open_trade = {
                "side": doc.get("side"),
                "entry_price": doc.get("entry_price"),
                "tp_price": doc.get("tp_price"),
                "sl_price": doc.get("sl_price"),
                "be_active": doc.get("be_active", False),
            }
    else:
        for t in memory_trades:
            if str(t.get("symbol", "")).upper() == clean_symbol and str(t.get("status", "")).upper() == "OPEN":
                open_trade = {
                    "side": t.get("side"),
                    "entry_price": t.get("entry_price"),
                    "tp_price": t.get("tp_price"),
                    "sl_price": t.get("sl_price"),
                    "be_active": t.get("be_active", False),
                }
                break

    return {
        "ok": True,
        "symbol": clean_symbol,
        "timeframe": timeframe,
        "candles": candles[-48:],
        "smc": smc,
        "open_trade": open_trade,
    }


@app.get("/api/v1/brokers")
async def list_brokers():
    return {"ok": True, "brokers": BROKERS_CATALOG}


@app.post("/api/v1/gemini/broker-guide")
async def gemini_broker_guide(
    req: BrokerGuideRequest,
    x_api_key: Optional[str] = Header(default=None),
    key: Optional[str] = Query(default=None),
):
    verify_key(x_api_key, key)
    answer = await ask_gemini_broker_guide(req.question)
    return {"ok": True, "answer": answer}


@app.get("/api/v1/ml/status")
async def get_ml_status(
    x_api_key: Optional[str] = Header(default=None),
    key: Optional[str] = Query(default=None),
):
    verify_key(x_api_key, key)
    return {
        "ok": True,
        "trained": ml_neural_agent.is_trained,
        "mode": ml_neural_agent.mode,
        "samples": ml_neural_agent.samples_count,
        "live_paper_samples": ml_neural_agent.live_paper_samples,
        "backtest_samples": ml_neural_agent.backtest_samples,
        "required": ml_neural_agent.min_samples,
        "train_accuracy": ml_neural_agent.train_accuracy,
        "per_symbol": ml_neural_agent.per_symbol_stats,
        "last_trained_at": ml_neural_agent.last_trained_at,
        "last_nightly_backtest": memory_system_state.get("last_nightly_backtest"),
        "metrics": memory_ml_metrics,
    }


@app.post("/api/v1/ml/retrain")
async def trigger_ml_retrain(
    x_api_key: Optional[str] = Header(default=None),
    key: Optional[str] = Query(default=None),
):
    verify_key(x_api_key, key)
    status = await retrain_ml_from_db()
    return {"ok": True, "status": status}


@app.post("/api/v1/ml/backtest-train")
async def trigger_historical_backtest_train(
    req: Optional[BacktestTrainRequest] = None,
    x_api_key: Optional[str] = Header(default=None),
    key: Optional[str] = Query(default=None),
):
    verify_key(x_api_key, key)
    payload = req or BacktestTrainRequest()
    report = await run_historical_backtest_training(
        symbols_override=payload.symbols or None,
        candles_limit=payload.candles_limit,
        clear_previous_backtest=payload.clear_previous_backtest,
    )
    return {"ok": True, "backtest": report}


@app.post("/api/v1/cycle/run")
async def trigger_manual_cycle(
    ignore_window: bool = True,
    x_api_key: Optional[str] = Header(default=None),
    key: Optional[str] = Query(default=None),
):
    verify_key(x_api_key, key)
    result = await run_autonomous_cycle(force_ignore_window=ignore_window)
    return {"ok": True, "cycle": result}


@app.get("/api/v1/accounts")
async def get_accounts(x_api_key: Optional[str] = Header(default=None), key: Optional[str] = Query(default=None)):
    verify_key(x_api_key, key)
    database = get_db()
    raw_docs = []
    if database is not None:
        async for doc in database.accounts.find().sort("created_at", -1):
            doc["_id"] = str(doc["_id"])
            raw_docs.append(doc)
    else:
        raw_docs = list(memory_accounts)

    safe_accounts = []
    for a in raw_docs:
        safe_accounts.append(
            {
                "_id": str(a.get("_id", "")),
                "broker_id": a.get("broker_id", ""),
                "broker_name": a.get("broker_name", ""),
                "environment": a.get("environment", "PAPER"),
                "account_id": a.get("account_id", ""),
                "api_key_masked": a.get("api_key_masked", "••••••••"),
                "bullet_usd": float(a.get("bullet_usd", 5.0)),
                "symbols": a.get("symbols", []),
                "enabled": bool(a.get("enabled", True)),
            }
        )
    return {"ok": True, "accounts": safe_accounts}


@app.post("/api/v1/accounts")
async def create_account(
    payload: AccountCreate,
    x_api_key: Optional[str] = Header(default=None),
    key: Optional[str] = Query(default=None),
):
    verify_key(x_api_key, key)
    broker = next((b for b in BROKERS_CATALOG if b["id"] == payload.broker_id), None)
    if not broker:
        raise HTTPException(status_code=400, detail="Broker no encontrado en el catalogo.")

    clean_symbols = [s.strip().upper() for s in payload.symbols if s.strip()] or broker["default_symbols"][:3]

    item = {
        "broker_id": broker["id"],
        "broker_name": broker["name"],
        "environment": payload.environment.upper(),
        "api_key_enc": encrypt_secret(payload.api_key.strip()),
        "api_secret_enc": encrypt_secret(payload.api_secret.strip()),
        "api_key_masked": mask_secret(payload.api_key.strip()),
        "account_id": payload.account_id.strip(),
        "bullet_usd": max(1.0, float(payload.bullet_usd)),
        "symbols": clean_symbols,
        "enabled": True,
        "created_at": datetime.now(timezone.utc),
    }

    database = get_db()
    if database is not None:
        res = await database.accounts.insert_one({**item})
        acc_id = str(res.inserted_id)
    else:
        acc_id = str(int(datetime.now(timezone.utc).timestamp() * 1000))
        item["_id"] = acc_id
        memory_accounts.insert(0, item)

    return {"ok": True, "id": acc_id, "broker_name": broker["name"], "environment": item["environment"]}


@app.post("/api/v1/accounts/{acc_id}/test")
async def test_account(
    acc_id: str,
    x_api_key: Optional[str] = Header(default=None),
    key: Optional[str] = Query(default=None),
):
    verify_key(x_api_key, key)
    database = get_db()
    target = None
    if database is not None:
        from bson import ObjectId
        try:
            target = await database.accounts.find_one({"_id": ObjectId(acc_id)})
        except Exception:
            target = await database.accounts.find_one({"_id": acc_id})
    else:
        target = next((a for a in memory_accounts if str(a.get("_id")) == acc_id), None)

    if not target:
        raise HTTPException(status_code=404, detail="Cuenta no encontrada.")

    result = await test_broker_connection(target)
    return result


@app.patch("/api/v1/accounts/{acc_id}/toggle")
async def toggle_account(
    acc_id: str,
    x_api_key: Optional[str] = Header(default=None),
    key: Optional[str] = Query(default=None),
):
    verify_key(x_api_key, key)
    database = get_db()
    if database is not None:
        from bson import ObjectId
        query = {"_id": ObjectId(acc_id)} if ObjectId.is_valid(acc_id) else {"_id": acc_id}
        doc = await database.accounts.find_one(query)
        if not doc:
            raise HTTPException(status_code=404, detail="Cuenta no encontrada.")
        new_state = not bool(doc.get("enabled", True))
        await database.accounts.update_one(query, {"$set": {"enabled": new_state}})
        return {"ok": True, "enabled": new_state}

    for acc in memory_accounts:
        if str(acc.get("_id")) == acc_id:
            acc["enabled"] = not bool(acc.get("enabled", True))
            return {"ok": True, "enabled": acc["enabled"]}
    raise HTTPException(status_code=404, detail="Cuenta no encontrada.")


@app.delete("/api/v1/accounts/{acc_id}")
async def delete_account(acc_id: str, x_api_key: Optional[str] = Header(default=None), key: Optional[str] = Query(default=None)):
    verify_key(x_api_key, key)
    database = get_db()
    if database is not None:
        from bson import ObjectId
        if ObjectId.is_valid(acc_id):
            await database.accounts.delete_one({"_id": ObjectId(acc_id)})
        else:
            await database.accounts.delete_one({"_id": acc_id})
    else:
        memory_accounts[:] = [a for a in memory_accounts if str(a.get("_id")) != acc_id]
    return {"ok": True}


@app.get("/api/v1/trades")
async def get_trades(x_api_key: Optional[str] = Header(default=None), key: Optional[str] = Query(default=None)):
    verify_key(x_api_key, key)
    pnl_info = await get_daily_pnl_status()
    ml_info = {
        "mode": ml_neural_agent.mode,
        "samples": ml_neural_agent.samples_count,
        "live_paper_samples": ml_neural_agent.live_paper_samples,
        "backtest_samples": ml_neural_agent.backtest_samples,
        "required": ml_neural_agent.min_samples,
        "trained": ml_neural_agent.is_trained,
        "train_accuracy": ml_neural_agent.train_accuracy,
        "per_symbol": ml_neural_agent.per_symbol_stats,
    }
    database = get_db()
    if database is not None:
        docs = []
        async for doc in database.trades.find({"environment": {"$ne": "BACKTEST"}}).sort("created_at", -1).limit(40):
            doc["_id"] = str(doc["_id"])
            if isinstance(doc.get("created_at"), datetime):
                doc["created_at"] = doc["created_at"].isoformat()
            docs.append(doc)
        return {"ok": True, "trades": docs, "pnl": pnl_info, "ml": ml_info}

    serialized = []
    for t in [x for x in memory_trades if str(x.get("environment", "")).upper() != "BACKTEST"][:40]:
        copy_t = dict(t)
        if isinstance(copy_t.get("created_at"), datetime):
            copy_t["created_at"] = copy_t["created_at"].isoformat()
        serialized.append(copy_t)
    return {"ok": True, "trades": serialized, "pnl": pnl_info, "ml": ml_info}


@app.post("/api/v1/trade/execute")
async def execute_trade(
    req: TradeExecuteRequest,
    x_api_key: Optional[str] = Header(default=None),
    key: Optional[str] = Query(default=None),
):
    verify_key(x_api_key, key)
    pnl_info = await get_daily_pnl_status()
    if pnl_info["locked"]:
        raise HTTPException(status_code=403, detail=pnl_info["lock_reason"])

    database = get_db()
    accounts = []
    if database is not None:
        async for doc in database.accounts.find().sort("created_at", -1):
            doc["_id"] = str(doc["_id"])
            accounts.append(doc)
    else:
        accounts = memory_accounts

    if not accounts:
        raise HTTPException(status_code=400, detail="Primero registra una cuenta en la pestana Cuentas.")

    account = next((a for a in accounts if str(a.get("_id")) == str(req.account_id_ref)), accounts[0])
    symbol = req.symbol.strip().upper()
    candles_5m = await fetch_market_candles(account, symbol, limit=80, timeframe="5Min")
    candles_1h = await fetch_market_candles(account, symbol, limit=60, timeframe="1Hour")
    smc_res = analyze_smc_structure(symbol, candles_5m, candles_1h=candles_1h)
    if smc_res["pattern"] == "NONE":
        smc_res["pattern"] = req.pattern.upper()
        smc_res["side"] = req.side.upper()
        smc_res["has_signal"] = True
        smc_res["base_confidence"] = 0.65

    now_bogota = datetime.now(BOGOTA_TZ)
    history = await get_symbol_history(symbol)
    ml_res = ml_neural_agent.evaluate(
        {
            "symbol": symbol,
            "pattern": smc_res["pattern"],
            "side": req.side.upper(),
            "atr": smc_res["atr"],
            "atr_pct": smc_res["atr_pct"],
            "rsi": smc_res["rsi"],
            "ema_slope_pct": smc_res["ema_slope_pct"],
            "base_confidence": smc_res["base_confidence"],
            "environment": account.get("environment", "PAPER"),
            "hour_bogota": now_bogota.hour,
            "day_of_week": now_bogota.weekday(),
        },
        symbol_history=history,
    )

    gemini_res = await audit_signal_with_gemini(account["broker_name"], smc_res, ml_res)
    exec_res = await execute_broker_order(account, symbol, req.side.upper(), req.amount_usd)

    trade_doc = {
        "account_id_ref": str(account.get("_id", "")),
        "broker_id": account["broker_id"],
        "broker_name": account["broker_name"],
        "environment": account.get("environment", "PAPER"),
        "symbol": symbol,
        "side": req.side.upper(),
        "pattern": smc_res["pattern"],
        "macro_bias": smc_res.get("macro_bias", "NEUTRAL"),
        "entry_price": smc_res["price"],
        "tp_price": smc_res["tp_price"],
        "sl_price": smc_res["sl_price"],
        "be_active": False,
        "atr": smc_res["atr"],
        "atr_pct": smc_res["atr_pct"],
        "rsi": smc_res["rsi"],
        "ema_slope_pct": smc_res["ema_slope_pct"],
        "base_confidence": smc_res["base_confidence"],
        "gemini_confidence": gemini_res["final_confidence"],
        "ml_probability": ml_res["ml_probability"],
        "rf_probability": ml_res["rf_probability"],
        "gb_probability": ml_res["gb_probability"],
        "mlp_probability": ml_res["mlp_probability"],
        "ml_mode": ml_res["mode"],
        "hour_bogota": now_bogota.hour,
        "day_of_week": now_bogota.weekday(),
        "amount_usd": float(req.amount_usd),
        "pnl_usd": 0.0,
        "status": "OPEN",
        "result": "OPEN",
        "order_id": exec_res.get("order_id", ""),
        "reason": gemini_res["summary"],
        "created_at": datetime.now(timezone.utc),
    }

    if database is not None:
        ins = await database.trades.insert_one({**trade_doc})
        trade_id = str(ins.inserted_id)
    else:
        trade_id = str(int(datetime.now(timezone.utc).timestamp() * 1000))
        trade_doc["_id"] = trade_id
        memory_trades.insert(0, trade_doc)

    await broadcast_alert(
        f"🍏 <b>Apple Trader</b> · {req.side.upper()} {symbol} ({account['broker_name']})\n"
        f"Monto: ${req.amount_usd:.2f} | Consenso IA: {ml_res['ml_probability']}% ({ml_res['mode']})"
    )

    return {"ok": True, "trade_id": trade_id, "execution": exec_res, "ml": ml_res, "ai": gemini_res}


@app.post("/api/v1/trade/close")
async def close_trade_and_learn(
    req: TradeCloseRequest,
    x_api_key: Optional[str] = Header(default=None),
    key: Optional[str] = Query(default=None),
):
    verify_key(x_api_key, key)
    clean_result = req.result.strip().upper()
    if clean_result not in ("WIN", "LOSS"):
        raise HTTPException(status_code=400, detail="result debe ser WIN o LOSS.")

    database = get_db()
    updated_trade = None
    if database is not None:
        from bson import ObjectId
        query = {"_id": ObjectId(req.trade_id)} if ObjectId.is_valid(req.trade_id) else {"_id": req.trade_id}
        await database.trades.update_one(
            query,
            {
                "$set": {
                    "result": clean_result,
                    "status": "CLOSED",
                    "pnl_usd": float(req.pnl_usd),
                    "closed_at": datetime.now(timezone.utc),
                }
            },
        )
        updated_trade = await database.trades.find_one(query)
    else:
        for t in memory_trades:
            if str(t.get("_id")) == req.trade_id:
                t["result"] = clean_result
                t["status"] = "CLOSED"
                t["pnl_usd"] = float(req.pnl_usd)
                updated_trade = t
                break

    if not updated_trade:
        raise HTTPException(status_code=404, detail="Operacion no encontrada.")

    ml_status = await retrain_ml_from_db()
    await log_trade_to_notion(updated_trade)
    await broadcast_alert(
        f"📊 <b>Cierre {clean_result}</b> · {updated_trade.get('symbol')} ({req.pnl_usd:+.2f} USD)\n"
        f"Cerebro IA: {ml_status['mode']} ({ml_status['samples']} muestras)"
    )

    return {"ok": True, "result": clean_result, "pnl_usd": float(req.pnl_usd), "ml": ml_status}


@app.post("/api/v1/kill-switch")
async def trigger_kill_switch(
    active: bool = True,
    x_api_key: Optional[str] = Header(default=None),
    key: Optional[str] = Query(default=None),
):
    verify_key(x_api_key, key)
    memory_system_state["kill_switch"] = bool(active)
    await broadcast_alert(
        f"🛑 <b>KILL SWITCH {'ACTIVADO' if active else 'DESACTIVADO'}</b> en Apple Trader."
    )
    return {"ok": True, "kill_switch": memory_system_state["kill_switch"]}


@app.get("/{full_path:path}")
async def serve_spa(full_path: str):
    return FileResponse(str(static_dir / "index.html"))
