from datetime import datetime, timezone
from typing import Any, Dict, List
from zoneinfo import ZoneInfo

from app.agents.gemini_agent import audit_signal_with_gemini
from app.agents.ml_agent import get_symbol_history, ml_neural_agent, retrain_ml_from_db
from app.agents.risk_agent import calculate_position_amount_usd, get_daily_pnl_status
from app.agents.smc_agent import analyze_smc_structure
from app.brokers.executor import (
    close_broker_position,
    execute_broker_order,
    fetch_market_candles,
    get_account_symbols,
)
from app.config.database import get_db, memory_accounts, memory_trades
from app.services.notifier import broadcast_alert, log_trade_to_notion

BOGOTA_TZ = ZoneInfo("America/Bogota")


async def monitor_and_close_open_trades(accounts_map: Dict[str, Dict[str, Any]]) -> int:
    """
    Gestor Autonomo de Proteccion y Cierre:
    1) Break-Even automatico cuando la operacion avanza +0.9x ATR a favor.
    2) Trailing Stop dinamico a 0.7x ATR cuando avanza +1.2x ATR a favor.
    3) Cierre automatico en Take Profit (1.8x ATR), Stop Loss/Trailing o timeout (45m).
    """
    database = get_db()
    open_trades: List[Dict[str, Any]] = []
    if database is not None:
        async for doc in database.trades.find({"status": "OPEN"}):
            doc["_id"] = str(doc["_id"])
            open_trades.append(doc)
    else:
        open_trades = [t for t in memory_trades if str(t.get("status", "")).upper() == "OPEN"]

    if not open_trades:
        return 0

    closed_count = 0
    now_utc = datetime.now(timezone.utc)

    for trade in open_trades:
        acc = accounts_map.get(str(trade.get("account_id_ref", "")), {"broker_id": trade.get("broker_id", "coinbase")})
        symbol = str(trade.get("symbol", "")).upper()
        side = str(trade.get("side", "BUY")).upper()
        entry_price = float(trade.get("entry_price", 0.0) or 0.0)
        tp_price = float(trade.get("tp_price", 0.0) or 0.0)
        sl_price = float(trade.get("sl_price", 0.0) or 0.0)
        atr = float(trade.get("atr", 0.0) or 0.0)
        amount_usd = float(trade.get("amount_usd", 5.0) or 5.0)
        be_active = bool(trade.get("be_active", False))

        candles = await fetch_market_candles(acc, symbol, limit=30, timeframe="5Min")
        if not candles:
            continue
        current_price = float(candles[-1]["close"])
        if entry_price <= 0:
            entry_price = current_price
        if atr <= 0:
            atr = max(entry_price * 0.002, 0.0001)

        created_at = trade.get("created_at")
        age_minutes = 0.0
        if isinstance(created_at, datetime):
            if created_at.tzinfo is None:
                created_at = created_at.replace(tzinfo=timezone.utc)
            age_minutes = (now_utc - created_at).total_seconds() / 60.0

        # Actualizacion de Break-Even y Trailing Stop
        sl_updated = False
        if side == "BUY":
            profit_dist = current_price - entry_price
            if profit_dist >= 0.9 * atr and not be_active:
                sl_price = round(max(sl_price, entry_price + (0.10 * atr)), 6)
                be_active = True
                sl_updated = True
            if profit_dist >= 1.2 * atr:
                new_trail = round(current_price - (0.70 * atr), 6)
                if new_trail > sl_price:
                    sl_price = new_trail
                    be_active = True
                    sl_updated = True
        else:
            profit_dist = entry_price - current_price
            if profit_dist >= 0.9 * atr and not be_active:
                sl_price = round(min(sl_price, entry_price - (0.10 * atr)), 6)
                be_active = True
                sl_updated = True
            if profit_dist >= 1.2 * atr:
                new_trail = round(current_price + (0.70 * atr), 6)
                if new_trail < sl_price:
                    sl_price = new_trail
                    be_active = True
                    sl_updated = True

        trade_id = str(trade.get("_id", ""))
        if sl_updated:
            if database is not None:
                from bson import ObjectId
                query = {"_id": ObjectId(trade_id)} if ObjectId.is_valid(trade_id) else {"_id": trade_id}
                await database.trades.update_one(
                    query,
                    {"$set": {"sl_price": sl_price, "be_active": be_active, "last_price": current_price}},
                )
            else:
                for item in memory_trades:
                    if str(item.get("_id")) == trade_id:
                        item["sl_price"] = sl_price
                        item["be_active"] = be_active
                        item["last_price"] = current_price
                        break

        decision = None
        pnl_usd = 0.0
        close_reason = ""

        if side == "BUY":
            if tp_price > 0 and current_price >= tp_price:
                decision = "WIN"
                pnl_usd = round(amount_usd * 0.45, 2)
                close_reason = f"Take Profit alcanzado ({current_price:.4f} >= {tp_price:.4f})"
            elif sl_price > 0 and current_price <= sl_price:
                if be_active and sl_price >= entry_price:
                    decision = "WIN"
                    pnl_usd = round(amount_usd * 0.18, 2)
                    close_reason = f"Trailing / Break-Even asegurado ({current_price:.4f} >= entrada {entry_price:.4f})"
                else:
                    decision = "LOSS"
                    pnl_usd = round(-amount_usd * 0.25, 2)
                    close_reason = f"Stop Loss alcanzado ({current_price:.4f} <= {sl_price:.4f})"
            elif age_minutes >= 45.0:
                decision = "WIN" if current_price > entry_price else "LOSS"
                pnl_usd = round(amount_usd * (0.20 if decision == "WIN" else -0.20), 2)
                close_reason = f"Cierre autonomo por tiempo (45m) a {current_price:.4f}"
        else:
            if tp_price > 0 and current_price <= tp_price:
                decision = "WIN"
                pnl_usd = round(amount_usd * 0.45, 2)
                close_reason = f"Take Profit alcanzado ({current_price:.4f} <= {tp_price:.4f})"
            elif sl_price > 0 and current_price >= sl_price:
                if be_active and sl_price <= entry_price:
                    decision = "WIN"
                    pnl_usd = round(amount_usd * 0.18, 2)
                    close_reason = f"Trailing / Break-Even asegurado ({current_price:.4f} <= entrada {entry_price:.4f})"
                else:
                    decision = "LOSS"
                    pnl_usd = round(-amount_usd * 0.25, 2)
                    close_reason = f"Stop Loss alcanzado ({current_price:.4f} >= {sl_price:.4f})"
            elif age_minutes >= 45.0:
                decision = "WIN" if current_price < entry_price else "LOSS"
                pnl_usd = round(amount_usd * (0.20 if decision == "WIN" else -0.20), 2)
                close_reason = f"Cierre autonomo por tiempo (45m) a {current_price:.4f}"

        if not decision:
            continue

        await close_broker_position(acc, symbol)

        if database is not None:
            from bson import ObjectId
            query = {"_id": ObjectId(trade_id)} if ObjectId.is_valid(trade_id) else {"_id": trade_id}
            await database.trades.update_one(
                query,
                {
                    "$set": {
                        "result": decision,
                        "status": "CLOSED",
                        "pnl_usd": pnl_usd,
                        "exit_price": current_price,
                        "close_reason": close_reason,
                        "closed_at": now_utc,
                    }
                },
            )
        else:
            for item in memory_trades:
                if str(item.get("_id")) == trade_id:
                    item["result"] = decision
                    item["status"] = "CLOSED"
                    item["pnl_usd"] = pnl_usd
                    item["exit_price"] = current_price
                    item["close_reason"] = close_reason
                    break

        trade["result"] = decision
        trade["pnl_usd"] = pnl_usd
        closed_count += 1
        ml_status = await retrain_ml_from_db()
        await log_trade_to_notion(trade)
        await broadcast_alert(
            f"🤖 <b>Cierre Automático {decision}</b> · {symbol} ({pnl_usd:+.2f} USD)\n"
            f"Motivo: {close_reason}\n"
            f"Cerebro IA: {ml_status['mode']} ({ml_status['samples']} muestras)"
        )

    return closed_count


