from datetime import datetime, timezone
from typing import Any, Dict, List, Optional
from zoneinfo import ZoneInfo

from app.agents.ml_agent import retrain_ml_from_db
from app.agents.smc_agent import analyze_smc_structure
from app.brokers.executor import fetch_market_candles, get_account_symbols
from app.config.database import get_db, memory_accounts, memory_system_state, memory_trades

BOGOTA_TZ = ZoneInfo("America/Bogota")


def _simulate_outcome(
    future_candles: List[Dict[str, Any]],
    side: str,
    tp_price: float,
    sl_price: float,
    entry_price: float,
    atr: float,
    amount_usd: float,
) -> Dict[str, Any]:
    """
    Simula exactamente la misma logica de ejecucion en vivo (incluyendo Break-Even
    a +0.9x ATR y Trailing Stop a +1.2x ATR) sobre las siguientes 12 velas historicas.
    """
    active_sl = sl_price
    be_triggered = False

    for idx, c in enumerate(future_candles[:12]):
        high = float(c["high"])
        low = float(c["low"])
        if side == "BUY":
            if low <= active_sl:
                if be_triggered:
                    return {"result": "WIN", "pnl_usd": round(amount_usd * 0.15, 2), "bars_held": idx + 1}
                return {"result": "LOSS", "pnl_usd": round(-amount_usd * 0.25, 2), "bars_held": idx + 1}
            if high >= tp_price:
                return {"result": "WIN", "pnl_usd": round(amount_usd * 0.45, 2), "bars_held": idx + 1}
            if high >= entry_price + (0.9 * atr):
                be_triggered = True
                active_sl = max(active_sl, entry_price + (0.1 * atr))
            if high >= entry_price + (1.2 * atr):
                active_sl = max(active_sl, high - (0.7 * atr))
        else:
            if high >= active_sl:
                if be_triggered:
                    return {"result": "WIN", "pnl_usd": round(amount_usd * 0.15, 2), "bars_held": idx + 1}
                return {"result": "LOSS", "pnl_usd": round(-amount_usd * 0.25, 2), "bars_held": idx + 1}
            if low <= tp_price:
                return {"result": "WIN", "pnl_usd": round(amount_usd * 0.45, 2), "bars_held": idx + 1}
            if low <= entry_price - (0.9 * atr):
                be_triggered = True
                active_sl = min(active_sl, entry_price - (0.1 * atr))
            if low <= entry_price - (1.2 * atr):
                active_sl = min(active_sl, low + (0.7 * atr))

    last_close = float(future_candles[min(11, len(future_candles) - 1)]["close"])
    diff = (last_close - entry_price) if side == "BUY" else (entry_price - last_close)
    if diff > 0:
        return {"result": "WIN", "pnl_usd": round(amount_usd * 0.20, 2), "bars_held": 12}
    return {"result": "LOSS", "pnl_usd": round(-amount_usd * 0.20, 2), "bars_held": 12}


