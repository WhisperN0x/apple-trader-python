import json
from typing import Any, Dict
import httpx
from app.config.settings import GEMINI_API_KEY, GEMINI_MODEL


async def audit_signal_with_gemini(
    broker_name: str,
    smc_data: Dict[str, Any],
    ml_data: Dict[str, Any],
) -> Dict[str, Any]:
    if not GEMINI_API_KEY:
        approved = bool(smc_data.get("has_signal")) and bool(ml_data.get("recommend_trade", True))
        return {
            "approved": approved,
            "final_confidence": ml_data.get("adjusted_confidence", smc_data.get("base_confidence", 0.65)),
            "source": "rule_ml_consensus",
            "summary": f"{smc_data.get('reason', '')} | {ml_data.get('reason', '')}",
        }

    prompt = (
        "Eres el auditor institucional de riesgos y Smart Money Concepts (SMC) de Apple Trader. "
        "Evalua esta senal multi-activo y responde UNICAMENTE en JSON valido con llaves: "
        '{"approved": true/false, "final_confidence": 0.0-1.0, "summary": "explicacion breve en espanol"}.\n'
        f"Broker: {broker_name}\n"
        f"SMC: {json.dumps(smc_data, ensure_ascii=False)}\n"
        f"ML_Neural: {json.dumps(ml_data, ensure_ascii=False)}"
    )

    url = f"https://generativelanguage.googleapis.com/v1beta/models/{GEMINI_MODEL}:generateContent?key={GEMINI_API_KEY}"
    try:
        async with httpx.AsyncClient(timeout=12.0) as client:
            res = await client.post(
                url,
                json={
                    "contents": [{"parts": [{"text": prompt}]}],
                    "generationConfig": {"temperature": 0.2, "responseMimeType": "application/json"},
                },
            )
            if res.status_code == 200:
                raw_text = (
                    res.json()
                    .get("candidates", [{}])[0]
                    .get("content", {})
                    .get("parts", [{}])[0]
                    .get("text", "{}")
                )
                parsed = json.loads(raw_text)
                return {
                    "approved": bool(parsed.get("approved", True)) and bool(ml_data.get("recommend_trade", True)),
                    "final_confidence": float(
                        parsed.get("final_confidence", ml_data.get("adjusted_confidence", 0.68))
                    ),
                    "source": GEMINI_MODEL,
                    "summary": str(parsed.get("summary", ml_data.get("reason", ""))),
                }
    except Exception:
        pass

    approved = bool(smc_data.get("has_signal")) and bool(ml_data.get("recommend_trade", True))
    return {
        "approved": approved,
        "final_confidence": ml_data.get("adjusted_confidence", smc_data.get("base_confidence", 0.65)),
        "source": "fallback_ml_consensus",
        "summary": f"{smc_data.get('reason', '')} | {ml_data.get('reason', '')}",
    }


async def ask_gemini_broker_guide(question: str) -> str:
    if not GEMINI_API_KEY:
        return (
            "Guia rapida (GEMINI_API_KEY pendiente en Render): "
            "1) En Render solo van MONGO_URI, API_SECRET_KEY, GEMINI_API_KEY y Telegram. "
            "2) Las llaves de Alpaca, OANDA, Coinbase o Kraken se agregan aqui en la pestana Cuentas, "
            "donde se cifran con Fernet AES-256 en MongoDB Atlas."
        )

    url = f"https://generativelanguage.googleapis.com/v1beta/models/{GEMINI_MODEL}:generateContent?key={GEMINI_API_KEY}"
    system_prompt = (
        "Eres el asistente integrado en la pestana Brokers de Apple Trader (bot en Python multi-activo y multi-cuenta). "
        "Responde en espanol claro, directo y accionable. Recuerda que las credenciales de brokers no van en Render, "
        "sino en la pestana Cuentas de la PWA cifradas con Fernet AES-256."
    )
    try:
        async with httpx.AsyncClient(timeout=15.0) as client:
            res = await client.post(
                url,
                json={
                    "contents": [{"parts": [{"text": f"{system_prompt}\n\nPregunta: {question}"}]}],
                    "generationConfig": {"temperature": 0.4},
                },
            )
            if res.status_code == 200:
                return (
                    res.json()
                    .get("candidates", [{}])[0]
                    .get("content", {})
                    .get("parts", [{}])[0]
                    .get("text", "Sin respuesta.")
                )
            return f"Error consultando Gemini (HTTP {res.status_code})."
    except Exception as exc:
        return f"No se pudo conectar con Gemini: {exc}"
