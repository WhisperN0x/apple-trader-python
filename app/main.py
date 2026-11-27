import random
import time
from datetime import datetime, timezone
from pathlib import Path
from typing import Dict, List, Optional

import pandas as pd
from apscheduler.schedulers.asyncio import AsyncIOScheduler
from bson import ObjectId
from fastapi import FastAPI, Header, HTTPException, Query, Request
from fastapi.responses import FileResponse
from fastapi.staticfiles import StaticFiles
from pydantic import BaseModel, Field

from app.agents.ml_trainer import (
    check_live_promotion_gate,
    get_training_summary,
    load_neural_weights_from_db,
    online_synaptic_step,
    preload_promotions_from_db,
    retrain_from_paper_and_live,
    simulate_paper_outcome,
)
from app.agents.polymathematical_engine import get_all_asset_elos, init_asset_elo_from_db
from app.agents.postmortem_agent import ask_gemini_copilot, generate_gemini_postmortem
from app.agents.risk_agent import get_daily_pnl_status
from app.agents.rl_actor_critic import get_rl_summary, load_rl_weights_from_db
from app.agents.smc_ml_agent import analyze_smc_structure, evaluate_signal_with_gemini_multimodal
from app.brokers.executor import execute_broker_order, fetch_account_equity, fetch_market_candles, fetch_open_positions
from app.config.crypto_vault import encrypt_secret
from app.config.database import connect_db, get_db, memory_accounts, memory_trades
from app.config.settings import (
    API_SECRET_KEY,
    AUTO_TRADE_ENABLED,
    BASE_STAKE_USD,
    DEFAULT_ACCOUNT_EQUITY_USD,
    LIVE_MIN_ML_PROB,
    MAX_STAKE_USD,
    PAPER_EXPLORATION_EPSILON,
    PAPER_MIN_ML_PROB,
    RETRAIN_EVERY_N_TRADES,
    SCAN_INTERVAL_SECONDS,
    SYMBOL_COOLDOWN_SECONDS,
    TELEGRAM_WEBHOOK_SECRET,
)
from app.config.state_store import (
    persist_auto_trade_state,
    persist_symbol_cooldowns,
    restore_auto_trade_state,
    restore_symbol_cooldowns,
)
from app.data.brokers_catalog import BROKERS_CATALOG
from app.services.notifier import log_trade_to_notion, send_discord_alert, send_telegram_alert
from app.services.telegram_bot import handle_telegram_update, register_telegram_webhook

app = FastAPI(
    title="Apple Trader v6.6 · Zero-Loss Production + Gemini Multimodal CIO + Meta-ML + Deep RL",
    version="6.6.0",
)
static_dir = Path(__file__).parent / "static"
app.mount("/static", StaticFiles(directory=str(static_dir)), name="static")
scheduler = AsyncIOScheduler()
_auto_trade_runtime = AUTO_TRADE_ENABLED
_trades_since_retrain = 0
_symbol_last_exec_ts: Dict[str, float] = {}


def verify_key(x_api_key: Optional[str] = Header(default=None), key: Optional[str] = Query(default=None)):
    token = x_api_key or key
    if not token or token != API_SECRET_KEY:
        raise HTTPException(status_code=401, detail="X-API-Key inválida o faltante.")


class AccountCreate(BaseModel):
    broker_id: str
    environment: str = "PAPER"
    api_key: str
    api_secret: str = ""
    account_id: str = ""
    custom_equity_usd: float = DEFAULT_ACCOUNT_EQUITY_USD
    watch_symbols: List[str] = Field(default_factory=list)
    lab_mode: bool = True
    require_paper_promotion: bool = True


class TradeExecuteRequest(BaseModel):
    account_id_ref: Optional[str] = None
    symbol: str
    side: str = "BUY"
    amount_usd: Optional[float] = None
    pnl_usd: Optional[float] = None
    rr_ratio: Optional[float] = None
    use_rl_sizing: bool = True


class BotControlRequest(BaseModel):
    auto_trade_enabled: Optional[bool] = None


class PaperLabBatchRequest(BaseModel):
    cycles: int = 30


class GeminiCopilotRequest(BaseModel):
    question: str


