import uuid
from datetime import datetime, timezone
from typing import Optional
from contextlib import asynccontextmanager

from fastapi import FastAPI, HTTPException
from fastapi.staticfiles import StaticFiles
from fastapi.responses import FileResponse
from pydantic import BaseModel
from apscheduler.schedulers.asyncio import AsyncIOScheduler

from app.services.database import get_db, MEMORY_STORE, DEFAULT_BOT_STATE
from app.services.vault import encrypt_secret, decrypt_secret
from app.services.broker_connector import (
    SUPPORTED_BROKERS,
    fetch_account_equity,
    fetch_market_candles,
    execute_broker_order,
)
from app.services.telemetry import broadcast_event
from app.agents.smc_agent import analyze_smc_and_patterns
from app.agents.ml_neural_agent import neural_brain
from app.agents.deep_sequence_agent import deep_sequence_agent
from app.agents.gemini_agent import audit_with_gemini_and_neural
from app.agents.backtest_agent import run_symbol_backtest
from app.agents.risk_agent import (
    calculate_position_for_account,
    evaluate_global_risk_guards,
    update_trailing_profit_lock,
    check_correlation_and_exposure,
)

scheduler = AsyncIOScheduler()


async def _load_collection(name: str) -> list[dict]:
    db = await get_db()
    if db is not None:
        return await db[name].find({}, {"_id": 0}).to_list(1000)
    return MEMORY_STORE[name]


async def _save_item(name: str, item: dict, key_field: str = "id"):
    db = await get_db()
    if db is not None:
        await db[name].update_one({key_field: item[key_field]}, {"$set": item}, upsert=True)
    else:
        items = MEMORY_STORE[name]
        for idx, existing in enumerate(items):
            if existing.get(key_field) == item.get(key_field):
                items[idx] = item
                return
        items.append(item)


async def _delete_item(name: str, item_id: str):
    db = await get_db()
    if db is not None:
        await db[name].delete_one({"id": item_id})
    else:
        MEMORY_STORE[name] = [x for x in MEMORY_STORE[name] if x.get("id") != item_id]


async def _get_bot_state() -> dict:
    db = await get_db()
    if db is not None:
        st = await db["bot_state"].find_one({"_id": "singleton"}, {"_id": 0})
        if st:
            merged = {**DEFAULT_BOT_STATE, **st}
            return merged
        await db["bot_state"].insert_one({"_id": "singleton", **DEFAULT_BOT_STATE})
    return {**DEFAULT_BOT_STATE, **MEMORY_STORE["bot_state"]}


async def _save_bot_state(state: dict):
    db = await get_db()
    if db is not None:
        await db["bot_state"].update_one({"_id": "singleton"}, {"$set": state}, upsert=True)
    else:
        MEMORY_STORE["bot_state"] = state


def _find_creds_for_broker(accounts: list[dict], broker_hint: str) -> dict:
    for acc in accounts:
        if acc.get("broker", "").lower() == broker_hint.lower() and acc.get("encrypted_api_key"):
            return {
                "api_key": decrypt_secret(acc.get("encrypted_api_key", "")),
                "api_secret": decrypt_secret(acc.get("encrypted_api_secret", "")),
                "mode": acc.get("mode", "PAPER"),
            }
    return {}


async def _finalize_trade_closure(target: dict, result: str, pnl_usd: float, reason_note: str = ""):
    target["status"] = "CLOSED"
    target["result"] = result
    target["pnl_usd"] = round(float(pnl_usd), 2)
    target["closed_at"] = datetime.now(timezone.utc).isoformat()
    if reason_note:
        target["close_reason"] = reason_note
    await _save_item("trades", target)

    accounts = await _load_collection("accounts")
    for acc in accounts:
        if acc["id"] == target["account_id"]:
            acc["balance"] = round(float(acc["balance"]) + target["pnl_usd"], 2)
            await _save_item("accounts", acc)

    state = await _get_bot_state()
    state = update_trailing_profit_lock(state, target["pnl_usd"])
    await _save_bot_state(state)

    assets = await _load_collection("assets")
    for ast in assets:
        if ast["id"] == target.get("asset_id"):
            ast["active_position"] = None
            await _save_item("assets", ast)

    all_trades = await _load_collection("trades")
    neural_brain.fit(all_trades)
    deep_sequence_agent.fit(all_trades)

    await broadcast_event(
        f"Cierre {result}: {target['symbol']} (${target['pnl_usd']:+.2f})",
        f"{reason_note} | PnL Día: ${state['daily_pnl']:.2f} | Piso Trailing: ${state['trailing_floor']:.2f} | Muestras IA: {neural_brain.train_count}",
        symbol=target["symbol"],
        result=result,
        pnl_usd=target["pnl_usd"],
    )
    return state


