class RiskAgent:
    """Agente 4: Gestión institucional de riesgo ($7 meta base, 90% piso blindado, Día Bueno $14, freno -$3.50)."""

    @staticmethod
    def evaluate_gate(state: dict) -> dict:
        if state.get("kill_switch"):
            return {"can_trade": False, "reason": "KILL_SWITCH activo (CLOSE_ALL_AND_LOCK)"}

        pnl = float(state.get("daily_pnl", 0.0))
        max_loss = float(state.get("max_daily_loss", -3.50))
        target = float(state.get("daily_target", 7.0))
        good_target = float(state.get("good_day_target", 14.0))
        floor_lock = float(state.get("floor_lock", 0.0))
        good_day = bool(state.get("good_day_mode", False))

        if pnl <= max_loss:
            return {"can_trade": False, "reason": f"Freno diario alcanzado ({pnl:.2f} USD <= {max_loss:.2f} USD)"}

        if good_day:
            if pnl >= good_target:
                return {"can_trade": False, "reason": f"Meta Día Bueno alcanzada (+{pnl:.2f} USD)"}
            if floor_lock > 0 and pnl <= floor_lock:
                return {"can_trade": False, "reason": f"Piso blindado del 90% activado ({pnl:.2f} <= {floor_lock:.2f} USD)"}
            return {"can_trade": True, "reason": "Modo Día Bueno activo con piso blindado"}

        if pnl >= target:
            return {"can_trade": False, "reason": f"Meta base diaria de +${target:.2f} USD alcanzada"}

        return {"can_trade": True, "reason": "Dentro de parámetros de riesgo"}

    @staticmethod
    def calculate_bullet_stake(account_balance: float, consecutive_losses: int = 0) -> float:
        # 3 balas institucionales por sesión (~$1.15 mínimo en cuentas micro)
        if account_balance <= 0:
            return 1.15
        base_bullet = max(1.15, round(account_balance / 3.0, 2))
        if consecutive_losses >= 2:
            return round(max(1.15, base_bullet * 0.5), 2)
        return base_bullet
