import numpy as np
import pandas as pd
from app.agents.smc_agent import analyze_smc_and_patterns
from app.agents.ml_neural_agent import neural_brain
from app.agents.deep_sequence_agent import deep_sequence_agent


def run_symbol_backtest(symbol: str, df: pd.DataFrame, risk_per_trade_usd: float = 10.0) -> dict:
    if len(df) < 65:
        return {"error": "Se requieren al menos 65 velas históricas para el backtest."}

    wins = 0
    losses = 0
    gross_profit = 0.0
    gross_loss = 0.0
    equity_curve = [0.0]
    synthetic_trades = []

    i = 55
    while i < len(df) - 10:
        window_df = df.iloc[i - 55 : i].copy()
        signal = analyze_smc_and_patterns(symbol, window_df)
        entry = signal["price"]
        sl = signal["stop_loss"]
        tp = signal["take_profit"]
        side = signal["side"]

        future = df.iloc[i : min(i + 15, len(df))]
        outcome = None
        exit_idx = i + 1
        for step_idx, (_, row) in enumerate(future.iterrows()):
            if side == "BUY":
                if row["low"] <= sl:
                    outcome = "LOSS"
                    exit_idx = i + step_idx + 1
                    break
                if row["high"] >= tp:
                    outcome = "WIN"
                    exit_idx = i + step_idx + 1
                    break
            else:
                if row["high"] >= sl:
                    outcome = "LOSS"
                    exit_idx = i + step_idx + 1
                    break
                if row["low"] <= tp:
                    outcome = "WIN"
                    exit_idx = i + step_idx + 1
                    break

        if outcome in ("WIN", "LOSS"):
            pnl = round(risk_per_trade_usd * 2.2, 2) if outcome == "WIN" else round(-risk_per_trade_usd, 2)
            if outcome == "WIN":
                wins += 1
                gross_profit += pnl
            else:
                losses += 1
                gross_loss += abs(pnl)
            equity_curve.append(round(equity_curve[-1] + pnl, 2))

            closes = window_df["close"].tolist()
            feats = neural_brain.build_features(signal, closes, is_live=False).tolist()
            seq_vec, _ = deep_sequence_agent.extract_sequence_tensor(window_df)
            synthetic_trades.append({
                "symbol": symbol,
                "pattern": signal["pattern"],
                "account_mode": "BACKTEST",
                "result": outcome,
                "pnl_usd": pnl,
                "features": feats,
                "seq_features": seq_vec.tolist(),
            })
            i = exit_idx + 2
        else:
            i += 3

    total = wins + losses
    win_rate = round((wins / max(total, 1)) * 100.0, 1)
    profit_factor = round(gross_profit / max(gross_loss, 0.01), 2)
    peaks = np.maximum.accumulate(equity_curve)
    drawdowns = np.array(equity_curve) - peaks
    max_dd = round(float(np.min(drawdowns)), 2)

    return {
        "symbol": symbol,
        "candles_analyzed": len(df),
        "total_trades": total,
        "wins": wins,
        "losses": losses,
        "win_rate": win_rate,
        "profit_factor": profit_factor,
        "net_pnl_usd": round(equity_curve[-1], 2),
        "max_drawdown_usd": max_dd,
        "training_samples": synthetic_trades,
    }
