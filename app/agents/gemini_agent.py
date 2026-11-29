import os
import json
import httpx


async def audit_with_gemini_and_neural(signal: dict, neural_eval: dict, user_prompt: str = "") -> dict:
    api_key = os.getenv("GEMINI_API_KEY", "")
    combined_prob = neural_eval["combined_probability"]
    lessons = neural_eval["gemini_memory_context"]

    fallback_approved = combined_prob >= 0.58 or neural_eval["shadow_mode"]
    fallback_verdict = {
        "approved": fallback_approved,
        "final_confidence": round((signal["base_confidence"] * 0.45) + (combined_prob * 0.55), 3),
        "reasoning": (
            f"Señal {signal['side']} en {signal['symbol']} ({signal['pattern']}). "
            f"MLP={neural_eval['mlp_probability']*100:.1f}%, RF={neural_eval['rf_probability']*100:.1f}%. "
            f"{lessons}"
        ),
        "neural_feedback_used": True,
    }

    if not api_key:
        return fallback_verdict

    extra_note = f"Instrucción adicional del operador: {user_prompt}" if user_prompt else ""
    prompt = f"""Eres el Director Cuantitativo de Apple Trader.
Evalúa esta oportunidad combinando estructura SMC y nuestras Redes Neuronales:
- Activo: {signal['symbol']} | Dirección: {signal['side']} | Patrón: {signal['pattern']}
- Precio: {signal['price']} | SL: {signal['stop_loss']} | TP: {signal['take_profit']}
- Indicadores: ATR%={signal['atr_pct']}, RSI={signal['rsi']}, EMA_Slope={signal['ema_slope_pct']}
- Predicción Red Neuronal MLP: {neural_eval['mlp_probability']*100:.1f}% | RandomForest: {neural_eval['rf_probability']*100:.1f}%
- Probabilidad Combinada (Tabular + Secuencia 50 velas): {combined_prob*100:.1f}% (Shadow Mode: {neural_eval['shadow_mode']})
- Memoria Aprendida: {lessons}
{extra_note}

Responde EXCLUSIVAMENTE en JSON válido con estas 3 llaves:
{{"approved": true, "final_confidence": 0.78, "reasoning": "explicación clara en español de máximo 2 frases"}}
"""

    url = f"https://generativelanguage.googleapis.com/v1beta/models/gemini-2.5-flash:generateContent?key={api_key}"
    try:
        async with httpx.AsyncClient(timeout=8.0) as client:
            resp = await client.post(
                url,
                json={"contents": [{"parts": [{"text": prompt}]}]},
            )
            if resp.status_code == 200:
                text = resp.json()["candidates"][0]["content"]["parts"][0]["text"]
                clean = text.replace("```json", "").replace("```", "").strip()
                parsed = json.loads(clean)
                return {
                    "approved": bool(parsed.get("approved", fallback_approved)),
                    "final_confidence": round(float(parsed.get("final_confidence", fallback_verdict["final_confidence"])), 3),
                    "reasoning": str(parsed.get("reasoning", fallback_verdict["reasoning"])),
                    "neural_feedback_used": True,
                }
    except Exception:
        pass

    return fallback_verdict