async def autonomous_position_monitor():
    """
    Vigilante cada 10s:
    1) Mueve SL a Break-Even cuando el precio avanza >= break_even_r * riesgo inicial.
    2) Cierra automáticamente en TP o SL, actualiza saldo y reentrena las redes neuronales.
    """
    trades = await _load_collection("trades")
    open_trades = [t for t in trades if t.get("status") == "OPEN"]
    if not open_trades:
        return

    state = await _get_bot_state()
    be_trigger_r = float(state.get("break_even_r", 1.2))
    accounts = await _load_collection("accounts")
    assets = await _load_collection("assets")
    asset_map = {a["id"]: a for a in assets}

    price_cache: dict[str, float] = {}
    for t in open_trades:
        sym = t["symbol"]
        if sym not in price_cache:
            ast = asset_map.get(t.get("asset_id"), {})
            broker_hint = ast.get("broker_hint", "binance")
            creds = _find_creds_for_broker(accounts, broker_hint)
            df, _ = await fetch_market_candles(sym, periods=25, timeframe=ast.get("timeframe", "15m"), broker_hint=broker_hint, creds=creds)
            price_cache[sym] = float(df["close"].iloc[-1])

        live_price = price_cache[sym]
        entry = float(t["entry_price"])
        sl = float(t["stop_loss"])
        tp = float(t["take_profit"])
        side = t["side"].upper()
        initial_risk_dist = abs(entry - float(t.get("initial_stop_loss", sl)))

        # 1. Break-Even automático si avanza >= 1.2R
        if not t.get("break_even_applied", False) and initial_risk_dist > 0:
            fav_move = (live_price - entry) if side == "BUY" else (entry - live_price)
            if fav_move >= initial_risk_dist * be_trigger_r:
                t["stop_loss"] = round(entry, 5)
                t["break_even_applied"] = True
                await _save_item("trades", t)
                await broadcast_event(
                    f"Break-Even Activado: {sym}",
                    f"Stop Loss movido a precio de entrada ({entry}) tras avanzar +{be_trigger_r}R.",
                    symbol=sym,
                )
                sl = entry

        # 2. Evaluación automática de Take Profit o Stop Loss
        hit_tp = (live_price >= tp) if side == "BUY" else (live_price <= tp)
        hit_sl = (live_price <= sl) if side == "BUY" else (live_price >= sl)

        if hit_tp:
            rr = abs(tp - entry) / max(initial_risk_dist, 1e-8)
            pnl_win = round(float(t["risk_usd"]) * rr, 2)
            await _finalize_trade_closure(t, "WIN", pnl_win, reason_note=f"Take Profit alcanzado en {live_price}")
        elif hit_sl:
            if t.get("break_even_applied", False) and abs(sl - entry) < 1e-6:
                await _finalize_trade_closure(t, "WIN", 0.0, reason_note=f"Cierre protegido en Break-Even ({live_price})")
            else:
                await _finalize_trade_closure(t, "LOSS", -abs(float(t["risk_usd"])), reason_note=f"Stop Loss alcanzado en {live_price}")


