from datetime import datetime, timezone
from typing import Any, Dict, List


class DailyAccountTracker:
    """Rastrea la foto de saldo inicial a las 00:00 UTC, PnL diario ($/%), W/L y Drawdown por cuenta."""

    def __init__(self, account_repo: Any, trade_repo: Any, broker_gateway: Any):
        self._accounts = account_repo
        self._trades = trade_repo
        self._gateway = broker_gateway
        self._current_utc_date: str = self._today_str()
        self._snapshots: Dict[str, Dict[str, Any]] = {}
        self._archived_days: List[Dict[str, Any]] = []

    @staticmethod
    def _today_str() -> str:
        return datetime.now(timezone.utc).strftime("%Y-%m-%d")

    async def ensure_opening_snapshots(self, cards: List[Any]) -> None:
        today = self._today_str()
        if today != self._current_utc_date:
            await self.rollover_daily_snapshots(latest_cards=cards)
            return

        for card in cards:
            if card.account_id not in self._snapshots:
                self._snapshots[card.account_id] = {
                    "date": today,
                    "account_name": card.name,
                    "broker": card.broker,
                    "opening_equity": card.total_equity,
                    "peak_equity": card.total_equity,
                }
            else:
                snap = self._snapshots[card.account_id]
                if card.total_equity > snap["peak_equity"]:
                    snap["peak_equity"] = card.total_equity

    async def rollover_daily_snapshots(self, latest_cards: List[Any] | None = None) -> None:
        """Ejecutado a las 00:00 UTC: archiva el resumen del día anterior y reinicia contadores a cero."""
        prev_date = self._current_utc_date
        if self._snapshots:
            self._archived_days.insert(
                0,
                {
                    "date": prev_date,
                    "closed_at_utc": datetime.now(timezone.utc).isoformat(),
                    "accounts": list(self._snapshots.values()),
                },
            )
            self._archived_days = self._archived_days[:30]

        self._current_utc_date = self._today_str()
        self._snapshots.clear()

        if latest_cards:
            for card in latest_cards:
                self._snapshots[card.account_id] = {
                    "date": self._current_utc_date,
                    "account_name": card.name,
                    "broker": card.broker,
                    "opening_equity": card.total_equity,
                    "peak_equity": card.total_equity,
                }

    async def compute_daily_metrics(self, cards: List[Any]) -> Dict[str, Any]:
        await self.ensure_opening_snapshots(cards)
        today = self._today_str()

        recent_trades = await self._trades.list_recent_trades(limit=100)
        todays_trades = [
            t for t in recent_trades
            if str(getattr(t, "timestamp", "")).startswith(today)
        ]

        per_account: Dict[str, Dict[str, Any]] = {}
        total_opening = 0.0
        total_current = 0.0
        total_peak = 0.0

        for card in cards:
            snap = self._snapshots.get(card.account_id, {})
            opening = float(snap.get("opening_equity", card.total_equity) or card.total_equity)
            peak = max(float(snap.get("peak_equity", opening)), card.total_equity)
            pnl_usd = round(card.total_equity - opening, 2)
            pnl_pct = round((pnl_usd / opening) * 100.0, 2) if opening > 0 else 0.0
            dd_usd = round(max(0.0, peak - card.total_equity), 2)
            dd_pct = round((dd_usd / peak) * 100.0, 2) if peak > 0 else 0.0

            acc_trades = [t for t in todays_trades if str(getattr(t, "account_id", "")) == card.account_id]
            wins = sum(1 for t in acc_trades if float(getattr(t, "pnl_usd", 0.0)) > 0)
            losses = sum(1 for t in acc_trades if float(getattr(t, "pnl_usd", 0.0)) < 0)

            per_account[card.account_id] = {
                "opening_equity": round(opening, 2),
                "current_equity": round(card.total_equity, 2),
                "daily_pnl_usd": pnl_usd,
                "daily_pnl_pct": pnl_pct,
                "daily_drawdown_usd": dd_usd,
                "daily_drawdown_pct": dd_pct,
                "wins_today": wins,
                "losses_today": losses,
                "trades_today": len(acc_trades),
            }
            total_opening += opening
            total_current += card.total_equity
            total_peak += peak

        portfolio_pnl_usd = round(total_current - total_opening, 2)
        portfolio_pnl_pct = round((portfolio_pnl_usd / total_opening) * 100.0, 2) if total_opening > 0 else 0.0
        portfolio_dd_pct = round((max(0.0, total_peak - total_current) / total_peak) * 100.0, 2) if total_peak > 0 else 0.0

        total_wins = sum(1 for t in todays_trades if float(getattr(t, "pnl_usd", 0.0)) > 0)
        total_losses = sum(1 for t in todays_trades if float(getattr(t, "pnl_usd", 0.0)) < 0)

        return {
            "utc_date": today,
            "portfolio_opening_equity": round(total_opening, 2),
            "portfolio_current_equity": round(total_current, 2),
            "portfolio_daily_pnl_usd": portfolio_pnl_usd,
            "portfolio_daily_pnl_pct": portfolio_pnl_pct,
            "portfolio_drawdown_pct": portfolio_dd_pct,
            "wins_today": total_wins,
            "losses_today": total_losses,
            "trades_today_count": len(todays_trades),
            "per_account": per_account,
            "archived_history": self._archived_days[:7],
        }
