from datetime import datetime
from zoneinfo import ZoneInfo
from app.config.database import get_db, memory_trades
from app.config.settings import DAILY_PROFIT_TARGET_USD, GOOD_DAY_TARGET_USD, MAX_DAILY_LOSS_USD

BOGOTA_TZ = ZoneInfo("America/Bogota")


class RiskShieldAgent:
    """Agente 4: Meta $7.00 USD, piso blindado 90% ($6.30), Modo Día Bueno ($14.00), Stop -$3.50 USD y Kill Switch."""

    name = "Agente Riesgo & Blindaje"

    def __init__(self):
        self.manual_kill_switch = False
        self.kill_reason = ""

    def trigger_kill_switch(self, reason: str = "CLOSE_ALL_AND_LOCK activado manualmente"):
        self.manual_kill_switch = True
        self.kill_reason = reason

    def reset_kill_switch(self):
        self.manual_kill_switch = False
        self.kill_reason = ""

    async def evaluate_status(self) -> dict:
        now_bogota = datetime.now(BOGOTA_TZ)
        start_day = datetime(now_bogota.year, now_bogota.month, now_bogota.day, tzinfo=BOGOTA_TZ)
        database = get_db()
        today_pnl = 0.0
        trades_today = 0

        if database is not None:
            cursor = database.trades.find({"created_at": {"$gte": start_day}})
            async for doc in cursor:
                today_pnl += float(doc.get("pnl_usd", 0.0) or 0.0)
                trades_today += 1
        else:
            for t in memory_trades:
                created = t.get("created_at")
                if isinstance(created, datetime) and created >= start_day:
                    today_pnl += float(t.get("pnl_usd", 0.0) or 0.0)
                    trades_today += 1

        good_day_active = today_pnl >= DAILY_PROFIT_TARGET_USD
        shield_floor_usd = round(DAILY_PROFIT_TARGET_USD * 0.90, 2) if good_day_active else 0.0
        auto_locked = (
            today_pnl >= GOOD_DAY_TARGET_USD
            or today_pnl <= -abs(MAX_DAILY_LOSS_USD)
            or (good_day_active and today_pnl < shield_floor_usd)
        )
        locked = self.manual_kill_switch or auto_locked

        status_label = "ACTIVE"
        if self.manual_kill_switch:
            status_label = "CLOSE_ALL_AND_LOCK"
        elif today_pnl >= GOOD_DAY_TARGET_USD:
            status_label = "GOOD_DAY_TARGET_REACHED"
        elif today_pnl <= -abs(MAX_DAILY_LOSS_USD):
            status_label = "MAX_LOSS_REACHED"
        elif good_day_active and today_pnl < shield_floor_usd:
            status_label = "SHIELD_FLOOR_LOCKED"

        return {
            "agent": self.name,
            "status": status_label,
            "bogota_time": now_bogota.strftime("%Y-%m-%d %H:%M:%S"),
            "today_pnl_usd": round(today_pnl, 2),
            "trades_today": trades_today,
            "base_target_usd": round(DAILY_PROFIT_TARGET_USD, 2),
            "good_day_target_usd": round(GOOD_DAY_TARGET_USD, 2),
            "good_day_active": good_day_active,
            "shield_floor_usd": shield_floor_usd,
            "max_loss_usd": round(MAX_DAILY_LOSS_USD, 2),
            "manual_kill_switch": self.manual_kill_switch,
            "kill_reason": self.kill_reason,
            "locked": locked,
        }