async def _open_order_across_accounts(
    asset: dict,
    signal: dict,
    blended_prob: float,
    neural_eval: dict,
    seq_eval: dict,
    verdict: dict,
    enabled_accounts: list[dict],
    direct_enabled: bool,
    auto_triggered: bool = False,
) -> tuple[list[dict], list[dict]]:
    allocations = []
    created_trades = []
    for acc in enabled_accounts:
        pos = calculate_position_for_account(acc, signal, neural_eval["size_multiplier"])
        if pos["allowed"]:
            broker_exec = await execute_broker_order(
                broker=acc["broker"],
                mode=acc["mode"],
                api_key=decrypt_secret(acc.get("encrypted_api_key", "")),
                api_secret=decrypt_secret(acc.get("encrypted_api_secret", "")),
                account_id=acc.get("account_external_id", ""),
                symbol=asset["symbol"],
                side=signal["side"],
                units=pos["units"],
                stop_loss=signal["stop_loss"],
                take_profit=signal["take_profit"],
                direct_enabled=direct_enabled,
            )
            pos["broker_exec"] = broker_exec
            allocations.append(pos)
            tr_id = f"trd_{uuid.uuid4().hex[:8]}"
            trade_doc = {
                "id": tr_id,
                "asset_id": asset["id"],
                "symbol": asset["symbol"],
                "side": signal["side"],
                "pattern": signal["pattern"],
                "account_id": acc["id"],
                "account_name": acc["name"],
                "account_mode": acc["mode"],
                "entry_price": signal["price"],
                "initial_stop_loss": signal["stop_loss"],
                "stop_loss": signal["stop_loss"],
                "take_profit": signal["take_profit"],
                "break_even_applied": False,
                "units": pos["units"],
                "risk_usd": pos["risk_usd"],
                "neural_prob": blended_prob,
                "features": neural_eval["features"],
                "seq_features": seq_eval["seq_features"],
                "broker_exec": broker_exec,
                "gemini_reasoning": verdict["reasoning"],
                "status": "OPEN",
                "result": "PENDING",
                "pnl_usd": 0.0,
                "auto_triggered": auto_triggered,
                "opened_at": datetime.now(timezone.utc).isoformat(),
            }
            await _save_item("trades", trade_doc)
            created_trades.append(trade_doc)

    if allocations:
        asset["active_position"] = {
            "side": signal["side"],
            "entry": signal["price"],
            "stop_loss": signal["stop_loss"],
            "take_profit": signal["take_profit"],
            "accounts_count": len(allocations),
            "trade_ids": [t["id"] for t in created_trades],
        }
        await _save_item("assets", asset)
        origin_lbl = "AUTO-EJECUCIÓN IA" if auto_triggered else "EJECUCIÓN MANUAL"
        await broadcast_event(
            f"[{origin_lbl}] {signal['side']} en {asset['symbol']}",
            f"Replicada en {len(allocations)} cuenta(s) | IA: {blended_prob*100:.1f}% | {verdict['reasoning']}",
            symbol=asset["symbol"],
            result="AUTO_OPEN",
        )
    return allocations, created_trades


async def autonomous_market_scan():
    state = await _get_bot_state()
    if not state.get("is_running", False):
        return

    accounts = await _load_collection("accounts")
    active_accounts = [a for a in accounts if a.get("enabled", True)]
    guard = evaluate_global_risk_guards(state, active_accounts)
    if not guard["can_trade"]:
        return

    assets = await _load_collection("assets")
    active_assets = [x for x in assets if not x.get("paused", False)]
    min_conf = float(state.get("min_neural_confidence", 0.62))
    direct_enabled = bool(state.get("direct_execution_enabled", False))

    for asset in active_assets:
        creds = _find_creds_for_broker(accounts, asset.get("broker_hint", "binance"))
        df, feed_src = await fetch_market_candles(
            asset["symbol"],
            periods=60,
            timeframe=asset.get("timeframe", "15m"),
            broker_hint=asset.get("broker_hint", "binance"),
            creds=creds,
        )
        signal = analyze_smc_and_patterns(asset["symbol"], df)
        closes = df["close"].tolist()
        is_live = any(a.get("mode") == "LIVE" for a in active_accounts)
        neural_eval = neural_brain.predict(signal, closes, is_live=is_live)
        seq_eval = deep_sequence_agent.evaluate(df, neural_eval["combined_probability"])
        blended_prob = round((neural_eval["combined_probability"] * 0.6) + (seq_eval["seq_probability"] * 0.4), 3)
        neural_eval["combined_probability"] = blended_prob
        neural_eval["gemini_memory_context"] += (
            f" | Feed: {feed_src} | Secuencia 50v ({seq_eval['backend']}): {seq_eval['seq_probability']*100:.1f}%, "
            f"Agotamiento={seq_eval['exhaustion_score']*100:.0f}%."
        )
        verdict = await audit_with_gemini_and_neural(signal, neural_eval)

        asset["last_price"] = signal["price"]
        asset["last_signal"] = signal["pattern"]
        asset["last_side"] = signal["side"]
        asset["stop_loss"] = signal["stop_loss"]
        asset["take_profit"] = signal["take_profit"]
        asset["ob_low"] = signal["ob_low"]
        asset["ob_high"] = signal["ob_high"]
        asset["feed_source"] = feed_src
        asset["neural_prob"] = round(blended_prob * 100, 1)
        asset["mlp_prob"] = round(neural_eval["mlp_probability"] * 100, 1)
        asset["rf_prob"] = round(neural_eval["rf_probability"] * 100, 1)
        asset["seq_prob"] = round(seq_eval["seq_probability"] * 100, 1)
        asset["exhaustion_score"] = round(seq_eval["exhaustion_score"] * 100, 1)
        asset["gemini_note"] = verdict["reasoning"]
        asset["candles"] = [round(c, 5) for c in closes[-28:]]
        asset["updated_at"] = datetime.now(timezone.utc).isoformat()
        await _save_item("assets", asset)

        # Apertura 100% autónoma cuando se superan los 4 candados de seguridad
        all_trades = await _load_collection("trades")
        open_trades = [t for t in all_trades if t.get("status") == "OPEN"]
        corr_ok, _ = check_correlation_and_exposure(asset["symbol"], open_trades, state)

        if (
            corr_ok
            and not seq_eval["exhaustion_alert"]
            and blended_prob >= min_conf
            and verdict.get("approved", False)
        ):
            await _open_order_across_accounts(
                asset=asset,
                signal=signal,
                blended_prob=blended_prob,
                neural_eval=neural_eval,
                seq_eval=seq_eval,
                verdict=verdict,
                enabled_accounts=active_accounts,
                direct_enabled=direct_enabled,
                auto_triggered=True,
            )


