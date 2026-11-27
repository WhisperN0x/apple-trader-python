from datetime import datetime, timezone
from app.config.database import get_db, memory_trades
from app.config.settings import DAILY_PROFIT_TARGET_USD


async def get_daily_pnl_status() -> dict:
    now = datetime.now(timezone.utc)
    start_of_day = datetime(now.year, now.month, now.day, tzinfo=timezone.utc)
    database = get_db()
    today_pnl = 0.0

    if database is not None:
        cursor = database.trades.find({"created_at": {"$gte": start_of_day}})
        async for doc in cursor:
            today_pnl += float(doc.get("pnl_usd", 0.0) or 0.0)
    else:
        for t in memory_trades:
            created = t.get("created_at")
            if isinstance(created, datetime) and created >= start_of_day:
                today_pnl += float(t.get("pnl_usd", 0.0) or 0.0)

    return {
        "daily_target_usd": round(DAILY_PROFIT_TARGET_USD, 2),
        "today_pnl_usd": round(today_pnl, 2),
        "locked": today_pnl >= DAILY_PROFIT_TARGET_USD,
    }
