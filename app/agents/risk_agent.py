from datetime import datetime, timezone
from typing import Any, Dict
from app.config.database import get_db, memory_trades
from app.config.settings import (
    DAILY_MAX_DRAWDOWN_PCT,
    DAILY_MAX_DRAWDOWN_USD,
    DAILY_PROFIT_TARGET_USD,
    DEFAULT_ACCOUNT_EQUITY_USD,
    PROFIT_LOCK_RETENTION_RATIO,
)


async def get_daily_pnl_status() -> Dict[str, Any]:
    today_str = datetime.now(timezone.utc).strftime("%Y-%m-%d")
    db = get_db()
    trades = []
    if db is not None:
        async for doc in db.trades.find().sort("created_at", -1).limit(200):
            trades.append(doc)
    else:
        trades = memory_trades

    peak_pnl = 0.0
    running = 0.0
    today_trades = []
    for t in reversed(trades):
        created = t.get("created_at")
        if isinstance(created, str):
            date_part = created[:10]
        elif isinstance(created, datetime):
            date_part = created.strftime("%Y-%m-%d")
        else:
            date_part = today_str
        if date_part == today_str:
            pnl = float(t.get("pnl_usd", 0.0))
            running += pnl
            if running > peak_pnl:
                peak_pnl = running
            today_trades.append(t)
    daily_pnl = running

    max_dd_usd = max(DAILY_MAX_DRAWDOWN_USD, DEFAULT_ACCOUNT_EQUITY_USD * (DAILY_MAX_DRAWDOWN_PCT / 100.0))
    trailing_floor = peak_pnl * PROFIT_LOCK_RETENTION_RATIO if peak_pnl >= DAILY_PROFIT_TARGET_USD else None

    locked = False
    lock_reason = ""
    if daily_pnl <= -max_dd_usd:
        locked = True
        lock_reason = f"Escudo Drawdown Diario activado (${daily_pnl:.2f} <= -${max_dd_usd:.2f} USD)."
    elif trailing_floor is not None and daily_pnl <= trailing_floor:
        locked = True
        lock_reason = f"Trailing Profit Lock activado (Pico ${peak_pnl:.2f} -> Piso protegido ${trailing_floor:.2f} USD)."

    return {
        "date_utc": today_str,
        "daily_pnl_usd": round(daily_pnl, 2),
        "peak_pnl_usd": round(peak_pnl, 2),
        "trailing_floor_usd": round(trailing_floor, 2) if trailing_floor is not None else None,
        "daily_target_usd": DAILY_PROFIT_TARGET_USD,
        "max_drawdown_usd": round(max_dd_usd, 2),
        "trades_today": len(today_trades),
        "locked": locked,
        "lock_reason": lock_reason,
    }
