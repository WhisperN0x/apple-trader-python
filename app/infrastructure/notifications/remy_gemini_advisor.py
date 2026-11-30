from typing import Any, Dict, List
import httpx

from app.domain.functional_core import aggregate_portfolio_metrics
from app.domain.models import BotState, NeuralSignal, TradeExecution, TradingAccount
from app.domain.ports import CopilotAdvisorPort


class RemyGeminiAdvisor(CopilotAdvisorPort):
    SYSTEM_PERSONA = (
        "Eres Remy, el copiloto neuronal de la app iPhone 16e de Apple Trader. "
        "Tienes personalidad cálida, perspicaz y directa. Respondes en español claro, "
        "explicando métricas reales del bróker Alpaca, estado de órdenes y probabilidad MLP+RF."
    )

    def __init__(self, gemini_api_key: str, gemini_model: str = "gemini-2.5-flash"):
        self._api_key = gemini_api_key
        self._model = gemini_model

    async def ask(
        self,
        user_message: str,
        accounts: List[TradingAccount],
        trades: List[TradeExecution],
        bot_state: BotState,
        signal: NeuralSignal,
        history: List[Dict[str, Any]],
    ) -> Dict[str, Any]:
        metrics = aggregate_portfolio_metrics(accounts, trades)
        context_block = (
            f"Bot: {'OPERANDO' if bot_state.is_running else 'EN PAUSA (' + bot_state.pause_reason + ')'} | "
            f"Último estado: {bot_state.last_signal_summary} | "
            f"Cuentas: {len(accounts)} | Balance: ${metrics['total_balance']} | "
            f"Activo: {bot_state.selected_symbol} | Patrón: {signal.pattern} | "
            f"Confianza MLP+RF: {round(signal.hybrid_confidence * 100, 1)}%."
        )

        if self._api_key:
            url = f"https://generativelanguage.googleapis.com/v1beta/models/{self._model}:generateContent?key={self._api_key}"
            contents = []
            for h in history[-6:]:
                role = "user" if h.get("role") == "user" else "model"
                contents.append({"role": role, "parts": [{"text": h.get("content", "")}]})
            contents.append({
                "role": "user",
                "parts": [{"text": f"[CONTEXTO REAL ALPACA]\n{context_block}\n\n[USUARIO]\n{user_message}"}],
            })
            payload = {
                "systemInstruction": {"parts": [{"text": self.SYSTEM_PERSONA}]},
                "contents": contents,
                "generationConfig": {"temperature": 0.78, "maxOutputTokens": 550},
            }
            try:
                async with httpx.AsyncClient(timeout=14.0) as client:
                    resp = await client.post(url, json=payload)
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
                                "reply": text,
                                "engine": f"Remy ({self._model} + Alpaca Real)",
                                "confidence": signal.hybrid_confidence,
                            }
            except Exception:
                pass

        conf = round(signal.hybrid_confidence * 100, 1)
        text = (
            f"Hola, soy Remy. {bot_state.last_signal_summary} "
            f"En {bot_state.selected_symbol}, detecto {signal.pattern} con {conf}% de probabilidad neuronal."
        )
        return {"reply": text, "engine": "Remy Local Neural Core", "confidence": signal.hybrid_confidence}
