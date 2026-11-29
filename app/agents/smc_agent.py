import numpy as np
import pandas as pd


def analyze_smc_and_patterns(symbol: str, df: pd.DataFrame) -> dict:
    close = df["close"].values
    high = df["high"].values
    low = df["low"].values

    tr = np.maximum(high[1:] - low[1:], np.maximum(np.abs(high[1:] - close[:-1]), np.abs(low[1:] - close[:-1])))
    atr = float(np.mean(tr[-14:])) if len(tr) >= 14 else float(np.mean(tr))
    last_price = float(close[-1])
    atr_pct = (atr / last_price) * 100.0 if last_price > 0 else 0.1

    deltas = np.diff(close)
    gains = np.where(deltas > 0, deltas, 0.0)
    losses = np.where(deltas < 0, -deltas, 0.0)
    avg_gain = np.mean(gains[-14:]) if len(gains) >= 14 else 0.0001
    avg_loss = np.mean(losses[-14:]) if len(losses) >= 14 else 0.0001
    rs = avg_gain / max(avg_loss, 1e-8)
    rsi = float(100.0 - (100.0 / (1.0 + rs)))

    ema_fast = pd.Series(close).ewm(span=9).mean().values
    ema_slow = pd.Series(close).ewm(span=21).mean().values
    ema_slope_pct = float(((ema_fast[-1] - ema_slow[-1]) / last_price) * 100.0)

    swing_high_prev = float(np.max(high[-20:-5]))
    swing_low_prev = float(np.min(low[-20:-5]))
    recent_high = float(np.max(high[-5:]))
    recent_low = float(np.min(low[-5:]))

    pattern = "ORDER_BLOCK"
    side = "BUY" if ema_fast[-1] >= ema_slow[-1] else "SELL"
    base_confidence = 0.62

    if recent_high > swing_high_prev and close[-1] > ema_fast[-1]:
        pattern = "BOS_BULLISH"
        side = "BUY"
        base_confidence = 0.72
    elif recent_low < swing_low_prev and close[-1] < ema_fast[-1]:
        pattern = "BOS_BEARISH"
        side = "SELL"
        base_confidence = 0.72
    elif recent_low < swing_low_prev and close[-1] > swing_low_prev:
        pattern = "LIQUIDITY_SWEEP_LOW"
        side = "BUY"
        base_confidence = 0.76
    elif recent_high > swing_high_prev and close[-1] < swing_high_prev:
        pattern = "LIQUIDITY_SWEEP_HIGH"
        side = "SELL"
        base_confidence = 0.76
    elif rsi > 67 and ema_slope_pct < 0.05:
        pattern = "M_PATTERN"
        side = "SELL"
        base_confidence = 0.69
    elif rsi < 33 and ema_slope_pct > -0.05:
        pattern = "N_PATTERN"
        side = "BUY"
        base_confidence = 0.69

    sl_distance = max(atr * 1.4, last_price * 0.0015)
    if side == "BUY":
        stop_loss = round(last_price - sl_distance, 5)
        take_profit = round(last_price + sl_distance * 2.2, 5)
        ob_low = round(last_price - sl_distance * 0.75, 5)
        ob_high = round(last_price - sl_distance * 0.15, 5)
    else:
        stop_loss = round(last_price + sl_distance, 5)
        take_profit = round(last_price - sl_distance * 2.2, 5)
        ob_low = round(last_price + sl_distance * 0.15, 5)
        ob_high = round(last_price + sl_distance * 0.75, 5)

    return {
        "symbol": symbol,
        "price": round(last_price, 5),
        "side": side,
        "pattern": pattern,
        "atr": round(atr, 5),
        "atr_pct": round(atr_pct, 4),
        "rsi": round(rsi, 2),
        "ema_slope_pct": round(ema_slope_pct, 4),
        "base_confidence": round(base_confidence, 3),
        "stop_loss": stop_loss,
        "take_profit": take_profit,
        "ob_low": ob_low,
        "ob_high": ob_high,
    }
