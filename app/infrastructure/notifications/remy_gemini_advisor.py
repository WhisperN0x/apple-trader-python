from typing import Any, Dict, List
import httpx

from app.domain.functional_core import aggregate_portfolio_metrics
from app.domain.models import BotState, NeuralSignal, TradeExecution, TradingAccount
from app.domain.ports import CopilotAdvisorPort


class RemyGeminiAdvisor(CopilotAdvisorPort):
    SYSTEM_PERSONA = (
        "Eres Remy, el copiloto neuronal de la app iPhone 16e de Apple Trader. "
        "Tienes personalidad cálida, perspicaz y directa. Respondes en español claro, "
        "explicando métricas de trading (Balance, Equidad, Win Rate, SL/TP y probabilidad neuronal MLP+RF) "
        "usando los datos reales del portafolio del usuario."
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
            f"Cuentas: {len(accounts)} | Balance: ${metrics['total_balance']} | WinRate: {metrics['win_rate']}% | "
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
                "parts": [{"text": f"[CONTEXTO IPHONE 16E]\n{context_block}\n\n[USUARIO]\n{user_message}"}],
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
                                "engine": f"Remy ({self._model} + MLP/RF)",
                                "confidence": signal.hybrid_confidence,
                            }
            except Exception:
                pass

        conf = round(signal.hybrid_confidence * 100, 1)
        if "pausa" in user_message.lower():
            text = (
                f"Estoy en pausa por seguridad: {bot_state.pause_reason} "
                "Toca 'Operar Bot' en tu iPhone 16e cuando quieras que empiece a escanear."
            )
        else:
            text = (
                f"Hola, soy Remy. Veo {len(accounts)} cuenta(s) con balance total de ${metrics['total_balance']} USD. "
                f"En {bot_state.selected_symbol}, la red neuronal detecta {signal.pattern} con {conf}% de probabilidad "
                f"(RSI {signal.rsi})."
            )
        return {"reply": text, "engine": "Remy Local Neural Core", "confidence": signal.hybrid_confidence}
