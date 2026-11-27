from datetime import datetime, timezone
from typing import Any, Dict, Optional
import httpx
import numpy as np
import pandas as pd
from app.agents.ml_trainer import predict_ensemble_probability
from app.config.settings import GEMINI_API_KEY


def get_trading_session(hour_utc: int) -> str:
    if 13 <= hour_utc < 21:
        return "NEW_YORK"
    if 7 <= hour_utc < 13:
        return "LONDON"
    return "ASIA_CRYPTO"


def analyze_smc_structure(df: pd.DataFrame) -> Dict[str, Any]:
    closes = df["close"].to_numpy(dtype=float)
    highs = df["high"].to_numpy(dtype=float)
    lows = df["low"].to_numpy(dtype=float)
    now_utc = datetime.now(timezone.utc)
    hour_utc = now_utc.hour
    session = get_trading_session(hour_utc)

    if len(closes) < 15:
        return {
            "pattern": "NEUTRAL",
            "side": "BUY",
            "momentum": 0.0,
            "volatility": 0.005,
            "spread_ratio": 0.001,
            "rsi_proxy": 50.0,
            "structure_score": 0.5,
            "hour_utc": hour_utc,
            "session": session,
            "ml_probability": 55.0,
            "rf_probability": 55.0,
            "mlp_probability": 55.0,
        }

    recent_high = float(np.max(highs[-10:-1]))
    recent_low = float(np.min(lows[-10:-1]))
    last_close = float(closes[-1])
    prev_close = float(closes[-2])
    returns = np.diff(closes[-20:]) / np.maximum(closes[-21:-1], 1e-8)
    volatility = float(np.std(returns))
    momentum = float((last_close - closes[-8]) / max(closes[-8], 1e-8))
    spread_ratio = float(np.mean((highs[-5:] - lows[-5:]) / np.maximum(closes[-5:], 1e-8)))

    if last_close > recent_high and prev_close <= recent_high:
        pattern = "BULLISH_BOS_N"
        side = "BUY"
        structure_score = 0.84
    elif last_close < recent_low and prev_close >= recent_low:
        pattern = "BEARISH_CHoCH_M"
        side = "SELL"
        structure_score = 0.82
    elif momentum >= 0:
        pattern = "ORDER_BLOCK_DEMAND"
        side = "BUY"
        structure_score = 0.68
    else:
        pattern = "ORDER_BLOCK_SUPPLY"
        side = "SELL"
        structure_score = 0.66

    rsi_proxy = float(50.0 + np.clip(momentum * 2500.0, -35.0, 35.0))
    proba_info = predict_ensemble_probability(
        momentum=momentum,
        volatility=volatility,
        rsi_proxy=rsi_proxy,
        structure_score=structure_score,
        hour_utc=hour_utc,
        spread_ratio=spread_ratio,
    )

    return {
        "pattern": pattern,
        "side": side,
        "momentum": round(momentum, 5),
        "volatility": round(volatility, 5),
        "spread_ratio": round(spread_ratio, 5),
        "rsi_proxy": round(rsi_proxy, 2),
        "structure_score": structure_score,
        "hour_utc": hour_utc,
        "session": session,
        **proba_info,
    }


async def evaluate_signal_with_gemini(
    broker_name: str,
    symbol: str,
    side: str,
    amount_usd: float,
    environment: str = "PAPER",
    smc_meta: Optional[Dict[str, Any]] = None,
) -> Dict[str, Any]:
    meta = smc_meta or {"pattern": "SMC_SETUP", "ml_probability": 68.0, "session": "NEW_YORK"}
    ml_prob = float(meta.get("ml_probability", 68.0))
    pattern = meta.get("pattern", "SMC_SETUP")
    session = meta.get("session", "NEW_YORK")

    if not GEMINI_API_KEY:
        return {
            "ml_probability": ml_prob,
            "pattern": pattern,
            "approved": True,
            "reason": f"[{environment}] Señal SMC ({pattern}) en sesión {session} | Ensamble RF+MLP: {ml_prob}%.",
        }

    prompt = (
        f"Eres un analista cuantitativo SMC. Evalua en 1 frase corta en espanol: "
        f"Entorno={environment}, Broker={broker_name}, Activo={symbol}, Direccion={side}, "
        f"Monto=${amount_usd:.2f} USD, Patron={pattern}, Sesion={session}, ProbabilidadEnsamble={ml_prob}%."
    )
    url = f"https://generativelanguage.googleapis.com/v1beta/models/gemini-2.5-flash:generateContent?key={GEMINI_API_KEY}"
    try:
        async with httpx.AsyncClient(timeout=8.0) as client:
            resp = await client.post(url, json={"contents": [{"parts": [{"text": prompt}]}]})
            if resp.status_code == 200:
                data = resp.json()
                text = (
                    data.get("candidates", [{}])[0]
                    .get("content", {})
                    .get("parts", [{}])[0]
                    .get("text", "")
                    .strip()
                )
                if text:
                    return {
                        "ml_probability": ml_prob,
                        "pattern": pattern,
                        "approved": True,
                        "reason": text,
                    }
    except Exception:
        pass

    return {
        "ml_probability": ml_prob,
        "pattern": pattern,
        "approved": True,
        "reason": f"[{environment}] {side} {symbol} ({pattern}) | Probabilidad RF+MLP {ml_prob}%.",
    }