@asynccontextmanager
async def lifespan(app: FastAPI):
    trades = await _load_collection("trades")
    neural_brain.fit(trades)
    deep_sequence_agent.fit(trades)
    scheduler.add_job(autonomous_position_monitor, "interval", seconds=10, id="position_monitor", replace_existing=True)
    scheduler.add_job(autonomous_market_scan, "interval", seconds=30, id="market_scan", replace_existing=True)
    scheduler.start()
    yield
    scheduler.shutdown(wait=False)


app = FastAPI(title="Apple Trader Neural Pro", version="9.0.0", lifespan=lifespan)
app.mount("/static", StaticFiles(directory="static"), name="static")


class AccountCreate(BaseModel):
    name: str
    broker: str
    mode: str = "PAPER"
    balance: float = 1000.0
    risk_pct: float = 1.0
    api_key: str = ""
    api_secret: str = ""
    account_id: str = ""


class AssetCreate(BaseModel):
    symbol: str
    timeframe: str = "15m"
    broker_hint: str = "binance"


class ManualOrderRequest(BaseModel):
    asset_id: str
    side: str
    account_id: Optional[str] = None


class TradeCloseRequest(BaseModel):
    trade_id: str
    result: str
    pnl_usd: float


class RiskSettingsUpdate(BaseModel):
    daily_target: float
    max_daily_loss: float
    trailing_lock_ratio: float
    min_neural_confidence: float
    max_concurrent_trades: int
    max_per_correlation_group: int
    break_even_r: float


class ChatCommandRequest(BaseModel):
    message: str


@app.get("/")
async def root():
    return FileResponse("static/index.html")


@app.get("/ping")
async def keep_alive_ping():
    return {"pong": True, "ts": datetime.now(timezone.utc).isoformat()}


@app.get("/health")
async def health():
    return {
        "status": "online",
        "engine": "Apple Trader Neural Pro v9.0 Autonomous",
        "security_lock": "none_direct_access",
        "sequence_backend": deep_sequence_agent.backend_name,
    }


@app.get("/api/v1/dashboard")
async def get_dashboard():
    state = await _get_bot_state()
    accounts = await _load_collection("accounts")
    assets = await _load_collection("assets")
    trades = await _load_collection("trades")

    safe_accounts = []
    total_balance = 0.0
    for acc in accounts:
        bal = float(acc.get("balance", 0.0))
        if acc.get("enabled", True):
            total_balance += bal
        safe_accounts.append({
            "id": acc["id"],
            "name": acc["name"],
            "broker": acc["broker"],
            "broker_info": SUPPORTED_BROKERS.get(acc["broker"].lower(), {}),
            "mode": acc["mode"],
            "balance": bal,
            "risk_pct": acc.get("risk_pct", 1.0),
            "enabled": acc.get("enabled", True),
            "has_credentials": bool(acc.get("encrypted_api_key")),
        })

    return {
        "bot_state": state,
        "total_balance": round(total_balance, 2),
        "accounts": safe_accounts,
        "brokers_catalog": SUPPORTED_BROKERS,
        "assets": assets,
        "recent_trades": list(reversed(trades[-30:])),
        "neural_status": {
            "is_trained": neural_brain.is_trained,
            "train_count": neural_brain.train_count,
            "min_required": neural_brain.min_samples,
            "accuracy": neural_brain.train_accuracy,
            "sequence_backend": deep_sequence_agent.backend_name,
            "sequence_trained": deep_sequence_agent.is_trained,
            "pattern_stats": neural_brain.pattern_stats,
            "symbol_stats": neural_brain.symbol_stats,
        },
    }


