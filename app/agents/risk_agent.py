from datetime import datetime, time, timezone
from typing import Any, Dict, Tuple
from zoneinfo import ZoneInfo

from app.config.database import get_db, memory_system_state, memory_trades
from app.config.settings import (
    DAILY_MAX_LOSS_USD,
    DAILY_PROFIT_TARGET_USD,
    GOOD_DAY_TARGET_USD,
    SAVING_GOAL_NAME,
    SAVING_GOAL_USD,
)
from app.services.macro_calendar import get_macro_shield_status

BOGOTA_TZ = ZoneInfo("America/Bogota")

TRADING_WINDOWS_BOGOTA: Tuple[Tuple[time, time], ...] = (
    (time(8, 35), time(11, 30)),
    (time(14, 0), time(15, 50)),
    (time(19, 0), time(23, 0)),
)


def is_within_bogota_window(now_bogota: datetime | None = None) -> Dict[str, Any]:
    current = now_bogota or datetime.now(BOGOTA_TZ)
    t = current.time()
    for start_t, end_t in TRADING_WINDOWS_BOGOTA:
        if start_t <= t <= end_t:
            return {
                "active": True,
                "window": f"{start_t.strftime('%H:%M')} - {end_t.strftime('%H:%M')} COT",
                "bogota_time": current.strftime("%Y-%m-%d %H:%M:%S"),
            }
    return {
        "active": False,
        "window": "Fuera de ventana operativa",
        "bogota_time": current.strftime("%Y-%m-%d %H:%M:%S"),
    }


async def get_daily_pnl_status() -> Dict[str, Any]:
    now_bogota = datetime.now(BOGOTA_TZ)
    start_of_day_bogota = now_bogota.replace(hour=0, minute=0, second=0, microsecond=0)
    start_utc = start_of_day_bogota.astimezone(timezone.utc)

    database = get_db()
    today_trades = []
    all_real_trades = []

    if database is not None:
        cursor = database.trades.find(
            {
                "created_at": {"$gte": start_utc},
                "environment": {"$ne": "BACKTEST"},
            }
        )
        async for doc in cursor:
            today_trades.append(doc)

        all_cursor = database.trades.find({"environment": {"$ne": "BACKTEST"}}).limit(2000)
        async for doc in all_cursor:
            all_real_trades.append(doc)
    else:
        for t in memory_trades:
            if str(t.get("environment", "")).upper() == "BACKTEST":
                continue
            all_real_trades.append(t)
            created = t.get("created_at")
            if isinstance(created, datetime) and created >= start_utc:
                today_trades.append(t)

    net_pnl = round(sum(float(t.get("pnl_usd", 0.0) or 0.0) for t in today_trades), 2)
    cumulative_pnl = round(sum(float(t.get("pnl_usd", 0.0) or 0.0) for t in all_real_trades), 2)
    goal_progress_pct = round(max(0.0, min(100.0, (cumulative_pnl / SAVING_GOAL_USD) * 100.0)), 1) if SAVING_GOAL_USD > 0 else 0.0

    wins = sum(1 for t in today_trades if str(t.get("result", "")).upper() == "WIN")
    losses = sum(1 for t in today_trades if str(t.get("result", "")).upper() == "LOSS")

    good_day_mode = net_pnl >= DAILY_PROFIT_TARGET_USD and losses == 0
    active_target = GOOD_DAY_TARGET_USD if good_day_mode else DAILY_PROFIT_TARGET_USD
    shield_floor = round(DAILY_PROFIT_TARGET_USD * 0.90, 2) if net_pnl >= DAILY_PROFIT_TARGET_USD else None

    macro_shield = await get_macro_shield_status(window_minutes=15)

    kill_switch = bool(memory_system_state.get("kill_switch", False))
    locked = False
    lock_reason = ""

    if kill_switch:
        locked = True
        lock_reason = "Kill Switch manual activo (CLOSE_ALL_AND_LOCK)."
    elif macro_shield.get("blocked"):
        locked = True
        lock_reason = f"Escudo Noticias Macro: {macro_shield.get('active_event')} ({macro_shield.get('minutes_to_event')} min)."
    elif net_pnl <= DAILY_MAX_LOSS_USD:
        locked = True
        lock_reason = f"Freno diario alcanzado ({net_pnl:.2f} USD <= {DAILY_MAX_LOSS_USD:.2f} USD)."
    elif net_pnl >= active_target:
        locked = True
        lock_reason = f"Meta diaria alcanzada ({net_pnl:.2f} USD >= {active_target:.2f} USD)."
    elif shield_floor is not None and net_pnl <= shield_floor:
        locked = True
        lock_reason = f"Piso blindado del 90% activado (${shield_floor:.2f} USD protegidos)."

    return {
        "net_pnl_usd": net_pnl,
        "cumulative_pnl_usd": cumulative_pnl,
        "saving_goal_name": SAVING_GOAL_NAME,
        "saving_goal_usd": SAVING_GOAL_USD,
        "goal_progress_pct": goal_progress_pct,
        "daily_target_usd": DAILY_PROFIT_TARGET_USD,
        "active_target_usd": active_target,
        "daily_max_loss_usd": DAILY_MAX_LOSS_USD,
        "good_day_mode": good_day_mode,
        "shield_floor_usd": shield_floor,
        "wins_today": wins,
        "losses_today": losses,
        "trades_count_today": len(today_trades),
        "locked": locked,
        "lock_reason": lock_reason,
        "kill_switch": kill_switch,
        "macro_shield": macro_shield,
        "window_status": is_within_bogota_window(now_bogota),
    }


def calculate_position_amount_usd(account: Dict[str, Any], size_multiplier: float = 1.0) -> float:
    base_bullet = float(account.get("bullet_usd", 5.0) or 5.0)
    scaled = base_bullet * max(0.5, min(1.5, float(size_multiplier)))
    return round(max(1.0, scaled), 2)