async def _set_auto_trade_persistent(enabled: bool, source: str = "PWA") -> bool:
    global _auto_trade_runtime
    _auto_trade_runtime = bool(enabled)
    await persist_auto_trade_state(_auto_trade_runtime, source=source)
    return _auto_trade_runtime


async def _load_accounts_raw() -> List[dict]:
    database = get_db()
    if database is not None:
        docs = []
        async for doc in database.accounts.find().sort("created_at", -1):
            doc["_id"] = str(doc["_id"])
            docs.append(doc)
        return docs
    return list(memory_accounts)


def _sanitize_account(doc: dict) -> dict:
    env = (doc.get("environment") or "PAPER").upper()
    return {
        "_id": str(doc.get("_id", "")),
        "broker_id": doc.get("broker_id", ""),
        "broker_name": doc.get("broker_name", ""),
        "environment": env,
        "account_id": doc.get("account_id", ""),
        "custom_equity_usd": float(doc.get("custom_equity_usd") or DEFAULT_ACCOUNT_EQUITY_USD),
        "watch_symbols": doc.get("watch_symbols", []),
        "lab_mode": bool(doc.get("lab_mode", env == "PAPER")),
        "require_paper_promotion": bool(doc.get("require_paper_promotion", env == "LIVE")),
        "has_api_key": bool(doc.get("api_key")),
        "has_api_secret": bool(doc.get("api_secret")),
    }


async def _build_system_snapshot() -> Dict[str, object]:
    accounts = await _load_accounts_raw()
    equity_ref = DEFAULT_ACCOUNT_EQUITY_USD
    open_positions = []
    if accounts:
        eq_info = await fetch_account_equity(accounts[0])
        equity_ref = float(eq_info["equity_usd"])
        open_positions = await fetch_open_positions(accounts[0])
    pnl_info = await get_daily_pnl_status(account_equity_usd=equity_ref)
    paper_accs = sum(1 for a in accounts if (a.get("environment") or "PAPER").upper() == "PAPER")
    live_accs = sum(1 for a in accounts if (a.get("environment") or "PAPER").upper() == "LIVE")
    return {
        "auto_trade_enabled": _auto_trade_runtime,
        "accounts_count": len(accounts),
        "paper_accounts": paper_accs,
        "live_accounts": live_accs,
        "reference_equity_usd": equity_ref,
        "open_positions": open_positions,
        "pnl": pnl_info,
        "asset_elos": get_all_asset_elos(),
        "ml_summary": get_training_summary(),
        "rl_summary": get_rl_summary(),
    }