@app.post("/api/v1/bot/toggle")
async def toggle_bot(action: str = "toggle"):
    state = await _get_bot_state()
    if action == "start":
        state["is_running"] = True
    elif action in ("stop", "kill"):
        state["is_running"] = False
    else:
        state["is_running"] = not state.get("is_running", False)
    await _save_bot_state(state)
    status_txt = "EN OPERACIÓN AUTÓNOMA" if state["is_running"] else "DETENIDO"
    await broadcast_event(f"Estado del Bot: {status_txt}", f"PnL del día: ${state['daily_pnl']:.2f}")
    return {"is_running": state["is_running"], "bot_state": state}


@app.post("/api/v1/bot/direct-execution")
async def toggle_direct_broker_execution():
    state = await _get_bot_state()
    state["direct_execution_enabled"] = not state.get("direct_execution_enabled", False)
    await _save_bot_state(state)
    mode_label = "ENVÍO DIRECTO AL BRÓKER ACTIVO" if state["direct_execution_enabled"] else "MODO SIMULACIÓN SHADOW"
    await broadcast_event("Modo de Ejecución Actualizado", mode_label)
    return {"direct_execution_enabled": state["direct_execution_enabled"]}


@app.post("/api/v1/settings/risk")
async def update_risk_settings(payload: RiskSettingsUpdate):
    state = await _get_bot_state()
    state["daily_target"] = round(payload.daily_target, 2)
    state["max_daily_loss"] = round(payload.max_daily_loss, 2)
    if state.get("peak_daily_pnl", 0.0) < 5.0:
        state["trailing_floor"] = round(payload.max_daily_loss, 2)
    state["trailing_lock_ratio"] = max(0.1, min(0.95, payload.trailing_lock_ratio))
    state["min_neural_confidence"] = max(0.45, min(0.95, payload.min_neural_confidence))
    state["max_concurrent_trades"] = max(1, min(10, payload.max_concurrent_trades))
    state["max_per_correlation_group"] = max(1, min(5, payload.max_per_correlation_group))
    state["break_even_r"] = max(0.5, min(3.0, payload.break_even_r))
    await _save_bot_state(state)
    return {"status": "updated", "bot_state": state}


@app.post("/api/v1/accounts")
async def create_account(payload: AccountCreate):
    acc_id = f"acc_{uuid.uuid4().hex[:8]}"
    live_check = await fetch_account_equity(
        payload.broker, payload.mode, payload.api_key, payload.api_secret, payload.account_id, payload.balance
    )
    account_doc = {
        "id": acc_id,
        "name": payload.name.strip(),
        "broker": payload.broker.lower().strip(),
        "mode": payload.mode.upper().strip(),
        "balance": live_check["balance"],
        "risk_pct": payload.risk_pct,
        "enabled": True,
        "account_external_id": payload.account_id.strip(),
        "encrypted_api_key": encrypt_secret(payload.api_key.strip()),
        "encrypted_api_secret": encrypt_secret(payload.api_secret.strip()),
        "created_at": datetime.now(timezone.utc).isoformat(),
    }
    await _save_item("accounts", account_doc)
    await broadcast_event(
        "Cuenta Conectada (AES-256)",
        f"{account_doc['name']} ({account_doc['broker'].upper()} - {account_doc['mode']}) | Saldo: ${account_doc['balance']:.2f}",
    )
    return {"status": "created", "account_id": acc_id, "balance": account_doc["balance"]}


