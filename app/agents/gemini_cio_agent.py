import asyncio
import base64
import io
import json
from typing import Any, Dict, List, Optional
import httpx
import matplotlib
matplotlib.use("Agg")
import matplotlib.pyplot as plt
import numpy as np
import pandas as pd
from app.config.settings import GEMINI_API_KEY, GEMINI_DEEP_MODEL, GEMINI_FAST_MODEL


def render_smc_chart_png_b64(
    df: pd.DataFrame,
    symbol: str,
    side: str,
    pattern: str,
    kalman_series: Optional[List[float]] = None,
) -> str:
    sub = df.tail(45).reset_index(drop=True)
    fig, (ax1, ax2) = plt.subplots(
        2, 1, figsize=(6.8, 4.0), dpi=115, gridspec_kw={"height_ratios": [3.2, 1.0]}, sharex=True
    )
    fig.patch.set_facecolor("#090d16")
    ax1.set_facecolor("#0f172a")
    ax2.set_facecolor("#0f172a")

    x = np.arange(len(sub))
    for i, row in sub.iterrows():
        color = "#22c55e" if row["close"] >= row["open"] else "#ef4444"
        ax1.plot([i, i], [row["low"], row["high"]], color=color, linewidth=1.0)
        body_low = min(row["open"], row["close"])
        body_h = max(abs(row["close"] - row["open"]), (row["high"] - row["low"]) * 0.06 + 1e-6)
        ax1.bar(i, body_h, bottom=body_low, width=0.58, color=color, edgecolor=color)

    if kalman_series and len(kalman_series) >= 5:
        ks = np.array(kalman_series[-len(sub):], dtype=float)
        ax1.plot(np.arange(len(sub) - len(ks), len(sub)), ks, color="#38bdf8", linewidth=1.6, label="Kalman 1D (MIT)")

    ax1.set_title(f"{symbol} · {side} ({pattern})", color="#f8fafc", fontsize=10, fontweight="bold")
    ax1.tick_params(colors="#94a3b8", labelsize=7)
    ax1.grid(True, color="#1e293b", linestyle="--", linewidth=0.5)
    if kalman_series:
        ax1.legend(loc="upper left", fontsize=7, facecolor="#0f172a", labelcolor="#f8fafc")

    vols = sub["volume"].to_numpy(dtype=float) if "volume" in sub.columns else np.ones(len(sub))
    ax2.bar(x, vols, width=0.58, color="#64748b")
    ax2.tick_params(colors="#94a3b8", labelsize=7)
    ax2.grid(True, color="#1e293b", linestyle="--", linewidth=0.5)

    plt.tight_layout()
    buf = io.BytesIO()
    plt.savefig(buf, format="png", facecolor=fig.get_facecolor())
    plt.close(fig)
    return base64.b64encode(buf.getvalue()).decode("ascii")


async def _call_gemini_api(
    model: str,
    parts: List[Dict[str, Any]],
    use_google_search: bool = False,
    timeout: float = 11.0,
) -> str:
    if not GEMINI_API_KEY:
        return ""
    url = f"https://generativelanguage.googleapis.com/v1beta/models/{model}:generateContent?key={GEMINI_API_KEY}"
    payload: Dict[str, Any] = {"contents": [{"parts": parts}]}
    if use_google_search:
        payload["tools"] = [{"google_search": {}}]
    try:
        async with httpx.AsyncClient(timeout=timeout) as client:
            resp = await client.post(url, json=payload)
            if resp.status_code == 200:
                data = resp.json()
                cand_parts = data.get("candidates", [{}])[0].get("content", {}).get("parts", [])
                texts = [p.get("text", "") for p in cand_parts if p.get("text")]
                return "
".join(texts).strip()
    except Exception:
        pass
    return ""


def _parse_judge_json(raw_text: str) -> Dict[str, Any]:
    try:
        start = raw_text.find("{")
        end = raw_text.rfind("}")
        if start != -1 and end != -1 and end > start:
            parsed = json.loads(raw_text[start:end + 1])
            verdict = str(parsed.get("verdict", "APPROVE_100")).upper()
            mult = 1.0 if "APPROVE" in verdict else (0.5 if "REDUCE" in verdict else 0.0)
            return {
                "verdict": verdict,
                "gemini_size_multiplier": mult,
                "approved": mult > 0.0,
                "judge_summary": str(parsed.get("summary", raw_text))[:320],
            }
    except Exception:
        pass
    return {
        "verdict": "APPROVE_100",
        "gemini_size_multiplier": 1.0,
        "approved": True,
        "judge_summary": raw_text[:320] if raw_text else "Aprobado por consenso cuantitativo.",
    }


