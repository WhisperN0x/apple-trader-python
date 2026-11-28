import base64
import io
import matplotlib
matplotlib.use("Agg")
import matplotlib.pyplot as plt
import numpy as np
import pandas as pd


def generate_synthetic_ohlcv(symbol: str = "BTC/USD", rows: int = 40) -> pd.DataFrame:
    seed = sum((idx + 1) * ord(ch) for idx, ch in enumerate(symbol.upper()))
    rng = np.random.default_rng(seed)
    base = 100.0 + (seed % 300)
    closes = np.maximum(1.0, base + np.cumsum(rng.normal(0.0, base * 0.006, size=rows)))
    opens = np.roll(closes, 1)
    opens[0] = closes[0]
    highs = np.maximum(opens, closes) * (1.0 + rng.uniform(0.001, 0.005, size=rows))
    lows = np.minimum(opens, closes) * (1.0 - rng.uniform(0.001, 0.005, size=rows))
    return pd.DataFrame({"open": opens, "high": highs, "low": lows, "close": closes})


def render_clinical_chart_png(symbol: str = "BTC/USD") -> str:
    df = generate_synthetic_ohlcv(symbol=symbol)
    fig, ax = plt.subplots(figsize=(6, 2.5), dpi=100)
    fig.patch.set_facecolor("#07090f")
    ax.set_facecolor("#0f172a")
    ax.plot(df["close"].to_numpy(), color="#38bdf8", linewidth=2)
    ax.set_title(symbol, color="#f8fafc", fontsize=10)
    ax.tick_params(colors="#94a3b8", labelsize=8)
    buf = io.BytesIO()
    fig.tight_layout()
    fig.savefig(buf, format="png", facecolor=fig.get_facecolor())
    plt.close(fig)
    buf.seek(0)
    return base64.b64encode(buf.read()).decode("utf-8")