@app.post("/api/v1/accounts/{account_id}/toggle")
async def toggle_account(account_id: str):
    accounts = await _load_collection("accounts")
    for acc in accounts:
        if acc["id"] == account_id:
            acc["enabled"] = not acc.get("enabled", True)
            await _save_item("accounts", acc)
            return {"id": account_id, "enabled": acc["enabled"]}
    raise HTTPException(status_code=404, detail="Cuenta no encontrada")


@app.delete("/api/v1/accounts/{account_id}")
async def delete_account(account_id: str):
    await _delete_item("accounts", account_id)
    return {"status": "deleted", "id": account_id}


@app.post("/api/v1/assets")
async def create_asset_panel(payload: AssetCreate):
    sym = payload.symbol.upper().strip()
    accounts = await _load_collection("accounts")
    creds = _find_creds_for_broker(accounts, payload.broker_hint)
    df, feed_src = await fetch_market_candles(
        sym, periods=60, timeframe=payload.timeframe, broker_hint=payload.broker_hint, creds=creds
    )
    signal = analyze_smc_and_patterns(sym, df)
    closes = df["close"].tolist()
    neural_eval = neural_brain.predict(signal, closes, is_live=False)
    seq_eval = deep_sequence_agent.evaluate(df, neural_eval["combined_probability"])
    blended_prob = round((neural_eval["combined_probability"] * 0.6) + (seq_eval["seq_probability"] * 0.4), 3)
    neural_eval["combined_probability"] = blended_prob
    neural_eval["gemini_memory_context"] += (
        f" | Feed: {feed_src} | Secuencia 50v ({seq_eval['backend']}): {seq_eval['seq_probability']*100:.1f}%, "
        f"Agotamiento={seq_eval['exhaustion_score']*100:.0f}%."
    )
    verdict = await audit_with_gemini_and_neural(signal, neural_eval)

    asset_doc = {
        "id": f"ast_{uuid.uuid4().hex[:8]}",
        "symbol": sym,
        "timeframe": payload.timeframe,
        "broker_hint": payload.broker_hint.lower(),
        "feed_source": feed_src,
        "paused": False,
        "last_price": signal["price"],
        "last_signal": signal["pattern"],
        "last_side": signal["side"],
        "stop_loss": signal["stop_loss"],
        "take_profit": signal["take_profit"],
        "ob_low": signal["ob_low"],
        "ob_high": signal["ob_high"],
        "neural_prob": round(blended_prob * 100, 1),
        "mlp_prob": round(neural_eval["mlp_probability"] * 100, 1),
        "rf_prob": round(neural_eval["rf_probability"] * 100, 1),
        "seq_prob": round(seq_eval["seq_probability"] * 100, 1),
        "exhaustion_score": round(seq_eval["exhaustion_score"] * 100, 1),
        "gemini_note": verdict["reasoning"],
        "candles": [round(c, 5) for c in closes[-28:]],
        "active_position": None,
        "updated_at": datetime.now(timezone.utc).isoformat(),
    }
    await _save_item("assets", asset_doc)
    return {"status": "created", "asset": asset_doc}


@app.post("/api/v1/assets/{asset_id}/backtest")
async def backtest_asset_panel(asset_id: str, pretrain: bool = True):
    assets = await _load_collection("assets")
    target = next((a for a in assets if a["id"] == asset_id), None)
    if not target:
        raise HTTPException(status_code=404, detail="Activo no encontrado")

    accounts = await _load_collection("accounts")
    creds = _find_creds_for_broker(accounts, target.get("broker_hint", "binance"))
    df, feed_src = await fetch_market_candles(
        target["symbol"],
        periods=300,
        timeframe=target.get("timeframe", "15m"),
        broker_hint=target.get("broker_hint", "binance"),
        creds=creds,
    )
    report = run_symbol_backtest(target["symbol"], df, risk_per_trade_usd=10.0)
    if "error" in report:
        raise HTTPException(status_code=400, detail=report["error"])

    samples = report.pop("training_samples", [])
    if pretrain and samples:
        existing_trades = await _load_collection("trades")
        combined_history = existing_trades + samples
        neural_brain.fit(combined_history)
        deep_sequence_agent.fit(combined_history)

    target["last_backtest"] = {
        "win_rate": report["win_rate"],
        "profit_factor": report["profit_factor"],
        "total_trades": report["total_trades"],
        "net_pnl_usd": report["net_pnl_usd"],
        "feed_source": feed_src,
    }
    await _save_item("assets", target)
    return {"status": "backtest_completed", "feed_source": feed_src, "report": report}


