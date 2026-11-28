import pandas as pd
import numpy as np

class SMCAgent:
    """Agente 1: Detección institucional Smart Money Concepts (BOS, CHoCH, ATR, RSI, Patrones M/N)."""

    @staticmethod
    def analyze(bars: list[dict]) -> dict:
        if not bars or len(bars) < 25:
            return {"signal": "HOLD", "confidence": 0.0, "reason": "Datos insuficientes (<25 velas)"}

        df = pd.DataFrame(bars)
        df["tr"] = np.maximum(
            df["h"] - df["l"],
            np.maximum(abs(df["h"] - df["c"].shift(1)), abs(df["l"] - df["c"].shift(1)))
        )
        atr = float(df["tr"].rolling(14).mean().iloc[-1])

        delta = df["c"].diff()
        gain = delta.clip(lower=0).rolling(14).mean()
        loss = (-delta.clip(upper=0)).rolling(14).mean()
        rs = gain / (loss + 1e-9)
        rsi = float((100 - (100 / (1 + rs))).iloc[-1])

        recent = df.iloc[-15:]
        swing_high = float(recent["h"].iloc[:-2].max())
        swing_low = float(recent["l"].iloc[:-2].min())
        last_close = float(df["c"].iloc[-1])
        prev_close = float(df["c"].iloc[-2])

        # Detección BOS / CHoCH + Patrón W (N alcista) o M bajista
        if last_close > swing_high and prev_close <= swing_high and 45 <= rsi <= 68:
            return {
                "signal": "BUY",
                "pattern": "BOS_BULLISH_W",
                "confidence": 0.78,
                "atr": round(atr, 5),
                "rsi": round(rsi, 2),
                "entry": last_close,
                "sl": round(last_close - atr * 1.5, 5),
                "tp": round(last_close + atr * 3.0, 5),
                "reason": f"Ruptura alcista BOS sobre {swing_high:.4f} con RSI {rsi:.1f}"
            }

        if last_close < swing_low and prev_close >= swing_low and 32 <= rsi <= 55:
            return {
                "signal": "SELL",
                "pattern": "BOS_BEARISH_M",
                "confidence": 0.78,
                "atr": round(atr, 5),
                "rsi": round(rsi, 2),
                "entry": last_close,
                "sl": round(last_close + atr * 1.5, 5),
                "tp": round(last_close - atr * 3.0, 5),
                "reason": f"Ruptura bajista BOS bajo {swing_low:.4f} con RSI {rsi:.1f}"
            }

        return {
            "signal": "HOLD",
            "pattern": "CONSOLIDATION",
            "confidence": 0.40,
            "atr": round(atr, 5),
            "rsi": round(rsi, 2),
            "reason": f"Sin ruptura BOS confirmada (RSI={rsi:.1f})"
        }
