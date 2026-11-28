import os
import httpx

class GeminiAgent:
    """Agente 3: Auditoría inteligente de señales SMC + ML y asistente en panel de Brókers."""

    @staticmethod
    async def audit_signal(symbol: str, smc: dict, ml_prob: float) -> dict:
        api_key = os.getenv("GEMINI_API_KEY", "").strip()
        if not api_key:
            approved = ml_prob >= 0.62 and smc.get("confidence", 0) >= 0.70
            return {
                "approved": approved,
                "note": "Filtro cuantitativo local aplicado (GEMINI_API_KEY pendiente en Render)."
            }

        prompt = (
            f"Eres el auditor institucional de Apple Trader. Evalúa esta señal:\n"
            f"Activo: {symbol} | Señal: {smc.get('signal')} | Patrón: {smc.get('pattern')} | "
            f"RSI: {smc.get('rsi')} | Probabilidad ML: {ml_prob*100:.1f}%.\n"
            f"Responde SOLO en una línea iniciando con APROBAR o RECHAZAR seguido de una razón breve."
        )
        url = f"https://generativelanguage.googleapis.com/v1beta/models/gemini-2.5-flash:generateContent?key={api_key}"
        try:
            async with httpx.AsyncClient(timeout=10.0) as client:
                r = await client.post(url, json={"contents": [{"parts": [{"text": prompt}]}]})
                if r.status_code == 200:
                    text = r.json()["candidates"][0]["content"]["parts"][0]["text"].strip()
                    approved = text.upper().startswith("APROBAR")
                    return {"approved": approved, "note": text}
        except Exception as e:
            return {"approved": ml_prob >= 0.65, "note": f"Respaldo ML activo ({e})"}

        return {"approved": ml_prob >= 0.65, "note": "Validación de respaldo aplicada."}

    @staticmethod
    async def ask_broker_guide(question: str, broker_name: str = "") -> str:
        api_key = os.getenv("GEMINI_API_KEY", "").strip()
        q_lower = question.lower()
        if not api_key:
            if "alpaca" in q_lower or "alpaca" in broker_name.lower():
                return (
                    "Guía rápida Alpaca Markets: 1) Entra a app.alpaca.markets. 2) Elige Paper Trading (Demo) o Live. "
                    "3) En 'API Keys' pulsa Generate New Key. 4) Copia API Key ID y Secret Key y pégalos en la pestaña "
                    "Cuentas de esta PWA (se cifran con AES-256 en MongoDB, nunca en Render)."
                )
            if "oanda" in q_lower or "oanda" in broker_name.lower():
                return (
                    "Guía rápida OANDA v20: 1) Ingresa a tu portal OANDA fxTrade / Practice. 2) Ve a 'Manage API Access'. "
                    "3) Genera un Personal Access Token y copia tu Account ID (ej. 101-001-...). 4) Regístralo en la pestaña Cuentas."
                )
            return (
                "Sugerencia de sesión (Hora Bogotá): En ventanas 8:35–11:30 AM y 2:00–3:50 PM prioriza acciones EE. UU. (AAPL, NVDA, SPY) "
                "y Oro (XAU_USD). Fuera de horario bursátil o en la ventana 7:00–11:00 PM opera Cripto 24/7 (BTC/USD, ETH/USD). "
                "(Configura GEMINI_API_KEY en Render para respuestas dinámicas completas)."
            )

        system_ctx = (
            "Eres el copiloto de Apple Trader. Responde en español, claro, conciso y práctico. "
            "Recuerda que las credenciales de brókers se guardan cifradas con Fernet AES-256 desde la PWA en MongoDB Atlas, "
            "NO en variables de entorno de Render."
        )
        url = f"https://generativelanguage.googleapis.com/v1beta/models/gemini-2.5-flash:generateContent?key={api_key}"
        try:
            async with httpx.AsyncClient(timeout=12.0) as client:
                r = await client.post(
                    url,
                    json={
                        "contents": [
                            {"parts": [{"text": f"{system_ctx}\nBróker contexto: {broker_name}\nConsulta: {question}"}]}
                        ]
                    },
                )
                if r.status_code == 200:
                    return r.json()["candidates"][0]["content"]["parts"][0]["text"].strip()
        except Exception as e:
            return f"No se pudo contactar a Gemini en este momento ({e}). Verifica tu GEMINI_API_KEY en Render."
        return "Consulta procesada. Verifica que tu GEMINI_API_KEY sea válida en Render."
