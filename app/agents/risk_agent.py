from datetime import datetime, timezone
from typing import Any, Dict
from app.config.database import get_db, memory_daily_peak, memory_trades
from app.config.settings import (
    DAILY_MAX_DRAWDOWN_PCT,
    DAILY_MAX_DRAWDOWN_USD,
    DAILY_PROFIT_TARGET_USD,
    DEFAULT_ACCOUNT_EQUITY_USD,
    PROFIT_LOCK_RETENTION_RATIO,
)


async def get_daily_pnl_status(account_equity_usd: float = DEFAULT_ACCOUNT_EQUITY_USD) -> Dict[str, Any]:
    """
    Gestion de Riesgo con Candado Dinamico de Ganancias (Trailing Profit Lock / Trinquete):
    - Antes de alcanzar DAILY_PROFIT_TARGET_USD ($5.00): el bot opera normalmente hacia la meta base.
    - Al superar DAILY_PROFIT_TARGET_USD: NO se apaga; activa un piso movil que asegura el
      PROFIT_LOCK_RETENTION_RATIO (80%) de la ganancia maxima del dia (peak_live_pnl).
    - Si es un dia explosivo (ej. $500 o $10,000 USD), el piso sube automaticamente a $400 o $8,000 USD.
    - Bloquea la sesion LIVE unicamente si el PnL retrocede al piso asegurado o toca el limite duro de perdida diaria.
    """
    now = datetime.now(timezone.utc)
    day_key = now.strftime("%Y-%m-%d")
    day_start = datetime(now.year, now.month, now.day, tzinfo=timezone.utc)

    live_pnl = 0.0
    live_trades = 0
    paper_pnl = 0.0
    paper_trades = 0
    running_live_pnl = 0.0
    peak_live_pnl = 0.0
    consecutive_losses = 0

    db = get_db()
    if db is not None:
        cursor = db.trades.find({"created_at": {"$gte": day_start}}).sort("created_at", 1)
        async for doc in cursor:
            env = (doc.get("environment") or "PAPER").upper()
            val = float(doc.get("pnl_usd", 0.0) or 0.0)
            if env == "LIVE":
                live_pnl += val
                live_trades += 1
                running_live_pnl += val
                if running_live_pnl > peak_live_pnl:
                    peak_live_pnl = running_live_pnl
                if val < 0:
                    consecutive_losses += 1
                elif val > 0:
                    consecutive_losses = 0
            else:
                paper_pnl += val
                paper_trades += 1
    else:
        day_items = []
        for item in memory_trades:
            dt = item.get("created_at")
            if isinstance(dt, datetime):
                dt_aware = dt if dt.tzinfo else dt.replace(tzinfo=timezone.utc)
                if dt_aware >= day_start:
                    day_items.append(item)
        for item in reversed(day_items):
            env = (item.get("environment") or "PAPER").upper()
            val = float(item.get("pnl_usd", 0.0) or 0.0)
            if env == "LIVE":
                live_pnl += val
                live_trades += 1
                running_live_pnl += val
                if running_live_pnl > peak_live_pnl:
                    peak_live_pnl = running_live_pnl
                if val < 0:
                    consecutive_losses += 1
                elif val > 0:
                    consecutive_losses = 0
            else:
                paper_pnl += val
                paper_trades += 1

    prev_peak = float(memory_daily_peak.get(day_key, 0.0))
    peak_live_pnl = max(peak_live_pnl, live_pnl, prev_peak)
    memory_daily_peak[day_key] = peak_live_pnl

    equity = max(float(account_equity_usd), 50.0)
    dynamic_max_dd = max(abs(DAILY_MAX_DRAWDOWN_USD), round(equity * (DAILY_MAX_DRAWDOWN_PCT / 100.0), 2))

    trailing_lock_active = peak_live_pnl >= DAILY_PROFIT_TARGET_USD
    locked_profit_floor = round(peak_live_pnl * PROFIT_LOCK_RETENTION_RATIO, 2) if trailing_lock_active else 0.0

    trailing_floor_hit = trailing_lock_active and (live_pnl <= locked_profit_floor)
    drawdown_hit = live_pnl <= -dynamic_max_dd
    live_locked = trailing_floor_hit or drawdown_hit

    lock_reason = None
    if trailing_floor_hit:
        lock_reason = (
            f"Trailing Profit Lock activado: pico del día ${peak_live_pnl:.2f} USD; "
            f"ganancia protegida en piso de ${locked_profit_floor:.2f} USD ({int(PROFIT_LOCK_RETENTION_RATIO * 100)}%)."
        )
    elif drawdown_hit:
        lock_reason = f"Límite duro de pérdida diaria LIVE (-${dynamic_max_dd:.2f} USD / {DAILY_MAX_DRAWDOWN_PCT}%) alcanzado."

    return {
        "live_daily_pnl_usd": round(live_pnl, 2),
        "live_peak_pnl_usd": round(peak_live_pnl, 2),
        "trailing_lock_active": trailing_lock_active,
        "locked_profit_floor_usd": locked_profit_floor,
        "live_trades_today": live_trades,
        "paper_daily_pnl_usd": round(paper_pnl, 2),
        "paper_trades_today": paper_trades,
        "consecutive_losses": consecutive_losses,
        "daily_target_usd": DAILY_PROFIT_TARGET_USD,
        "daily_max_drawdown_usd": dynamic_max_dd,
        "target_reached": trailing_lock_active,
        "drawdown_hit": drawdown_hit,
        "locked": live_locked,
        "lock_reason": lock_reason,
    }
