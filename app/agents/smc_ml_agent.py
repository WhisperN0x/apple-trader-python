from typing import Any, Dict, Optional
import httpx
import numpy as np
import pandas as pd
from sklearn.ensemble import RandomForestClassifier

from app.agents.medical_psych_agent import diagnose_market_physiology
from app.config.settings import GEMINI_API_KEY, GEMINI_DEEP_MODEL, GEMINI_FAST_MODEL
from app.services.chart_vision import generate_synthetic_ohlcv, render_clinical_chart_png


def _train_baseline_rf() -> RandomForestClassifier:
    rng = np.random.default_rng(42)
    X = rng.normal(size=(240, 5))
    score = 0.9 * X[:, 0] + 0.7 * X[:, 1] - 0.6 * np.abs(X[:, 2]) + 0.5 * X[:, 3] + 0.4 * X[:, 4]
    y = (score > 0.15).astype(int)
    clf = RandomForestClassifier(n_estimators=80, max_depth=5, random_state=42)
    clf.fit(X, y)
    return clf


_RF_MODEL = _train_baseline_rf()


def analyze_smc_structure(df: pd.DataFrame, side: str) -> Dict[str, Any]:
    closes = df["close"].values
    ema20 = df["ema20"].values
    vwap = df["vwap"].values

    bos_bull = closes[-1] > np.max(closes[-12:-1])
    bos_bear = closes[-1] < np.min(closes[-12:-1])
    choch = (closes[-1] > ema20[-1] and closes[-4] < ema20[-4]) or (closes[-1] < ema20[-1] and closes[-4] > ema20[-4])

    swing_diff = (closes[-1] - closes[-6]) / max(closes[-6], 1e-6)
    pattern = "PATRÓN N ALCISTA" if (side.upper() == "BUY" and swing_diff > 0) else (
        "PATRÓN M BAJISTA" if (side.upper() == "SELL" and swing_diff < 0) else "CONSOLIDACIÓN SMC"
    )

    fvg_detected = abs(closes[-1] - closes[-3]) > np.std(np.diff(closes[-15:])) * 1.4
    structure_aligned = (side.upper() == "BUY" and (bos_bull or closes[-1] >= vwap[-1])) or (
        side.upper() == "SELL" and (bos_bear or closes[-1] <= vwap[-1])
    )

    return {
        "bos_bull": bool(bos_bull),
        "bos_bear": bool(bos_bear),
        "choch": bool(choch),
        "fvg_detected": bool(fvg_detected),
        "pattern": pattern,
        "structure_aligned": bool(structure_aligned),
    }


async def evaluate_signal_multimodal_clinical(
    broker_name: str,
    symbol: str,
    side: str,
    amount_usd: float,
    environment: str = "PAPER",
    psych_state: Optional[Dict[str, Any]] = None,
) -> Dict[str, Any]:
    df = generate_synthetic_ohlcv(symbol, bars=60)
    smc = analyze_smc_structure(df, side)
    vitals = diagnose_market_physiology(df, symbol, side)
    chart_b64 = render_clinical_chart_png(df, symbol, side, vitals)

    features = np.array([[
        1.2 if smc["structure_aligned"] else -0.8,
        (vitals["clinical_score"] - 60.0) / 20.0,
        vitals["dist_ema_atr"] - 1.0,
        vitals["perfusion_ratio"] - 1.0,
        0.8 if smc["fvg_detected"] else -0.2,
    ]])
    ml_prob = float(_RF_MODEL.predict_proba(features)[0][1] * 100.0)
    ml_prob = float(np.clip(ml_prob * 0.72 + vitals["clinical_score"] * 0.28, 5.0, 99.0))

    gemini_verdict = "APROBADO_HEURISTICO"
    gemini_reason = (
        f"SMC: {smc['pattern']} | Triage Médico: {vitals['triage_level']} "
        f"({vitals['clinical_score']}/100, {vitals['cardiac_rhythm']})."
    )

    if GEMINI_API_KEY:
        model_name = GEMINI_DEEP_MODEL if environment.upper() == "LIVE" else GEMINI_FAST_MODEL
        psych_summary = (
            f"Distress={psych_state.get('distress_score', 0)}/100 ({psych_state.get('status', 'N/A')})"
            if psych_state else "No reportado"
        )
        prompt = (
            "Actúa como Junta Médica-Clínica y Psiquiátrica de Trading Institucional para Apple Trader.\n"
            "Analiza el gráfico ECG adjunto y estos signos vitales:\n"
            f"- Bróker: {broker_name} ({environment.upper()}) | Activo: {symbol} | Lado: {side.upper()} | Monto: ${amount_usd:.2f}\n"
            f"- Estructura SMC: {smc}\n"
            f"- Fisiología Médica: Triage {vitals['clinical_score']}/100 ({vitals['triage_level']}), "
            f"Ritmo={vitals['cardiac_rhythm']}, Inflamación={vitals['inflammation_status']}, Perfusión={vitals['perfusion_ratio']}x\n"
            f"- Estado Psiquiátrico del Operador: {psych_summary}\n"
            f"- Probabilidad Meta-ML: {ml_prob:.1f}%\n"
            "Responde en máximo 2 frases claras indicando si el diagnóstico clínico-psiquiátrico APRUEBA o RECHAZA la intervención y por qué."
        )
        url = f"https://generativelanguage.googleapis.com/v1beta/models/{model_name}:generateContent?key={GEMINI_API_KEY}"
        payload = {
            "contents": [{
                "parts": [
                    {"text": prompt},
                    {"inline_data": {"mime_type": "image/png", "data": chart_b64}},
                ]
            }]
        }
        try:
            async with httpx.AsyncClient(timeout=18.0) as client:
                resp = await client.post(url, json=payload)
                if resp.status_code == 200:
                    data = resp.json()
                    text = data["candidates"][0]["content"]["parts"][0]["text"].strip()
                    gemini_reason = text
                    gemini_verdict = "RECHAZADO_CLINICO" if "RECHAZA" in text.upper() else "APROBADO_CLINICO"
        except Exception as exc:
            gemini_reason += f" (Fallback local: {exc})"

    return {
        "ml_probability": round(ml_prob, 2),
        "smc": smc,
        "medical_vitals": vitals,
        "gemini_verdict": gemini_verdict,
        "reason": gemini_reason,
        "chart_preview_b64": chart_b64,
    }