@app.post("/api/v1/assets/{asset_id}/toggle-pause")
async def toggle_asset_pause(asset_id: str):
    assets = await _load_collection("assets")
    for ast in assets:
        if ast["id"] == asset_id:
            ast["paused"] = not ast.get("paused", False)
            await _save_item("assets", ast)
            return {"id": asset_id, "paused": ast["paused"]}
    raise HTTPException(status_code=404, detail="Activo no encontrado")


@app.delete("/api/v1/assets/{asset_id}")
async def delete_asset_panel(asset_id: str):
    await _delete_item("assets", asset_id)
    return {"status": "deleted", "id": asset_id}


@app.post("/api/v1/assets/{asset_id}/replay")
async def simulate_asset_replay(asset_id: str):
    assets = await _load_collection("assets")
    target = next((a for a in assets if a["id"] == asset_id), None)
    if not target:
        raise HTTPException(status_code=404, detail="Activo no encontrado")

    accounts = await _load_collection("accounts")
    creds = _find_creds_for_broker(accounts, target.get("broker_hint", "binance"))
    df, feed_src = await fetch_market_candles(
        target["symbol"],
        periods=60,
        timeframe=target.get("timeframe", "15m"),
        broker_hint=target.get("broker_hint", "binance"),
        creds=creds,
    )
    signal = analyze_smc_and_patterns(target["symbol"], df)
    closes = df["close"].tolist()
    neural_eval = neural_brain.predict(signal, closes, is_live=False)
    seq_eval = deep_sequence_agent.evaluate(df, neural_eval["combined_probability"])
    blended_prob = round((neural_eval["combined_probability"] * 0.6) + (seq_eval["seq_probability"] * 0.4), 3)
    neural_eval["combined_probability"] = blended_prob
    neural_eval["gemini_memory_context"] += (
        f" | Feed: {feed_src} | Secuencia 50v ({seq_eval['backend']}): {seq_eval['seq_probability']*100:.1f}%, "
        f"Agotamiento={seq_eval['exhaustion_score']*100:.0f}%."
    )
    verdict = await audit_with_gemini_and_neural(signal, neural_eval)

    target["last_price"] = signal["price"]
    target["last_signal"] = signal["pattern"]
    target["last_side"] = signal["side"]
    target["stop_loss"] = signal["stop_loss"]
    target["take_profit"] = signal["take_profit"]
    target["ob_low"] = signal["ob_low"]
    target["ob_high"] = signal["ob_high"]
    target["feed_source"] = feed_src
    target["neural_prob"] = round(blended_prob * 100, 1)
    target["mlp_prob"] = round(neural_eval["mlp_probability"] * 100, 1)
    target["rf_prob"] = round(neural_eval["rf_probability"] * 100, 1)
    target["seq_prob"] = round(seq_eval["seq_probability"] * 100, 1)
    target["exhaustion_score"] = round(seq_eval["exhaustion_score"] * 100, 1)
    target["gemini_note"] = verdict["reasoning"]
    target["candles"] = [round(c, 5) for c in closes[-28:]]
    await _save_item("assets", target)
    return {"status": "replayed", "asset": target, "verdict": verdict}


