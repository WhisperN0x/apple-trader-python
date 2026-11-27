from typing import Any, Dict, List, Optional
import numpy as np
import pandas as pd


def evaluate_macro_bias_1h(candles_1h: Optional[List[Dict[str, float]]]) -> Dict[str, Any]:
    """
    Microfractalidad (Capa 1H): Determina la estructura institucional macro
    usando EMA20, EMA50 y ruptura de maximos/minimos recientes en 1 hora.
    """
    if not candles_1h or len(candles_1h) < 25:
        return {"bias": "NEUTRAL", "ema_fast": 0.0, "ema_slow": 0.0, "reason": "Sin velas 1H suficientes."}

    df = pd.DataFrame(candles_1h)
    close = df["close"]
    ema20 = float(close.ewm(span=20, adjust=False).mean().iloc[-1])
    ema50 = float(close.ewm(span=min(50, len(close)), adjust=False).mean().iloc[-1])
    last_c = float(close.iloc[-1])

    if last_c > ema20 and ema20 >= ema50 * 0.998:
        return {
            "bias": "BULLISH",
            "ema_fast": round(ema20, 6),
            "ema_slow": round(ema50, 6),
            "reason": f"Estructura 1H alcista (Precio {last_c:.4f} > EMA20 {ema20:.4f}).",
        }
    if last_c < ema20 and ema20 <= ema50 * 1.002:
        return {
            "bias": "BEARISH",
            "ema_fast": round(ema20, 6),
            "ema_slow": round(ema50, 6),
            "reason": f"Estructura 1H bajista (Precio {last_c:.4f} < EMA20 {ema20:.4f}).",
        }
    return {
        "bias": "NEUTRAL",
        "ema_fast": round(ema20, 6),
        "ema_slow": round(ema50, 6),
        "reason": "Estructura 1H en rango de equilibrio.",
    }


