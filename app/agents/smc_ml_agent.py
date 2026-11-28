from typing import Any, Dict
from app.services.chart_vision import generate_synthetic_ohlcv, render_clinical_chart_png


def evaluate_signal_multimodal_clinical(symbol: str = "BTC/USD") -> Dict[str, Any]:
    df = generate_synthetic_ohlcv(symbol=symbol)
    last_close = float(df["close"].iloc[-1])
    return {
        "symbol": symbol,
        "last_close": round(last_close, 4),
        "chart_b64": render_clinical_chart_png(symbol=symbol),
    }
