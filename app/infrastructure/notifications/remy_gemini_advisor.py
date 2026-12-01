import httpx


class RemyGeminiAdvisor:
    def __init__(self, api_key: str = "", model: str = "gemini-2.5-flash"):
        self.api_key = api_key
        self.model = model

    async def ask_gemini(self, prompt: str, context_summary: str) -> str:
        if not self.api_key:
            return ""
        url = f"https://generativelanguage.googleapis.com/v1beta/models/{self.model}:generateContent?key={self.api_key}"
        full_prompt = (
            "Eres Remy, el copiloto cuantitativo de Apple Trader v10.8. Responde en español, técnico y accionable "
            "basándote en esta telemetría real (incluyendo Circuit Breaker diario, órdenes Bracket SL/TP nativas y "
            "reentrenamiento adaptativo del MLPClassifier):\n"
            f"{context_summary}\n\nPregunta del usuario: {prompt}"
        )
        try:
            async with httpx.AsyncClient(timeout=8.0) as client:
                resp = await client.post(
                    url,
                    json={"contents": [{"parts": [{"text": full_prompt}]}]}
                )
                if resp.status_code == 200:
                    data = resp.json()
                    return data["candidates"][0]["content"]["parts"][0]["text"]
        except Exception:
            pass
        return ""
