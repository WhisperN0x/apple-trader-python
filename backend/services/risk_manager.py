from typing import Any, Dict, List


class RiskAndAllocationManager:
    """Calcula tamaño de posición según reglas globales y aplica cortafuegos de riesgo."""

    @staticmethod
    def calculate_position_for_account(
        account: Dict[str, Any],
        entry_price: float,
        stop_loss: float,
        take_profit: float | None,
        risk_pct: float,
    ) -> Dict[str, Any]:
        equity = float(account.get("equity") or account.get("balance") or 0.0)
        if equity <= 0:
            return {
                "valid": False,
                "reason": f"La cuenta '{account.get('alias')}' tiene saldo en $0.00.",
            }

        sl_distance = abs(entry_price - stop_loss)
        if sl_distance <= 0:
            return {"valid": False, "reason": "Stop Loss inválido."}

        risk_usd = equity * (float(risk_pct) / 100.0)
        units = risk_usd / sl_distance
        rr_ratio = None
        if take_profit is not None and take_profit > 0:
            rr_ratio = round(abs(take_profit - entry_price) / sl_distance, 2)

        return {
            "valid": True,
            "account_id": account.get("account_id"),
            "alias": account.get("alias"),
            "broker": account.get("broker"),
            "environment": account.get("environment"),
            "equity": round(equity, 2),
            "risk_usd": round(risk_usd, 2),
            "effective_risk_pct": round(float(risk_pct), 2),
            "units": round(units, 4),
            "rr_ratio": rr_ratio,
        }

    @staticmethod
    def check_daily_circuit_breaker(
        trades: List[Dict[str, Any]],
        total_equity: float,
        max_daily_loss_pct: float,
        max_open_trades: int,
    ) -> Dict[str, Any]:
        open_trades = [t for t in trades if str(t.get("status", "")).upper() == "OPEN"]
        if len(open_trades) >= max_open_trades:
            return {
                "allowed": False,
                "reason": f"Límite de {max_open_trades} operaciones simultáneas alcanzado.",
            }

        realized_loss = sum(
            abs(float(t.get("pnl_usd", 0.0)))
            for t in trades
            if str(t.get("status", "")).upper() == "LOSS" and float(t.get("pnl_usd", 0.0)) < 0
        )
        max_loss_usd = total_equity * (max_daily_loss_pct / 100.0)
        if total_equity > 0 and realized_loss >= max_loss_usd:
            return {
                "allowed": False,
                "reason": f"Cortafuegos diario activo (${realized_loss:.2f} / ${max_loss_usd:.2f}).",
            }

        return {"allowed": True, "reason": "OK"}