async def run_autonomous_cycle(force_ignore_window: bool = False) -> Dict[str, Any]:
    database = get_db()
    accounts: List[Dict[str, Any]] = []
    if database is not None:
        async for doc in database.accounts.find({"enabled": {"$ne": False}}).sort("created_at", -1):
            doc["_id"] = str(doc["_id"])
            accounts.append(doc)
    else:
        accounts = [a for a in memory_accounts if a.get("enabled", True)]

    accounts_map = {str(a.get("_id", "")): a for a in accounts}
    auto_closed = await monitor_and_close_open_trades(accounts_map)

    risk_status = await get_daily_pnl_status()
    if risk_status["locked"]:
        return {
            "executed": 0,
            "auto_closed": auto_closed,
            "skipped_reason": risk_status["lock_reason"],
            "risk": risk_status,
        }

    if not force_ignore_window and not risk_status["window_status"]["active"]:
        return {
            "executed": 0,
            "auto_closed": auto_closed,
            "skipped_reason": risk_status["window_status"]["window"],
            "risk": risk_status,
        }

    if not accounts:
        return {
            "executed": 0,
            "auto_closed": auto_closed,
            "skipped_reason": "No hay cuentas activas registradas.",
            "risk": risk_status,
        }

    now_bogota = datetime.now(BOGOTA_TZ)
    executed_orders = []

    for acc in accounts:
        symbols = get_account_symbols(acc)
        for symbol in symbols:
            has_open = False
            if database is not None:
                existing = await database.trades.find_one(
                    {"account_id_ref": str(acc.get("_id", "")), "symbol": symbol, "status": "OPEN"}
                )
                has_open = existing is not None
            else:
                has_open = any(
                    str(t.get("account_id_ref", "")) == str(acc.get("_id", ""))
                    and str(t.get("symbol", "")).upper() == symbol
                    and str(t.get("status", "")).upper() == "OPEN"
                    for t in memory_trades
                )
            if has_open:
                continue

            candles_5m = await fetch_market_candles(acc, symbol, limit=80, timeframe="5Min")
            candles_1h = await fetch_market_candles(acc, symbol, limit=60, timeframe="1Hour")
            smc_res = analyze_smc_structure(symbol, candles_5m, candles_1h=candles_1h)
            if not smc_res["has_signal"]:
                continue

            history = await get_symbol_history(symbol)
            ml_context = {
                "symbol": symbol,
                "pattern": smc_res["pattern"],
                "side": smc_res["side"],
                "atr": smc_res["atr"],
                "atr_pct": smc_res["atr_pct"],
                "rsi": smc_res["rsi"],
                "ema_slope_pct": smc_res["ema_slope_pct"],
                "base_confidence": smc_res["base_confidence"],
                "environment": acc.get("environment", "PAPER"),
                "hour_bogota": now_bogota.hour,
                "day_of_week": now_bogota.weekday(),
            }
            ml_res = ml_neural_agent.evaluate(ml_context, symbol_history=history)
            if not ml_res["recommend_trade"]:
                continue

            gemini_res = await audit_signal_with_gemini(acc.get("broker_name", "Broker"), smc_res, ml_res)
            if not gemini_res["approved"]:
                continue

            amount_usd = calculate_position_amount_usd(acc, ml_res.get("size_multiplier", 1.0))
            exec_res = await execute_broker_order(acc, symbol, smc_res["side"], amount_usd)
            if not exec_res.get("ok"):
                continue

            trade_doc = {
                "account_id_ref": str(acc.get("_id", "")),
                "broker_id": acc.get("broker_id", ""),
                "broker_name": acc.get("broker_name", ""),
                "environment": acc.get("environment", "PAPER"),
                "symbol": symbol,
                "side": smc_res["side"],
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
                "amount_usd": amount_usd,
                "pnl_usd": 0.0,
                "status": "OPEN",
                "result": "OPEN",
                "order_id": exec_res.get("order_id", ""),
                "reason": gemini_res["summary"],
                "created_at": datetime.now(timezone.utc),
            }

            if database is not None:
                ins = await database.trades.insert_one({**trade_doc})
                trade_doc["_id"] = str(ins.inserted_id)
            else:
                trade_doc["_id"] = str(int(datetime.now(timezone.utc).timestamp() * 1000))
                memory_trades.insert(0, trade_doc)

            executed_orders.append(
                {
                    "id": trade_doc["_id"],
                    "broker": acc.get("broker_name"),
                    "environment": acc.get("environment"),
                    "symbol": symbol,
                    "side": smc_res["side"],
                    "pattern": smc_res["pattern"],
                    "amount_usd": amount_usd,
                    "ml_probability": ml_res["ml_probability"],
                    "ml_mode": ml_res["mode"],
                }
            )

            await broadcast_alert(
                f"🍏 <b>Apple Trader AI</b> · {smc_res['side']} <b>{symbol}</b>\n"
                f"Cuenta: {acc.get('broker_name')} ({acc.get('environment')}) | Monto: ${amount_usd:.2f}\n"
                f"1H Bias: {smc_res.get('macro_bias')} | Patrón: {smc_res['pattern']}\n"
                f"TP: {smc_res['tp_price']} | SL: {smc_res['sl_price']} (BE/Trailing ON)\n"
                f"Consenso IA: {ml_res['ml_probability']}% ({ml_res['mode']})"
            )

    return {
        "executed": len(executed_orders),
        "auto_closed": auto_closed,
        "orders": executed_orders,
        "risk": risk_status,
    }
