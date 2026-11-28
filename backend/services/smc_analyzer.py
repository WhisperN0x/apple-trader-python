from typing import Any, Dict, List
import numpy as np
import pandas as pd


class SMCQuantitativeAnalyzer:
    """Analizador cuantitativo SMC, patrones M/N y volatilidad ATR con Pandas y NumPy."""

    @staticmethod
    def analyze_candles(symbol: str, timeframe: str, candles: List[Dict[str, float]]) -> Dict[str, Any]:
        df = pd.DataFrame(candles)
        if len(df) < 15:
            last_close = float(df["close"].iloc[-1]) if len(df) else 100.0
            return {
                "symbol": symbol,
                "timeframe": timeframe,
                "current_price": last_close,
                "smc_structure": "RANGO_CONSOLIDACION",
                "bias": "NEUTRAL",
                "pattern_mn": "SIN_PATRON_CLARO",
                "atr": round(last_close * 0.01, 5),
                "atr_pct": 1.0,
                "suggested_side": "BUY",
                "suggested_sl": round(last_close * 0.988, 5),
                "suggested_tp": round(last_close * 1.026, 5),
                "rr_ratio": 2.17,
                "features": [0.0, 1.0, 0.5, 0.0, 0.5],
            }

        df["ema_fast"] = df["close"].ewm(span=9, adjust=False).mean()
        df["ema_slow"] = df["close"].ewm(span=21, adjust=False).mean()

        prev_close = df["close"].shift(1).fillna(df["open"])
        tr = np.maximum(
            df["high"] - df["low"],
            np.maximum(
                (df["high"] - prev_close).abs(),
                (df["low"] - prev_close).abs(),
            ),
        )
        atr = float(tr.rolling(14, min_periods=1).mean().iloc[-1])
        current_price = float(df["close"].iloc[-1])
        atr_pct = round((atr / max(0.00001, current_price)) * 100.0, 3)

        recent_high = float(df["high"].iloc[-20:-1].max())
        recent_low = float(df["low"].iloc[-20:-1].min())
        ema_fast_now = float(df["ema_fast"].iloc[-1])
        ema_slow_now = float(df["ema_slow"].iloc[-1])

        if current_price > recent_high and ema_fast_now > ema_slow_now:
            smc_structure = "BOS_ALCISTA (Quiebre de Estructura)"
            bias = "ALCISTA"
        elif current_price < recent_low and ema_fast_now < ema_slow_now:
            smc_structure = "BOS_BAJISTA (Quiebre de Estructura)"
            bias = "BAJISTA"
        elif ema_fast_now > ema_slow_now:
            smc_structure = "CHOCH_ALCISTA + Order Block Demanda"
            bias = "ALCISTA"
        else:
            smc_structure = "CHOCH_BAJISTA + Order Block Oferta"
            bias = "BAJISTA"

        # Detección geométrica de patrones M (doble techo) / W-N (doble suelo / impulso)
        tail = df["close"].iloc[-12:].to_numpy(dtype=float)
        mid = len(tail) // 2
        first_peak = float(np.max(tail[:mid]))
        second_peak = float(np.max(tail[mid:]))
        first_trough = float(np.min(tail[:mid]))
        second_trough = float(np.min(tail[mid:]))

        if bias == "ALCISTA" and second_trough >= first_trough * 0.996:
            pattern_mn = "PATRON_N_ALCISTA (Mínimo Creciente)"
        elif bias == "BAJISTA" and second_peak <= first_peak * 1.004:
            pattern_mn = "PATRON_M_BAJISTA (Máximo Decreciente)"
        else:
            pattern_mn = "FVG_DESEQUILIBRIO_ACTIVO"

        suggested_side = "BUY" if bias == "ALCISTA" else "SELL"
        sl_dist = max(atr * 1.35, current_price * 0.004)
        tp_dist = sl_dist * 2.4

        if suggested_side == "BUY":
            suggested_sl = round(current_price - sl_dist, 5)
            suggested_tp = round(current_price + tp_dist, 5)
        else:
            suggested_sl = round(current_price + sl_dist, 5)
            suggested_tp = round(current_price - tp_dist, 5)

        ema_spread_pct = ((ema_fast_now - ema_slow_now) / max(0.00001, current_price)) * 100.0
        range_pos = (current_price - recent_low) / max(0.00001, (recent_high - recent_low))
        momentum_5 = ((current_price - float(df["close"].iloc[-6])) / max(0.00001, float(df["close"].iloc[-6]))) * 100.0

        features = [
            round(ema_spread_pct, 4),
            round(atr_pct, 4),
            round(float(np.clip(range_pos, 0.0, 1.0)), 4),
            round(momentum_5, 4),
            1.0 if bias == "ALCISTA" else 0.0,
        ]

        return {
            "symbol": symbol,
            "timeframe": timeframe,
            "current_price": round(current_price, 5),
            "smc_structure": smc_structure,
            "bias": bias,
            "pattern_mn": pattern_mn,
            "atr": round(atr, 5),
            "atr_pct": atr_pct,
            "suggested_side": suggested_side,
            "suggested_sl": suggested_sl,
            "suggested_tp": suggested_tp,
            "rr_ratio": 2.4,
            "features": features,
        }