async def _run_order(
    account: dict,
    df: pd.DataFrame,
    symbol: str,
    side: str,
    amount_usd: Optional[float] = None,
    pnl_usd: Optional[float] = None,
    smc_meta: Optional[dict] = None,
    rr_ratio: Optional[float] = None,
    exploration_mode: bool = False,
):
    global _trades_since_retrain
    env = (account.get("environment") or "PAPER").upper()
    meta = smc_meta or {}
    rl_dec = meta.get("rl_decision") or {}
    poly = meta.get("polymathematical") or {}
    ml_prob = float(meta.get("meta_ml_probability", meta.get("ml_probability", 65.0)))

    proposed_stake = float(amount_usd) if (amount_usd is not None and amount_usd > 0) else float(rl_dec.get("recommended_stake_usd", BASE_STAKE_USD))
    proposed_stake = max(1.0, min(MAX_STAKE_USD, proposed_stake))
    final_rr = float(rr_ratio) if (rr_ratio is not None and rr_ratio > 0) else float(rl_dec.get("optimal_rr_ratio", 2.0))
    sl_atr_mult = float(rl_dec.get("sl_atr_multiplier", 1.8))
    sl_price = rl_dec.get("stop_loss_price")
    tp_price = rl_dec.get("take_profit_price")

    ai_eval = await evaluate_signal_with_gemini_multimodal(
        df=df,
        broker_name=account.get("broker_name", account.get("broker_id", "Broker")),
        symbol=symbol,
        side=side,
        amount_usd=proposed_stake,
        environment=env,
        smc_meta=meta,
    )

    if env == "LIVE" and not ai_eval.get("approved", True):
        raise HTTPException(
            status_code=403,
            detail=f"Vetado por Gemini Multimodal CIO Council: {ai_eval.get('reason', 'Riesgo visual/fundamental.')}",
        )

    gemini_mult = float(ai_eval.get("gemini_size_multiplier", 1.0))
    final_stake = round(max(1.0, min(MAX_STAKE_USD, proposed_stake * (gemini_mult if gemini_mult > 0 else 0.5))), 2)

    exec_res = await execute_broker_order(
        account,
        symbol,
        side,
        final_stake,
        rr_ratio=final_rr,
        stop_loss_price=sl_price,
        take_profit_price=tp_price,
    )

    cooldown_key = f"{account.get('_id', 'acc')}::{env}::{symbol.upper()}"
    _symbol_last_exec_ts[cooldown_key] = time.time()
    await persist_symbol_cooldowns(_symbol_last_exec_ts)

    outcome_label = "OPEN"
    mae_usd = 0.0
    final_pnl = float(pnl_usd) if pnl_usd is not None else 0.0
    if env == "PAPER" and pnl_usd is None:
        sim = simulate_paper_outcome(
            ml_prob,
            final_rr,
            final_stake,
            sl_atr_multiplier=sl_atr_mult,
            exploration_mode=exploration_mode,
        )
        final_pnl = sim["pnl_usd"]
        outcome_label = sim["outcome"]
        mae_usd = sim["mae_usd"]
    elif final_pnl > 0:
        outcome_label = "WIN"
    elif final_pnl < 0:
        outcome_label = "LOSS"

    poly_clean = {k: v for k, v in poly.items() if k != "kalman_series"}
    trade_doc = {
        "broker_id": account.get("broker_id", ""),
        "broker_name": account.get("broker_name", ""),
        "environment": env,
        "learning_source": env == "PAPER",
        "exploration_mode": exploration_mode,
        "symbol": exec_res["symbol"],
        "side": exec_res["side"],
        "amount_usd": final_stake,
        "account_equity_usd": rl_dec.get("account_equity_usd", DEFAULT_ACCOUNT_EQUITY_USD),
        "risk_pct_applied": round(float(rl_dec.get("risk_pct_applied", 1.0)) * gemini_mult, 2),
        "rr_ratio": round(final_rr, 2),
        "sl_atr_multiplier": round(sl_atr_mult, 2),
        "stop_loss_price": sl_price,
        "take_profit_price": tp_price,
        "rl_action_id": int(rl_dec.get("action_id", 2)),
        "rl_action_name": rl_dec.get("action_name", "STANDARD_1.0X"),
        "rl_state_value_v": rl_dec.get("state_value_v", 0.0),
        "gemini_verdict": ai_eval.get("verdict", "APPROVE_100"),
        "gemini_bull_case": ai_eval.get("bull_case", ""),
        "gemini_bear_case": ai_eval.get("bear_case", ""),
        "polymathematical": poly_clean,
        "pnl_usd": round(final_pnl, 2),
        "mae_usd": mae_usd,
        "outcome": outcome_label,
        "status": exec_res["status"],
        "ml_probability": ai_eval["ml_probability"],
        "meta_ml_probability": meta.get("meta_ml_probability", ai_eval["ml_probability"]),
        "online_nn_probability": meta.get("online_nn_probability", ai_eval["ml_probability"]),
        "rf_probability": meta.get("rf_probability", ai_eval["ml_probability"]),
        "gb_probability": meta.get("gb_probability", ai_eval["ml_probability"]),
        "mlp_probability": meta.get("mlp_probability", ai_eval["ml_probability"]),
        "pattern": ai_eval.get("pattern", meta.get("pattern", "SMC")),
        "session": meta.get("session", "NEW_YORK"),
        "hour_utc": meta.get("hour_utc", datetime.now(timezone.utc).hour),
        "momentum": meta.get("momentum", 0.0),
        "volatility": meta.get("volatility", 0.005),
        "rsi_proxy": meta.get("rsi_proxy", 50.0),
        "structure_score": meta.get("structure_score", 0.7),
        "spread_ratio": meta.get("spread_ratio", 0.003),
        "reason": ai_eval["reason"],
        "created_at": datetime.now(timezone.utc),
    }

    database = get_db()
    if database is not None:
        res = await database.trades.insert_one({**trade_doc})
        trade_doc["_id"] = str(res.inserted_id)
    else:
        trade_doc["_id"] = str(int(datetime.now(timezone.utc).timestamp() * 1000000))
        memory_trades.insert(0, trade_doc)

    rl_step = await online_synaptic_step(trade_doc)
    trade_doc["rl_reward"] = rl_step.get("reward", 0.0)

    _trades_since_retrain += 1
    if _trades_since_retrain >= RETRAIN_EVERY_N_TRADES:
        _trades_since_retrain = 0
        await retrain_from_paper_and_live()

    alert_msg = (
        f"Apple Trader v6.6 [{env}] · {exec_res['side']} {exec_res['symbol']} ({account.get('broker_name')})
"
        f"Gemini CIO: {trade_doc['gemini_verdict']} | Meta-ML: {trade_doc['meta_ml_probability']}% | RL: {trade_doc['rl_action_name']} (${final_stake:.2f}) | PnL: ${final_pnl:.2f}"
    )
    await send_telegram_alert(alert_msg)
    await send_discord_alert(alert_msg)
    await log_trade_to_notion(trade_doc)

    clean_trade = {k: (v.isoformat() if isinstance(v, datetime) else v) for k, v in trade_doc.items()}
    return {"trade": clean_trade, "execution": exec_res, "ai": ai_eval, "rl_decision": rl_dec, "polymathematical": poly_clean}


