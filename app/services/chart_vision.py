import base64
import io
from typing import Any, Dict
import matplotlib
matplotlib.use("Agg")
import matplotlib.pyplot as plt
import numpy as np
import pandas as pd


def generate_synthetic_ohlcv(symbol: str, bars: int = 60) -> pd.DataFrame:
    seed = abs(hash(symbol)) % (2**31)
    rng = np.random.default_rng(seed + int(pd.Timestamp.utcnow().minute))
    base_price = 2650.0 if "XAU" in symbol else (95000.0 if "BTC" in symbol else (1.0850 if "EUR" in symbol else 225.0))
    vol = base_price * 0.0022
    returns = rng.normal(loc=0.00015, scale=1.0, size=bars) * vol
    closes = base_price + np.cumsum(returns)
    opens = np.roll(closes, 1)
    opens[0] = base_price
    highs = np.maximum(opens, closes) + np.abs(rng.normal(0, vol * 0.6, size=bars))
    lows = np.minimum(opens, closes) - np.abs(rng.normal(0, vol * 0.6, size=bars))
    volumes = rng.integers(120, 1500, size=bars)
    df = pd.DataFrame({
        "open": opens,
        "high": highs,
        "low": lows,
        "close": closes,
        "volume": volumes,
    })
    df["ema20"] = df["close"].ewm(span=20, adjust=False).mean()
    df["vwap"] = (df["close"] * df["volume"]).cumsum() / df["volume"].cumsum()
    return df


def render_clinical_chart_png(df: pd.DataFrame, symbol: str, side: str, vitals: Dict[str, Any]) -> str:
    fig, (ax1, ax2) = plt.subplots(2, 1, figsize=(8.5, 5.2), gridspec_kw={"height_ratios": [3.2, 1]}, dpi=130)
    fig.patch.set_facecolor("#07090d")
    for ax in (ax1, ax2):
        ax.set_facecolor("#0d1117")
        ax.tick_params(colors="#9ca3af", labelsize=8)
        for spine in ax.spines.values():
            spine.set_color("#1f2937")

    x = np.arange(len(df))
    for i in range(len(df)):
        o, h, l, c = df.iloc[i][["open", "high", "low", "close"]]
        color = "#10b981" if c >= o else "#ef4444"
        ax1.plot([i, i], [l, h], color=color, linewidth=1.0)
        ax1.bar(i, abs(c - o) if abs(c - o) > 0 else 1e-6, bottom=min(o, c), width=0.58, color=color, edgecolor=color)

    ax1.plot(x, df["ema20"], color="#38bdf8", linewidth=1.3, label="EMA20 (Pulso Basal)")
    ax1.plot(x, df["vwap"], color="#f59e0b", linewidth=1.2, linestyle="--", label="VWAP (Homeostasis)")

    last_close = float(df["close"].iloc[-1])
    sl_dist = float(vitals.get("atr", last_close * 0.004)) * 1.4
    tp_dist = sl_dist * 2.1
    if side.upper() == "BUY":
        sl_price, tp_price = last_close - sl_dist, last_close + tp_dist
    else:
        sl_price, tp_price = last_close + sl_dist, last_close - tp_dist

    ax1.axhline(tp_price, color="#22c55e", linestyle=":", linewidth=1.1, label=f"TP {tp_price:.4f}")
    ax1.axhline(sl_price, color="#f43f5e", linestyle=":", linewidth=1.1, label=f"SL {sl_price:.4f}")
    ax1.set_title(
        f"ECG CLÍNICO SMC · {symbol} ({side.upper()}) | Triage: {vitals.get('clinical_score', 0):.0f}/100 | Ritmo: {vitals.get('cardiac_rhythm', 'SINUSAL')}",
        color="#f3f4f6",
        fontsize=9.5,
        fontweight="bold",
        loc="left",
    )
    ax1.legend(loc="upper left", fontsize=7.5, facecolor="#111827", edgecolor="#374151", labelcolor="#e5e7eb")
    ax1.grid(True, color="#1f2937", linestyle="--", alpha=0.4)

    vol_colors = ["#10b981" if df.iloc[i]["close"] >= df.iloc[i]["open"] else "#ef4444" for i in range(len(df))]
    ax2.bar(x, df["volume"], color=vol_colors, alpha=0.75, width=0.6)
    ax2.set_ylabel("Perfusión Vol.", color="#9ca3af", fontsize=7.5)
    ax2.grid(True, color="#1f2937", linestyle="--", alpha=0.35)

    plt.tight_layout()
    buf = io.BytesIO()
    plt.savefig(buf, format="png", facecolor=fig.get_facecolor())
    plt.close(fig)
    buf.seek(0)
    return base64.b64encode(buf.read()).decode("utf-8")
