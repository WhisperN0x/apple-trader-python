from datetime import datetime, timezone
from typing import Any, Dict
from app.config.database import get_db, memory_trades
from app.config.settings import DAILY_MAX_DRAWDOWN_USD, DAILY_PROFIT_TARGET_USD


async def get_daily_pnl_status() -> Dict[str, Any]:
    now = datetime.now(timezone.utc)
    day_start = datetime(now.year, now.month, now.day, tzinfo=timezone.utc)

    live_pnl = 0.0
    live_trades = 0
    paper_pnl = 0.0
    paper_trades = 0

    db = get_db()
    if db is not None:
        async for doc in db.trades.find({"created_at": {"$gte": day_start}}):
            env = (doc.get("environment") or "PAPER").upper()
            val = float(doc.get("pnl_usd", 0.0) or 0.0)
            if env == "LIVE":
                live_pnl += val
                live_trades += 1
            else:
                paper_pnl += val
                paper_trades += 1
    else:
        for item in memory_trades:
            dt = item.get("created_at")
            if isinstance(dt, datetime):
                dt_aware = dt if dt.tzinfo else dt.replace(tzinfo=timezone.utc)
                if dt_aware >= day_start:
                    env = (item.get("environment") or "PAPER").upper()
                    val = float(item.get("pnl_usd", 0.0) or 0.0)
                    if env == "LIVE":
                        live_pnl += val
                        live_trades += 1
                    else:
                        paper_pnl += val
                        paper_trades += 1

    target_reached = live_pnl >= DAILY_PROFIT_TARGET_USD
    drawdown_hit = live_pnl <= -abs(DAILY_MAX_DRAWDOWN_USD)
    live_locked = target_reached or drawdown_hit

    lock_reason = None
    if target_reached:
        lock_reason = f"Meta diaria LIVE de ${DAILY_PROFIT_TARGET_USD:.2f} USD alcanzada."
    elif drawdown_hit:
        lock_reason = f"Limite de perdida diaria LIVE de -${abs(DAILY_MAX_DRAWDOWN_USD):.2f} USD alcanzado."

    return {
        "live_daily_pnl_usd": round(live_pnl, 2),
        "live_trades_today": live_trades,
        "paper_daily_pnl_usd": round(paper_pnl, 2),
        "paper_trades_today": paper_trades,
        "daily_target_usd": DAILY_PROFIT_TARGET_USD,
        "daily_max_drawdown_usd": DAILY_MAX_DRAWDOWN_USD,
        "target_reached": target_reached,
        "drawdown_hit": drawdown_hit,
        "locked": live_locked,
        "lock_reason": lock_reason,
    }