async def autonomous_tick():
    global _auto_trade_runtime
    if not _auto_trade_runtime:
        return
    accounts = await _load_accounts_raw()
    now_ts = time.time()

    for acc in accounts:
        env = (acc.get("environment") or "PAPER").upper()
        eq_info = await fetch_account_equity(acc)
        equity_usd = float(eq_info["equity_usd"])
        pnl_status = await get_daily_pnl_status(account_equity_usd=equity_usd)

        if env == "LIVE" and pnl_status["locked"]:
            continue

        open_pos = await fetch_open_positions(acc)
        open_syms = {str(p.get("symbol", "")).upper().replace("/", "") for p in open_pos}

        symbols = acc.get("watch_symbols") or []
        if not symbols:
            broker = next((b for b in BROKERS_CATALOG if b["id"] == acc.get("broker_id")), None)
            if broker and broker.get("assets"):
                symbols = [a["symbol"] for a in broker["assets"]]

        scan_list = symbols if env == "PAPER" else symbols[:6]
        for sym in scan_list:
            norm_sym = sym.upper().replace("/", "")
            if env == "LIVE" and norm_sym in open_syms:
                continue

            cooldown_key = f"{acc.get('_id', 'acc')}::{env}::{sym.upper()}"
            last_ts = float(_symbol_last_exec_ts.get(cooldown_key, 0.0))
            if (now_ts - last_ts) < SYMBOL_COOLDOWN_SECONDS:
                continue

            explore = (env == "PAPER") and (random.random() < PAPER_EXPLORATION_EPSILON)
            df = await fetch_market_candles(acc.get("broker_id", ""), sym, env)
            smc = analyze_smc_structure(
                df,
                symbol=sym,
                environment=env,
                account_equity_usd=equity_usd,
                consecutive_losses=pnl_status.get("consecutive_losses", 0),
                explore=explore,
            )
            prob = float(smc["meta_ml_probability"])
            rl_dec = smc["rl_decision"]

            if env == "PAPER":
                if (prob >= PAPER_MIN_ML_PROB and rl_dec.get("should_execute", True)) or explore:
                    await _run_order(
                        acc,
                        df,
                        sym,
                        smc["side"],
                        amount_usd=None,
                        pnl_usd=None,
                        smc_meta=smc,
                        rr_ratio=None,
                        exploration_mode=explore,
                    )
            else:
                if prob < LIVE_MIN_ML_PROB or not rl_dec.get("should_execute", True):
                    continue
                gate = check_live_promotion_gate(
                    sym,
                    smc["pattern"],
                    smc["hour_utc"],
                    strict_gate=bool(acc.get("require_paper_promotion", True)),
                )
                if gate["allowed"]:
                    try:
                        await _run_order(
                            acc,
                            df,
                            sym,
                            smc["side"],
                            amount_usd=None,
                            pnl_usd=None,
                            smc_meta=smc,
                            rr_ratio=None,
                            exploration_mode=False,
                        )
                    except HTTPException:
                        continue