@app.post("/api/v1/orders/execute")
async def execute_order_on_asset(payload: ManualOrderRequest):
    assets = await _load_collection("assets")
    asset = next((a for a in assets if a["id"] == payload.asset_id), None)
    if not asset:
        raise HTTPException(status_code=404, detail="Activo no encontrado")

    accounts = await _load_collection("accounts")
    enabled_accounts = [a for a in accounts if a.get("enabled", True)]
    if payload.account_id:
        enabled_accounts = [a for a in enabled_accounts if a["id"] == payload.account_id]

    if not enabled_accounts:
        raise HTTPException(status_code=400, detail="Activa al menos una cuenta en el panel de Cuentas antes de ejecutar.")

    creds = _find_creds_for_broker(accounts, asset.get("broker_hint", "binance"))
    df, feed_src = await fetch_market_candles(
        asset["symbol"],
        periods=60,
        timeframe=asset.get("timeframe", "15m"),
        broker_hint=asset.get("broker_hint", "binance"),
        creds=creds,
    )
    signal = analyze_smc_and_patterns(asset["symbol"], df)
    signal["side"] = payload.side.upper()
    closes = df["close"].tolist()
    is_live = any(a.get("mode") == "LIVE" for a in enabled_accounts)
    neural_eval = neural_brain.predict(signal, closes, is_live=is_live)
    seq_eval = deep_sequence_agent.evaluate(df, neural_eval["combined_probability"])
    blended_prob = round((neural_eval["combined_probability"] * 0.6) + (seq_eval["seq_probability"] * 0.4), 3)
    neural_eval["combined_probability"] = blended_prob
    neural_eval["gemini_memory_context"] += (
        f" | Feed: {feed_src} | Secuencia 50v ({seq_eval['backend']}): {seq_eval['seq_probability']*100:.1f}%."
    )
    verdict = await audit_with_gemini_and_neural(signal, neural_eval)

    state = await _get_bot_state()
    direct_enabled = bool(state.get("direct_execution_enabled", False))
    allocations, created_trades = await _open_order_across_accounts(
        asset=asset,
        signal=signal,
        blended_prob=blended_prob,
        neural_eval=neural_eval,
        seq_eval=seq_eval,
        verdict=verdict,
        enabled_accounts=enabled_accounts,
        direct_enabled=direct_enabled,
        auto_triggered=False,
    )
    return {"status": "executed", "allocations": allocations, "verdict": verdict, "trades": created_trades}


@app.post("/api/v1/trades/close")
async def close_trade_and_train(payload: TradeCloseRequest):
    trades = await _load_collection("trades")
    target = next((t for t in trades if t["id"] == payload.trade_id), None)
    if not target:
        raise HTTPException(status_code=404, detail="Operación no encontrada")

    state = await _finalize_trade_closure(
        target, payload.result.upper().strip(), float(payload.pnl_usd), reason_note="Cierre manual desde PWA"
    )
    return {
        "status": "closed_and_trained",
        "trade": target,
        "bot_state": state,
        "neural_status": {
            "is_trained": neural_brain.is_trained,
            "train_count": neural_brain.train_count,
            "accuracy": neural_brain.train_accuracy,
        },
    }


@app.post("/api/v1/chat")
async def multimodal_chat_command(payload: ChatCommandRequest):
    msg = payload.message.strip()
    low = msg.lower()
    assets = await _load_collection("assets")
    accounts = await _load_collection("accounts")
    state = await _get_bot_state()

    if "operar" in low or "iniciar" in low or "arrancar" in low:
        state["is_running"] = True
        await _save_bot_state(state)
        return {"reply": "Modo 100% autónomo activado. Escaneando velas reales, filtrando por SMC + Redes Neuronales + Gemini y vigilando TP/SL cada 10s."}

    if "detener" in low or "pausar todo" in low or "kill" in low:
        state["is_running"] = False
        await _save_bot_state(state)
        return {"reply": "Kill-Switch ejecutado: apertura autónoma detenida (el vigilante de TP/SL sigue protegiendo posiciones abiertas)."}

    for ast in assets:
        if ast["symbol"].lower() in low:
            if "pausa" in low:
                ast["paused"] = True
                await _save_item("assets", ast)
                return {"reply": f"Panel de {ast['symbol']} pausado independientemente."}
            if "reanuda" in low or "activa" in low:
                ast["paused"] = False
                await _save_item("assets", ast)
                return {"reply": f"Panel de {ast['symbol']} reanudado."}
            return {
                "reply": (
                    f"{ast['symbol']} ({ast.get('feed_source', 'LIVE')}) cotiza en {ast['last_price']} | Señal: {ast['last_signal']} ({ast['last_side']}) | "
                    f"IA Combinada: {ast['neural_prob']}% (Seq 50v: {ast.get('seq_prob', ast['neural_prob'])}%). "
                    f"Auditoría Gemini: {ast['gemini_note']}"
                )
            }

    lessons = neural_brain.build_gemini_lessons("", "")
    return {
        "reply": (
            f"Estado: {'OPERANDO AUTÓNOMO' if state['is_running'] else 'EN PAUSA'} | "
            f"Ejecución: {'API DIRECTA' if state.get('direct_execution_enabled') else 'SIMULACIÓN SHADOW'} | "
            f"Umbral IA: {int(state.get('min_neural_confidence', 0.62)*100)}% | "
            f"Cuentas: {len(accounts)} | Activos: {len(assets)} | PnL hoy: ${state['daily_pnl']:.2f}. {lessons}"
        )
    }
