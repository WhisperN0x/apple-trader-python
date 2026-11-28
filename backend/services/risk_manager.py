from typing import Any, Dict, List


class RiskAndAllocationManager:
    """Calcula tamaño exacto de posición, valida Stop Loss y asigna órdenes multicuenta."""

    @staticmethod
    def calculate_position_for_account(
        account: Dict[str, Any],
        entry_price: float,
        stop_loss: float,
        take_profit: float | None,
        risk_mode: str,
        risk_value: float,
        max_risk_pct_limit: float,
    ) -> Dict[str, Any]:
        equity = float(account.get("equity") or account.get("balance") or 0.0)
        if equity <= 0:
            return {
                "valid": False,
                "reason": f"La cuenta '{account.get('alias')}' tiene saldo/equity en $0.00.",
            }

        sl_distance = abs(entry_price - stop_loss)
        if sl_distance <= 0:
            return {
                "valid": False,
                "reason": "El Stop Loss no puede ser igual al precio de entrada.",
            }

        if risk_mode == "PERCENT":
            effective_pct = min(float(risk_value), float(max_risk_pct_limit))
            risk_usd = equity * (effective_pct / 100.0)
        else:
            requested_usd = float(risk_value)
            max_allowed_usd = equity * (float(max_risk_pct_limit) / 100.0)
            risk_usd = min(requested_usd, max_allowed_usd)
            effective_pct = (risk_usd / equity) * 100.0

        units = risk_usd / sl_distance
        notional_usd = units * entry_price

        rr_ratio = None
        reward_usd = None
        if take_profit is not None and take_profit > 0:
            tp_distance = abs(take_profit - entry_price)
            rr_ratio = round(tp_distance / sl_distance, 2)
            reward_usd = round(units * tp_distance, 2)

        return {
            "valid": True,
            "account_id": account.get("account_id"),
            "alias": account.get("alias"),
            "broker": account.get("broker"),
            "environment": account.get("environment"),
            "equity": round(equity, 2),
            "risk_usd": round(risk_usd, 2),
            "effective_risk_pct": round(effective_pct, 2),
            "units": round(units, 4),
            "notional_usd": round(notional_usd, 2),
            "rr_ratio": rr_ratio,
            "reward_usd": reward_usd,
        }

    @staticmethod
    def check_daily_circuit_breaker(
        trades: List[Dict[str, Any]],
        total_equity: float,
        max_daily_loss_pct: float,
        max_open_trades: int,
    ) -> Dict[str, Any]:
        open_trades = [t for t in trades if t.get("status") == "OPEN"]
        if len(open_trades) >= max_open_trades:
            return {
                "allowed": False,
                "reason": f"Límite alcanzado: ya hay {len(open_trades)}/{max_open_trades} operaciones abiertas.",
            }

        realized_loss = sum(
            abs(float(t.get("pnl_usd", 0.0)))
            for t in trades
            if t.get("status") == "LOSS" and float(t.get("pnl_usd", 0.0)) < 0
        )
        max_loss_usd = total_equity * (max_daily_loss_pct / 100.0)
        if total_equity > 0 and realized_loss >= max_loss_usd:
            return {
                "allowed": False,
                "reason": f"Cortafuegos activo: pérdida acumulada (${realized_loss:.2f}) alcanzó el máximo ({max_daily_loss_pct}%).",
            }

        return {"allowed": True, "reason": "OK"}
