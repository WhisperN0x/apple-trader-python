from typing import Any, Dict, List
from app.infrastructure.config.settings import settings


class AssetClassRiskAllocator:
    """Motor de Riesgo Diferenciado + Circuit Breaker de Pérdida Máxima Diaria."""

    @staticmethod
    def check_daily_circuit_breaker(
        accounts: List[Dict[str, Any]],
        max_daily_loss_pct: float = None
    ) -> Dict[str, Any]:
        limit_pct = abs(float(max_daily_loss_pct if max_daily_loss_pct is not None else settings.MAX_DAILY_LOSS_PCT))
        if not accounts:
            return {"tripped": False, "limit_pct": limit_pct, "reason": ""}

        total_equity = sum(float(a.get("equity", 0.0)) for a in accounts)
        total_daily_pnl = sum(float(a.get("daily_pnl", 0.0)) for a in accounts)
        start_total = total_equity - total_daily_pnl
        portfolio_pnl_pct = ((total_daily_pnl / start_total) * 100.0) if start_total > 0 else 0.0

        if portfolio_pnl_pct <= -limit_pct:
            return {
                "tripped": True,
                "limit_pct": limit_pct,
                "current_pct": round(portfolio_pnl_pct, 2),
                "reason": f"CIRCUIT BREAKER GLOBAL ACTIVADO: Drawdown diario de {portfolio_pnl_pct:.2f}% alcanzó el límite máximo de -{limit_pct:.2f}%."
            }

        for acc in accounts:
            acc_pnl_pct = float(acc.get("daily_pnl_pct", 0.0))
            if acc_pnl_pct <= -limit_pct:
                return {
                    "tripped": True,
                    "limit_pct": limit_pct,
                    "current_pct": round(acc_pnl_pct, 2),
                    "reason": f"CIRCUIT BREAKER EN {acc.get('broker_name')} ({acc.get('account_id')}): Pérdida diaria de {acc_pnl_pct:.2f}% superó el límite de -{limit_pct:.2f}%."
                }

        return {"tripped": False, "limit_pct": limit_pct, "current_pct": round(portfolio_pnl_pct, 2), "reason": ""}

    @staticmethod
    def compute_allocation(
        account: Dict[str, Any],
        symbol: str,
        confidence_pct: float,
        custom_deriv_stake: float = None,
        custom_equity_risk_pct: float = None
    ) -> Dict[str, Any]:
        broker_id = account.get("broker_id", "alpaca").lower()
        equity = float(account.get("equity", 0.0))
        free_balance = float(account.get("free_balance", 0.0))

        deriv_stake = float(custom_deriv_stake if custom_deriv_stake is not None else settings.DERIV_FIXED_STAKE_USD)
        base_risk_pct = float(custom_equity_risk_pct if custom_equity_risk_pct is not None else settings.EQUITY_RISK_PCT)

        conviction_mult = 1.35 if confidence_pct >= 85.0 else (1.15 if confidence_pct >= 75.0 else 1.0)

        if broker_id == "deriv":
            max_safe_stake = round(free_balance * 0.15, 2)
            raw_stake = round(deriv_stake * conviction_mult, 2)
            final_usd = round(max(1.0, min(raw_stake, max_safe_stake, 100.0)), 2)
            return {
                "profile": "DERIV_FIXED_STAKE",
                "label": f"Stake Fijo Deriv (${final_usd:.2f} USD • Conv. {conviction_mult}x)",
                "notional_usd": final_usd,
                "risk_pct_applied": round((final_usd / equity) * 100, 2) if equity > 0 else 0.0
            }

        if broker_id in ("oanda", "fxcm", "ig"):
            effective_pct = base_risk_pct * 0.85 * conviction_mult
            profile = "FOREX_CFD_EQUITY_PCT"
        elif broker_id in ("binance", "bybit", "okx", "kraken", "coinbase"):
            effective_pct = base_risk_pct * 1.00 * conviction_mult
            profile = "CRYPTO_SPOT_EQUITY_PCT"
        else:
            effective_pct = base_risk_pct * 1.15 * conviction_mult
            profile = "EQUITIES_ETF_EQUITY_PCT"

        raw_notional = equity * (effective_pct / 100.0)
        final_usd = round(max(12.0, min(raw_notional, free_balance * 0.25)), 2)

        return {
            "profile": profile,
            "label": f"Riesgo Equity {effective_pct:.2f}% (${final_usd:.2f} USD)",
            "notional_usd": final_usd,
            "risk_pct_applied": round(effective_pct, 2)
        }