def analyze_smc_structure(
    symbol: str,
    candles: List[Dict[str, float]],
    candles_1h: Optional[List[Dict[str, float]]] = None,
) -> Dict[str, Any]:
    """
    Agente 1 (SMC + Microfractalidad 1H/5m):
    - Evalua sesgo macro en 1H + gatillo institucional en 5m (BOS, CHoCH, Order Block, M/N).
    - Calcula ATR(14), RSI(14), pendiente EMA20, TP (1.8x ATR) y SL inicial (1.0x ATR).
    """
    macro = evaluate_macro_bias_1h(candles_1h)

    if not candles or len(candles) < 25:
        return {
            "has_signal": False,
            "symbol": symbol,
            "side": "HOLD",
            "pattern": "NONE",
            "macro_bias": macro["bias"],
            "price": 0.0,
            "atr": 0.0,
            "atr_pct": 0.0,
            "rsi": 50.0,
            "ema_slope_pct": 0.0,
            "tp_price": 0.0,
            "sl_price": 0.0,
            "base_confidence": 0.0,
            "reason": "Insuficientes velas para analisis SMC.",
        }

    df = pd.DataFrame(candles)
    high = df["high"]
    low = df["low"]
    close = df["close"]

    prev_close = close.shift(1)
    tr = pd.concat(
        [
            high - low,
            (high - prev_close).abs(),
            (low - prev_close).abs(),
        ],
        axis=1,
    ).max(axis=1)
    atr = float(tr.rolling(14).mean().iloc[-1])
    last_close = float(close.iloc[-1])
    if atr <= 0:
        atr = max(last_close * 0.002, 0.0001)
    atr_pct = float((atr / last_close) * 100.0) if last_close > 0 else 0.0

    ema20 = close.ewm(span=20, adjust=False).mean()
    ema_prev = float(ema20.iloc[-5]) if len(ema20) >= 5 else float(ema20.iloc[0])
    ema_now = float(ema20.iloc[-1])
    ema_slope_pct = float(((ema_now - ema_prev) / ema_prev) * 100.0) if ema_prev > 0 else 0.0

    delta = close.diff()
    gain = delta.clip(lower=0.0).rolling(14).mean()
    loss = (-delta.clip(upper=0.0)).rolling(14).mean()
    rs = gain / loss.replace(0.0, np.nan)
    rsi_series = 100.0 - (100.0 / (1.0 + rs))
    rsi = float(rsi_series.fillna(50.0).iloc[-1])

    recent_high = float(high.iloc[-20:-2].max())
    recent_low = float(low.iloc[-20:-2].min())
    prev_high = float(high.iloc[-2])
    prev_low = float(low.iloc[-2])

    side = "HOLD"
    pattern = "NONE"
    confidence = 0.0
    reason = "Mercado en consolidacion sin ruptura institucional limpia."

    if prev_high > recent_high and last_close < recent_high and rsi >= 62.0:
        side = "SELL"
        pattern = "M_PATTERN"
        confidence = 0.74
        reason = f"Barrida de liquidez alcista (Patron M) sobre {recent_high:.4f} con RSI={rsi:.1f}."
    elif prev_low < recent_low and last_close > recent_low and rsi <= 38.0:
        side = "BUY"
        pattern = "N_PATTERN"
        confidence = 0.74
        reason = f"Barrida de liquidez bajista (Patron N) bajo {recent_low:.4f} con RSI={rsi:.1f}."
    elif last_close > recent_high and 52.0 <= rsi <= 72.0:
        side = "BUY"
        pattern = "BOS"
        confidence = 0.69
        reason = f"BOS alcista confirmando cierre sobre {recent_high:.4f} (RSI={rsi:.1f})."
    elif last_close < recent_low and 28.0 <= rsi <= 48.0:
        side = "SELL"
        pattern = "BOS"
        confidence = 0.69
        reason = f"BOS bajista confirmando cierre bajo {recent_low:.4f} (RSI={rsi:.1f})."
    elif ema_slope_pct > 0.08 and 46.0 <= rsi <= 56.0 and last_close > ema_now:
        side = "BUY"
        pattern = "CHOCH"
        confidence = 0.66
        reason = f"CHoCH alcista sobre EMA20 (pendiente={ema_slope_pct:+.2f}%, RSI={rsi:.1f})."
    elif ema_slope_pct < -0.08 and 44.0 <= rsi <= 54.0 and last_close < ema_now:
        side = "SELL"
        pattern = "CHOCH"
        confidence = 0.66
        reason = f"CHoCH bajista bajo EMA20 (pendiente={ema_slope_pct:+.2f}%, RSI={rsi:.1f})."
    elif 35.0 <= rsi <= 43.0 and last_close > float(df["open"].iloc[-1]):
        side = "BUY"
        pattern = "ORDER_BLOCK"
        confidence = 0.64
        reason = f"Reaccion alcista en Order Block de demanda (RSI={rsi:.1f})."
    elif 57.0 <= rsi <= 65.0 and last_close < float(df["open"].iloc[-1]):
        side = "SELL"
        pattern = "ORDER_BLOCK"
        confidence = 0.64
        reason = f"Reaccion bajista en Order Block de oferta (RSI={rsi:.1f})."

    # Filtro de Microfractalidad 1H + 5m:
    # Rechaza rupturas BOS/CHoCH que vayan abiertamente en contra de la tendencia 1H,
    # permitiendo unicamente patrones de reversion de liquidez (M/N) con alta confluencia.
    if side == "BUY" and macro["bias"] == "BEARISH" and pattern not in ("N_PATTERN",):
        return {
            "has_signal": False,
            "symbol": symbol,
            "side": "HOLD",
            "pattern": pattern,
            "macro_bias": macro["bias"],
            "price": round(last_close, 6),
            "atr": round(atr, 6),
            "atr_pct": round(atr_pct, 4),
            "rsi": round(rsi, 2),
            "ema_slope_pct": round(ema_slope_pct, 4),
            "tp_price": round(last_close, 6),
            "sl_price": round(last_close, 6),
            "base_confidence": 0.0,
            "reason": f"Filtrada por Microfractalidad: compra 5m en contra de estructura 1H bajista.",
        }
    if side == "SELL" and macro["bias"] == "BULLISH" and pattern not in ("M_PATTERN",):
        return {
            "has_signal": False,
            "symbol": symbol,
            "side": "HOLD",
            "pattern": pattern,
            "macro_bias": macro["bias"],
            "price": round(last_close, 6),
            "atr": round(atr, 6),
            "atr_pct": round(atr_pct, 4),
            "rsi": round(rsi, 2),
            "ema_slope_pct": round(ema_slope_pct, 4),
            "tp_price": round(last_close, 6),
            "sl_price": round(last_close, 6),
            "base_confidence": 0.0,
            "reason": f"Filtrada por Microfractalidad: venta 5m en contra de estructura 1H alcista.",
        }

    # Bonus de confianza cuando 1H y 5m coinciden exactamente
    if (side == "BUY" and macro["bias"] == "BULLISH") or (side == "SELL" and macro["bias"] == "BEARISH"):
        confidence = min(0.88, confidence + 0.06)
        reason = f"{reason} [Confluencia 1H {macro['bias']}]"

    if side == "BUY":
        tp_price = last_close + (1.8 * atr)
        sl_price = last_close - (1.0 * atr)
    elif side == "SELL":
        tp_price = last_close - (1.8 * atr)
        sl_price = last_close + (1.0 * atr)
    else:
        tp_price = last_close
        sl_price = last_close

    return {
        "has_signal": side in ("BUY", "SELL"),
        "symbol": symbol,
        "side": side,
        "pattern": pattern,
        "macro_bias": macro["bias"],
        "price": round(last_close, 6),
        "atr": round(atr, 6),
        "atr_pct": round(atr_pct, 4),
        "rsi": round(rsi, 2),
        "ema_slope_pct": round(ema_slope_pct, 4),
        "tp_price": round(tp_price, 6),
        "sl_price": round(sl_price, 6),
        "base_confidence": round(confidence, 4),
        "reason": reason,
    }