async def run_historical_backtest_training(
    symbols_override: Optional[List[str]] = None,
    candles_limit: int = 240,
    clear_previous_backtest: bool = True,
) -> Dict[str, Any]:
    database = get_db()
    accounts: List[Dict[str, Any]] = []
    if database is not None:
        async for doc in database.accounts.find().sort("created_at", -1):
            doc["_id"] = str(doc["_id"])
            accounts.append(doc)
    else:
        accounts = list(memory_accounts)

    primary_account = accounts[0] if accounts else {"broker_id": "coinbase", "environment": "PAPER", "bullet_usd": 5.0}

    if symbols_override:
        target_symbols = [s.strip().upper() for s in symbols_override if s.strip()]
    elif accounts:
        collected = []
        for acc in accounts:
            for sym in get_account_symbols(acc):
                if sym not in collected:
                    collected.append(sym)
        target_symbols = collected[:6]
    else:
        target_symbols = ["BTC/USD", "ETH/USD", "SOL/USD"]

    if clear_previous_backtest:
        if database is not None:
            await database.trades.delete_many({"environment": "BACKTEST"})
        else:
            memory_trades[:] = [t for t in memory_trades if str(t.get("environment", "")).upper() != "BACKTEST"]

    generated_samples: List[Dict[str, Any]] = []
    per_symbol_report: Dict[str, Dict[str, Any]] = {}
    amount_usd = float(primary_account.get("bullet_usd", 5.0) or 5.0)

    for symbol in target_symbols:
        candles_5m = await fetch_market_candles(primary_account, symbol, limit=max(120, min(400, candles_limit)), timeframe="5Min")
        candles_1h = await fetch_market_candles(primary_account, symbol, limit=60, timeframe="1Hour")
        if len(candles_5m) < 45:
            continue

        sym_wins = 0
        sym_losses = 0
        step = 3
        i = 28
        while i < len(candles_5m) - 13:
            window = candles_5m[i - 28 : i + 1]
            future = candles_5m[i + 1 : i + 13]
            smc = analyze_smc_structure(symbol, window, candles_1h=candles_1h)
            if smc["has_signal"]:
                outcome = _simulate_outcome(
                    future,
                    smc["side"],
                    smc["tp_price"],
                    smc["sl_price"],
                    smc["price"],
                    smc["atr"],
                    amount_usd,
                )
                ts_raw = window[-1].get("timestamp", "")
                dt_bogota = datetime.now(BOGOTA_TZ)
                if isinstance(ts_raw, str) and ts_raw:
                    try:
                        dt_parsed = datetime.fromisoformat(ts_raw.replace("Z", "+00:00"))
                        dt_bogota = dt_parsed.astimezone(BOGOTA_TZ)
                    except Exception:
                        pass

                if outcome["result"] == "WIN":
                    sym_wins += 1
                else:
                    sym_losses += 1

                sample_doc = {
                    "account_id_ref": str(primary_account.get("_id", "backtest")),
                    "broker_id": primary_account.get("broker_id", "backtest"),
                    "broker_name": "Historical Backtest",
                    "environment": "BACKTEST",
                    "symbol": symbol,
                    "side": smc["side"],
                    "pattern": smc["pattern"],
                    "macro_bias": smc.get("macro_bias", "NEUTRAL"),
                    "entry_price": smc["price"],
                    "tp_price": smc["tp_price"],
                    "sl_price": smc["sl_price"],
                    "atr": smc["atr"],
                    "atr_pct": smc["atr_pct"],
                    "rsi": smc["rsi"],
                    "ema_slope_pct": smc["ema_slope_pct"],
                    "base_confidence": smc["base_confidence"],
                    "gemini_confidence": smc["base_confidence"],
                    "ml_probability": round(smc["base_confidence"] * 100.0, 2),
                    "ml_mode": "backtest_seed",
                    "hour_bogota": dt_bogota.hour,
                    "day_of_week": dt_bogota.weekday(),
                    "amount_usd": amount_usd,
                    "pnl_usd": outcome["pnl_usd"],
                    "status": "CLOSED",
                    "result": outcome["result"],
                    "reason": f"[Backtest {outcome['bars_held']}v] {smc['reason']}",
                    "created_at": datetime.now(timezone.utc),
                }
                generated_samples.append(sample_doc)
                i += 6
            else:
                i += step

        total_sym = sym_wins + sym_losses
        per_symbol_report[symbol] = {
            "samples": total_sym,
            "wins": sym_wins,
            "losses": sym_losses,
            "win_rate": round((sym_wins / total_sym) * 100.0, 1) if total_sym else 0.0,
        }

    if generated_samples:
        if database is not None:
            await database.trades.insert_many([{**doc} for doc in generated_samples])
        else:
            for idx, doc in enumerate(generated_samples):
                doc["_id"] = f"bt-{int(datetime.now(timezone.utc).timestamp() * 1000)}-{idx}"
                memory_trades.insert(0, doc)

    ml_status = await retrain_ml_from_db()
    memory_system_state["last_nightly_backtest"] = datetime.now(timezone.utc).isoformat()

    return {
        "symbols_analyzed": target_symbols,
        "generated_samples": len(generated_samples),
        "per_symbol_report": per_symbol_report,
        "ml_status": ml_status,
    }