@app.on_event("startup")
async def on_startup():
    global _auto_trade_runtime, _symbol_last_exec_ts
    await connect_db()
    _auto_trade_runtime = await restore_auto_trade_state()
    _symbol_last_exec_ts = await restore_symbol_cooldowns()
    await init_asset_elo_from_db()
    await preload_promotions_from_db()
    await load_neural_weights_from_db()
    await load_rl_weights_from_db()
    await retrain_from_paper_and_live()
    await register_telegram_webhook()
    if not scheduler.running:
        scheduler.add_job(autonomous_tick, "interval", seconds=SCAN_INTERVAL_SECONDS, id="bot_loop", replace_existing=True)
        scheduler.add_job(retrain_from_paper_and_live, "interval", minutes=20, id="ml_retrain_loop", replace_existing=True)
        scheduler.add_job(generate_gemini_postmortem, "cron", hour=23, minute=45, id="gemini_postmortem_nightly", replace_existing=True)
        scheduler.start()


@app.get("/health")
async def health():
    return {
        "ok": True,
        "version": "6.6.0",
        "persistence": "ZERO_LOSS_MONGODB_ATLAS_STATE_STORE",
        "ai_core": "GEMINI_MULTIMODAL_CIO_VISION_DEBATE_SEARCH",
        "ml_core": "META_ENSEMBLE_ONLINE_NN_RF_ET_GB",
        "rl_core": "DUELING_DQN_ACTOR_CRITIC",
        "profit_protection": "TRAILING_PROFIT_LOCK_PERSISTENT",
        "status": "ONLINE",
        "auto_trade_enabled": _auto_trade_runtime,
    }


@app.post("/api/v1/telegram/webhook")
async def telegram_webhook_endpoint(
    request: Request,
    x_telegram_bot_api_secret_token: Optional[str] = Header(default=None),
):
    if TELEGRAM_WEBHOOK_SECRET and x_telegram_bot_api_secret_token != TELEGRAM_WEBHOOK_SECRET:
        raise HTTPException(status_code=401, detail="Secret token de Telegram inválido.")
    update = await request.json()
    return await handle_telegram_update(update, _build_system_snapshot, _set_auto_trade_persistent)


@app.post("/api/v1/telegram/setup-webhook")
async def setup_telegram_webhook_endpoint(
    x_api_key: Optional[str] = Header(default=None),
    key: Optional[str] = Query(default=None),
):
    verify_key(x_api_key, key)
    res = await register_telegram_webhook()
    return {"ok": True, **res}


@app.get("/api/v1/status")
async def bot_status(x_api_key: Optional[str] = Header(default=None), key: Optional[str] = Query(default=None)):
    verify_key(x_api_key, key)
    snap = await _build_system_snapshot()
    return {"ok": True, **snap}


@app.post("/api/v1/gemini/copilot")
async def gemini_copilot_endpoint(
    req: GeminiCopilotRequest,
    x_api_key: Optional[str] = Header(default=None),
    key: Optional[str] = Query(default=None),
):
    verify_key(x_api_key, key)
    snap = await _build_system_snapshot()
    res = await ask_gemini_copilot(req.question, snap)
    return {"ok": True, **res}