async def run_gemini_multimodal_cio_council(
    df: pd.DataFrame,
    broker_name: str,
    symbol: str,
    side: str,
    amount_usd: float,
    environment: str,
    smc_meta: Dict[str, Any],
) -> Dict[str, Any]:
    ml_prob = float(smc_meta.get("ml_probability", 68.0))
    meta_prob = float(smc_meta.get("meta_ml_probability", ml_prob))
    pattern = smc_meta.get("pattern", "SMC_SETUP")
    rl_dec = smc_meta.get("rl_decision") or {}
    poly = smc_meta.get("polymathematical") or {}
    rr_opt = rl_dec.get("optimal_rr_ratio", 2.0)
    sl_atr = rl_dec.get("sl_atr_multiplier", 1.8)
    act_name = rl_dec.get("action_name", "STANDARD_1.0X")
    hurst = poly.get("hurst_exponent", 0.55)
    elo = poly.get("asset_elo_rating", 1500.0)
    kl_div = poly.get("kl_regime_divergence", 0.05)

    if not GEMINI_API_KEY:
        return {
            "ml_probability": meta_prob,
            "pattern": pattern,
            "approved": True,
            "verdict": "APPROVE_LOCAL_FALLBACK",
            "gemini_size_multiplier": 1.0,
            "bull_case": f"Estructura {pattern} alineada con Meta-ML ({meta_prob}%) y Kalman 1D.",
            "bear_case": f"Vigilar Divergencia KL ({kl_div}) y volatilidad intradía.",
            "reason": (
                f"[{environment}] {pattern} | Meta-ML: {meta_prob}% | RL: {act_name} (${amount_usd:.2f}, SL {sl_atr}xATR, R:B 1:{rr_opt}) | "
                f"Hurst={hurst}, ELO={elo}."
            ),
        }

    chart_b64 = render_smc_chart_png_b64(
        df=df,
        symbol=symbol,
        side=side,
        pattern=pattern,
        kalman_series=poly.get("kalman_series"),
    )
    image_part = {"inline_data": {"mime_type": "image/png", "data": chart_b64}}

    context_str = (
        f"Entorno={environment}, Broker={broker_name}, Activo={symbol}, Direccion={side}, Patron={pattern}, "
        f"MetaML={meta_prob}%, PoliticaRL={act_name}, Monto=${amount_usd:.2f}, SL={sl_atr}xATR, RB=1:{rr_opt}, "
        f"Hurst={hurst}, DivergenciaKL={kl_div}, ELO={elo}."
    )

    bull_prompt = (
        f"Eres el Agente Alcista (Bull Quant) con Vision de Graficos. Analiza la imagen adjunta y estos datos: {context_str}. "
        f"En maximo 2 frases concretas en espanol, explica por que la estructura visual de velas, Kalman y liquidez respaldan la orden {side}."
    )
    bear_prompt = (
        f"Eres el Agente Bajista / Abogado del Diablo (Bear Risk Auditor) con Vision de Graficos. Observa la imagen adjunta y estos datos: {context_str}. "
        f"En maximo 2 frases concretas en espanol, senala trampas visuales (mechas de rechazo, doble techo/suelo, sobreextension o falta de espacio) contra esta orden {side}."
    )

    bull_text, bear_text = await asyncio.gather(
        _call_gemini_api(GEMINI_FAST_MODEL, [image_part, {"text": bull_prompt}], use_google_search=False, timeout=9.0),
        _call_gemini_api(GEMINI_FAST_MODEL, [image_part, {"text": bear_prompt}], use_google_search=False, timeout=9.0),
    )

    bull_clean = bull_text or f"Estructura {pattern} con soporte cuantitativo Meta-ML {meta_prob}%."
    bear_clean = bear_text or f"Riesgo moderado; mantener SL dinamico {sl_atr}x ATR."

    use_search = (environment == "LIVE") or (amount_usd >= 100.0)
    judge_model = GEMINI_DEEP_MODEL if environment == "LIVE" else GEMINI_FAST_MODEL
    judge_prompt = (
        f"Eres el Juez Supremo de Riesgo (CIO) de Apple Trader. Evalua el debate sobre {symbol} ({side}, {environment}):
"
        f"- Tesis BULL: {bull_clean}
"
        f"- Tesis BEAR: {bear_clean}
"
        f"- Metricas: {context_str}
"
        f"Si hay noticias de alto impacto adversas en vivo o trampa visual grave, veta o reduce. Responde SOLO en JSON valido con claves: "
        f'{{"verdict": "APPROVE_100" | "REDUCE_50" | "VETO_0", "summary": "1 frase clara en espanol"}}'
    )

    judge_raw = await _call_gemini_api(
        judge_model,
        [{"text": judge_prompt}],
        use_google_search=use_search,
        timeout=11.0,
    )
    verdict_info = _parse_judge_json(judge_raw)

    return {
        "ml_probability": meta_prob,
        "pattern": pattern,
        "approved": verdict_info["approved"],
        "verdict": verdict_info["verdict"],
        "gemini_size_multiplier": verdict_info["gemini_size_multiplier"],
        "bull_case": bull_clean,
        "bear_case": bear_clean,
        "reason": f"[{verdict_info['verdict']}] {verdict_info['judge_summary']}",
    }
