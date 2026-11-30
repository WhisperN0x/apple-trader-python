"""
Núcleo Funcional Puro (Functional Design: Principles, Patterns, and Practices).
Funciones deterministas libres de efectos secundarios e I/O.
"""
from typing import Iterable, Tuple
from app.domain.models import NeuralSignal, RiskParameters, TradeExecution, TradeSide, TradingAccount


def compute_protection_levels(entry_price: float, side: TradeSide, risk: RiskParameters) -> Tuple[float, float]:
    sl_ratio = risk.sl_percent / 100.0
    tp_ratio = risk.tp_percent / 100.0
    if side == TradeSide.SELL:
        stop_loss = round(entry_price * (1.0 + sl_ratio), 4)
        take_profit = round(entry_price * (1.0 - tp_ratio), 4)
    else:
        stop_loss = round(entry_price * (1.0 - sl_ratio), 4)
        take_profit = round(entry_price * (1.0 + tp_ratio), 4)
    return stop_loss, take_profit


def is_signal_actionable(signal: NeuralSignal, risk: RiskParameters) -> bool:
    return signal.side != TradeSide.HOLD and signal.hybrid_confidence >= risk.min_ml_confidence


def is_account_within_daily_drawdown(account: TradingAccount, risk: RiskParameters) -> bool:
    return account.daily_pnl > risk.daily_stop_loss_usd


def compute_realized_pnl(is_win: bool, risk: RiskParameters) -> float:
    reward_ratio = risk.tp_percent / max(risk.sl_percent, 0.01)
    if is_win:
        return round(risk.risk_per_trade_usd * reward_ratio * 0.65, 2)
    return round(-risk.risk_per_trade_usd * 0.55, 2)


def aggregate_portfolio_metrics(accounts: Iterable[TradingAccount], trades: Iterable[TradeExecution]) -> dict:
    acc_list = tuple(accounts)
    trade_list = tuple(trades)

    total_balance = round(sum(a.balance for a in acc_list), 2)
    total_equity = round(sum(a.equity for a in acc_list), 2)
    total_daily_pnl = round(sum(a.daily_pnl for a in acc_list), 2)

    wins = tuple(t for t in trade_list if t.pnl_usd > 0)
    losses = tuple(t for t in trade_list if t.pnl_usd < 0)
    gross_profit = round(sum(t.pnl_usd for t in wins), 2)
    gross_loss = round(abs(sum(t.pnl_usd for t in losses)), 2)

    win_rate = round((len(wins) / len(trade_list)) * 100.0, 1) if trade_list else 0.0
    profit_factor = round(gross_profit / gross_loss, 2) if gross_loss > 0 else (gross_profit if gross_profit > 0 else 1.0)

    return {
        "total_balance": total_balance,
        "total_equity": total_equity,
        "total_daily_pnl": total_daily_pnl,
        "win_rate": win_rate,
        "profit_factor": profit_factor,
        "total_trades": len(trade_list),
    }
