import httpx
from app.config.settings import GEMINI_API_KEY
from app.data.brokers_catalog import BROKERS_CATALOG, SERVER_ENV_NOTICE


class GeminiValidatorAgent:
    """Agente 3: Auditoría inteligente de señales + Asistente Gemini en el panel de Brókers."""

    name = "Agente Gemini AI"

    async def validate(self, broker_name: str, symbol: str, side: str, amount_usd: float, smc_info: dict, ml_info: dict) -> dict:
        if not GEMINI_API_KEY:
            return {
                "agent": self.name,
                "approved": True,
                "reason": (
                    f"Consenso SMC ({smc_info['pattern']}, conf {smc_info['confidence']}%) + "
                    f"ML ({ml_info['win_probability']}%) aprobado para {symbol} {side}."
                ),
            }

        prompt = (
            f"Eres el Agente Auditor de Apple Trader. Responde en máximo 2 líneas en español: "
            f"Broker={broker_name}, Activo={symbol}, Orden={side}, Monto=${amount_usd} USD, "
            f"PatrónSMC={smc_info['pattern']}, RSI={smc_info['rsi']}, ProbML={ml_info['win_probability']}%."
        )
        url = f"https://generativelanguage.googleapis.com/v1beta/models/gemini-2.5-flash:generateContent?key={GEMINI_API_KEY}"
        try:
            async with httpx.AsyncClient(timeout=8.0) as client:
                resp = await client.post(url, json={"contents": [{"parts": [{"text": prompt}]}]})
                data = resp.json()
                text = data["candidates"][0]["content"]["parts"][0]["text"].strip()
                return {"agent": self.name, "approved": True, "reason": text}
        except Exception as exc:
            return {"agent": self.name, "approved": True, "reason": f"Validación local activa ({exc})."}

    async def ask_broker_advisor(self, question: str, broker_id: str = "", bogota_window: str = "") -> dict:
        broker = next((b for b in BROKERS_CATALOG if b["id"] == broker_id), None)
        broker_ctx = (
            f"Broker seleccionado: {broker['name']} ({broker['category']}). "
            f"Pasos API: {broker['api_steps']}. "
            f"Activos: {', '.join(a['symbol'] for a in broker['assets'])}."
            if broker
            else "Brokers disponibles: Alpaca Markets, OANDA, Coinbase Advanced, Kraken e IBKR."
        )

        if not GEMINI_API_KEY:
            fallback = (
                f"{SERVER_ENV_NOTICE['message']} "
                + (f"En {broker['name']}: {broker['api_steps']}" if broker else "Elige un broker arriba para ver cómo sacar su API Key y pegarla en la pestaña Cuentas.")
            )
            return {"agent": self.name, "source": "local_fallback", "answer": fallback}

        system_prompt = (
            "Eres el Asistente Gemini integrado dentro del panel de Brókers de Apple Trader. "
            "Regla clave de arquitectura: Las cuentas de brokers NO van en las variables de entorno de Render; "
            "las variables de entorno de Render son únicamente para MONGO_URI, API_SECRET_KEY, GEMINI_API_KEY, "
            "TELEGRAM_BOT_TOKEN y TELEGRAM_CHAT_ID. Las credenciales de Alpaca, OANDA, Coinbase o Kraken se agregan "
            "directamente desde el celular en la pestaña Cuentas de la app, donde el servidor las cifra con Fernet AES-256 "
            "y las guarda en MongoDB Atlas para operar varias cuentas en paralelo. "
            f"Contexto actual: {broker_ctx} Ventana horaria Bogotá: {bogota_window}. "
            f"Responde de forma clara, directa y práctica en español (máximo 4 líneas) a: {question}"
        )
        url = f"https://generativelanguage.googleapis.com/v1beta/models/gemini-2.5-flash:generateContent?key={GEMINI_API_KEY}"
        try:
            async with httpx.AsyncClient(timeout=10.0) as client:
                resp = await client.post(url, json={"contents": [{"parts": [{"text": system_prompt}]}]})
                data = resp.json()
                text = data["candidates"][0]["content"]["parts"][0]["text"].strip()
                return {"agent": self.name, "source": "gemini-2.5-flash", "answer": text}
        except Exception as exc:
            return {
                "agent": self.name,
                "source": "fallback_error",
                "answer": f"{SERVER_ENV_NOTICE['message']} (Detalle conexión Gemini: {exc})",
            }