@app.post("/api/v1/gemini/postmortem")
async def gemini_postmortem_endpoint(
    x_api_key: Optional[str] = Header(default=None),
    key: Optional[str] = Query(default=None),
):
    verify_key(x_api_key, key)
    report = await generate_gemini_postmortem()
    await send_telegram_alert(f"Apple Trader v6.6 · Post-Mortem Gemini:
{report['diagnosis']}")
    return {"ok": True, "postmortem": report}


@app.post("/api/v1/bot/control")
async def control_bot(
    req: BotControlRequest,
    x_api_key: Optional[str] = Header(default=None),
    key: Optional[str] = Query(default=None),
):
    verify_key(x_api_key, key)
    if req.auto_trade_enabled is not None:
        await _set_auto_trade_persistent(bool(req.auto_trade_enabled), source="PWA_UI")
    return {"ok": True, "auto_trade_enabled": _auto_trade_runtime}


@app.get("/api/v1/ml/insights")
async def ml_insights(x_api_key: Optional[str] = Header(default=None), key: Optional[str] = Query(default=None)):
    verify_key(x_api_key, key)
    return {"ok": True, "summary": get_training_summary(), "rl_summary": get_rl_summary(), "asset_elos": get_all_asset_elos()}


@app.post("/api/v1/ml/retrain")
async def trigger_retrain(x_api_key: Optional[str] = Header(default=None), key: Optional[str] = Query(default=None)):
    verify_key(x_api_key, key)
    summary = await retrain_from_paper_and_live()
    return {"ok": True, "summary": summary, "rl_summary": get_rl_summary()}


@app.post("/api/v1/paper/simulate-batch")
async def simulate_paper_batch(
    req: PaperLabBatchRequest,
    x_api_key: Optional[str] = Header(default=None),
    key: Optional[str] = Query(default=None),
):
    verify_key(x_api_key, key)
    accounts = await _load_accounts_raw()
    paper_acc = next((a for a in accounts if (a.get("environment") or "PAPER").upper() == "PAPER"), None)
    if not paper_acc:
        raise HTTPException(status_code=400, detail="Registra primero una cuenta PAPER (Demo) en la pestaña Cuentas.")

    eq_info = await fetch_account_equity(paper_acc)
    equity_usd = float(eq_info["equity_usd"])
    symbols = paper_acc.get("watch_symbols") or ["AAPL", "NVDA", "MSFT", "QQQ", "BTC/USD", "XAU_USD"]
    cycles = max(1, min(500, int(req.cycles)))
    for i in range(cycles):
        sym = symbols[i % len(symbols)]
        explore = (i % 3 == 0)
        df = await fetch_market_candles(paper_acc.get("broker_id", ""), sym, "PAPER")
        smc = analyze_smc_structure(
            df,
            symbol=sym,
            environment="PAPER",
            account_equity_usd=equity_usd,
            consecutive_losses=0,
            explore=explore,
        )
        await _run_order(
            paper_acc,
            df,
            sym,
            smc["side"],
            amount_usd=None,
            pnl_usd=None,
            smc_meta=smc,
            rr_ratio=None,
            exploration_mode=explore,
        )

    summary = await retrain_from_paper_and_live()
    return {"ok": True, "executed_cycles": cycles, "summary": summary, "rl_summary": get_rl_summary()}


@app.get("/api/v1/brokers")
async def list_brokers():
    return {"ok": True, "brokers": BROKERS_CATALOG}


@app.get("/api/v1/accounts")
async def get_accounts(x_api_key: Optional[str] = Header(default=None), key: Optional[str] = Query(default=None)):
    verify_key(x_api_key, key)
    raw = await _load_accounts_raw()
    return {"ok": True, "accounts": [_sanitize_account(doc) for doc in raw]}


@app.post("/api/v1/accounts")
async def create_account(
    payload: AccountCreate,
    x_api_key: Optional[str] = Header(default=None),
    key: Optional[str] = Query(default=None),
):
    verify_key(x_api_key, key)
    broker = next((b for b in BROKERS_CATALOG if b["id"] == payload.broker_id), None)
    if not broker:
        raise HTTPException(status_code=400, detail="Broker no encontrado en el catálogo.")

    env = payload.environment.upper()
    symbols = payload.watch_symbols or [a["symbol"] for a in broker.get("assets", [])]
    item = {
        "_id": str(int(datetime.now(timezone.utc).timestamp() * 1000)),
        "broker_id": broker["id"],
        "broker_name": broker["name"],
        "environment": env,
        "api_key": encrypt_secret(payload.api_key.strip()),
        "api_secret": encrypt_secret(payload.api_secret.strip()),
        "account_id": payload.account_id.strip(),
        "custom_equity_usd": float(payload.custom_equity_usd or DEFAULT_ACCOUNT_EQUITY_USD),
        "watch_symbols": symbols,
        "lab_mode": bool(payload.lab_mode) if env == "PAPER" else False,
        "require_paper_promotion": bool(payload.require_paper_promotion) if env == "LIVE" else False,
        "created_at": datetime.now(timezone.utc),
    }

    database = get_db()
    if database is not None:
        res = await database.accounts.insert_one({**item})
        item["_id"] = str(res.inserted_id)
    else:
        memory_accounts.insert(0, item)

    return {"ok": True, "account": _sanitize_account(item)}


@app.delete("/api/v1/accounts/{acc_id}")
async def delete_account(
    acc_id: str,
    x_api_key: Optional[str] = Header(default=None),
    key: Optional[str] = Query(default=None),
):
    verify_key(x_api_key, key)
    database = get_db()
    if database is not None:
        try:
            await database.accounts.delete_one({"_id": ObjectId(acc_id)})
        except Exception:
            await database.accounts.delete_one({"_id": acc_id})
    else:
        memory_accounts[:] = [a for a in memory_accounts if str(a.get("_id")) != acc_id]
    return {"ok": True}


@app.get("/api/v1/trades")
async def get_trades(
    limit: int = Query(default=100, ge=1, le=2000),
    x_api_key: Optional[str] = Header(default=None),
    key: Optional[str] = Query(default=None),
):
    verify_key(x_api_key, key)
    pnl_info = await get_daily_pnl_status()
    database = get_db()
    if database is not None:
        docs = []
        async for doc in database.trades.find().sort("created_at", -1).limit(limit):
            doc["_id"] = str(doc["_id"])
            if isinstance(doc.get("created_at"), datetime):
                doc["created_at"] = doc["created_at"].isoformat()
            docs.append(doc)
        return {"ok": True, "trades": docs, "pnl": pnl_info}

    clean_mem = []
    for item in memory_trades[:limit]:
        copy_item = {k: (v.isoformat() if isinstance(v, datetime) else v) for k, v in item.items()}
        clean_mem.append(copy_item)
    return {"ok": True, "trades": clean_mem, "pnl": pnl_info}


@app.post("/api/v1/trade/execute")
async def execute_trade(
    req: TradeExecuteRequest,
    x_api_key: Optional[str] = Header(default=None),
    key: Optional[str] = Query(default=None),
):
    verify_key(x_api_key, key)
    accounts = await _load_accounts_raw()
    if not accounts:
        raise HTTPException(status_code=400, detail="Primero agrega una cuenta de broker en la pestaña Cuentas.")

    account = next((a for a in accounts if str(a.get("_id")) == str(req.account_id_ref)), accounts[0])
    env = (account.get("environment") or "PAPER").upper()
    eq_info = await fetch_account_equity(account)
    equity_usd = float(eq_info["equity_usd"])
    pnl_info = await get_daily_pnl_status(account_equity_usd=equity_usd)

    if env == "LIVE" and pnl_info["locked"]:
        raise HTTPException(status_code=403, detail=pnl_info["lock_reason"] or "Candado diario LIVE activo.")

    df = await fetch_market_candles(account.get("broker_id", ""), req.symbol, env)
    smc = analyze_smc_structure(
        df,
        symbol=req.symbol,
        environment=env,
        account_equity_usd=equity_usd,
        consecutive_losses=pnl_info.get("consecutive_losses", 0),
        explore=False,
    )

    if env == "LIVE" and bool(account.get("require_paper_promotion", True)):
        gate = check_live_promotion_gate(req.symbol, smc["pattern"], smc["hour_utc"], strict_gate=True)
        if not gate["allowed"]:
            raise HTTPException(status_code=403, detail=gate["reason"])

    manual_amount = None if req.use_rl_sizing else req.amount_usd
    manual_rr = None if req.use_rl_sizing else req.rr_ratio

    result = await _run_order(
        account,
        df,
        req.symbol,
        req.side,
        amount_usd=manual_amount,
        pnl_usd=req.pnl_usd,
        smc_meta=smc,
        rr_ratio=manual_rr,
        exploration_mode=(env == "PAPER"),
    )
    return {"ok": True, **result}


@app.get("/")
async def root():
    return FileResponse(str(static_dir / "index.html"))


@app.get("/{full_path:path}")
async def serve_spa(full_path: str):
    file_candidate = static_dir / full_path
    if full_path and file_candidate.exists() and file_candidate.is_file():
        return FileResponse(str(file_candidate))
    return FileResponse(str(static_dir / "index.html"))
