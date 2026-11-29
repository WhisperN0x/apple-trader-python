from typing import Any, Dict, List
import httpx
from app.core.config import settings


class RemyNeuralChat:
    SYSTEM_PERSONA = (
        "Eres Remy, el núcleo neuronal y copiloto conversacional de Apple Trader. "
        "Tienes personalidad cálida, perspicaz, directa y un toque de ingenio humano — nunca suenas como un robot repetitivo ni das respuestas de plantilla. "
        "Hablas en español natural, explicas conceptos de trading (balance, equidad, margen, drawdown, Win Rate, Stop Loss, Take Profit, patrones M/N y probabilidad neuronal) "
        "de forma sencilla para alguien que está aprendiendo, usando los números reales de sus cuentas cuando estén disponibles."
    )

    async def reply(
        self,
        user_message: str,
        accounts: List[Dict[str, Any]],
        trades: List[Dict[str, Any]],
        bot_state: Dict[str, Any],
        neural_snapshot: Dict[str, Any],
        history: List[Dict[str, Any]],
    ) -> Dict[str, Any]:
        total_balance = round(sum(float(a.get("balance", 0)) for a in accounts), 2)
        active_accounts = [a for a in accounts if a.get("is_active")]
        wins = len([t for t in trades if float(t.get("pnl_usd", 0)) > 0])
        total_trades = len(trades)
        win_rate = round((wins / total_trades) * 100, 1) if total_trades else 0.0

        context_block = (
            f"Estado del Bot: {'OPERANDO EN VIVO' if bot_state.get('is_running') else 'EN PAUSA (' + str(bot_state.get('pause_reason')) + ')'}. "
            f"Cuentas registradas: {len(accounts)} (activas para operar: {len(active_accounts)}). "
            f"Balance total consolidado: ${total_balance} USD. "
            f"Operaciones cerradas: {total_trades}, Win Rate: {win_rate}%. "
            f"Activo en pantalla: {bot_state.get('selected_symbol')} | "
            f"Lectura Red Neuronal MLP+RF: patrón {neural_snapshot.get('pattern')}, "
            f"confianza híbrida {round(neural_snapshot.get('hybrid_confidence', 0)*100, 1)}%, "
            f"RSI {neural_snapshot.get('rsi')}, tendencia {neural_snapshot.get('trend_label')}."
        )

        if settings.GEMINI_API_KEY:
            url = f"https://generativelanguage.googleapis.com/v1beta/models/{settings.GEMINI_MODEL}:generateContent?key={settings.GEMINI_API_KEY}"
            contents = []
            for h in history[-6:]:
                role = "user" if h.get("role") == "user" else "model"
                contents.append({"role": role, "parts": [{"text": h.get("content", "")}]})
            contents.append({
                "role": "user",
                "parts": [{"text": f"[CONTEXTO EN VIVO DEL SISTEMA]\n{context_block}\n\n[MENSAJE DEL USUARIO]\n{user_message}"}],
            })
            payload = {
                "systemInstruction": {"parts": [{"text": self.SYSTEM_PERSONA}]},
                "contents": contents,
                "generationConfig": {"temperature": 0.78, "maxOutputTokens": 650},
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
                                "engine": f"Remy Neural Core ({settings.GEMINI_MODEL} + MLP/RF)",
                                "neural_confidence": neural_snapshot.get("hybrid_confidence", 0.7),
                            }
            except Exception:
                pass

        msg_low = user_message.lower()
        sym = bot_state.get("selected_symbol", "AAPL")
        conf_pct = round(neural_snapshot.get("hybrid_confidence", 0.68) * 100, 1)

        if any(w in msg_low for w in ["pausa", "detenido", "no opera", "por que", "porque", "arranca"]):
            if bot_state.get("is_running"):
                text = (
                    f"Ahora mismo estoy activo y escaneando el mercado cada 15 segundos sobre {sym} "
                    f"(confianza neuronal actual: {conf_pct}%). En cuanto una señal supere tu umbral mínimo de "
                    f"{round(float(bot_state.get('min_ml_confidence', 0.58))*100)}% y tengas al menos una cuenta marcada como activa, "
                    "disparo la orden automáticamente con su Stop Loss y Take Profit."
                )
            else:
                text = (
                    f"Estoy en pausa por seguridad: {bot_state.get('pause_reason')}. "
                    "Por diseño, cuando registras una cuenta nueva la dejo protegida en espera para que nunca arriesgue saldo sin tu permiso. "
                    "Solo tienes que tocar el botón verde 'Operar Bot Ahora' en el panel principal (o activar tu cuenta en Cuentas) y empiezo a evaluar entradas en tiempo real."
                )
        elif any(w in msg_low for w in ["grafico", "gráfico", "vela", "mercado", "como ves", "cómo ves"]):
            text = (
                f"Estoy mirando la estructura de {sym} en tiempo real: precio en ${neural_snapshot.get('last_price')}, "
                f"tendencia {neural_snapshot.get('trend_label')} con un RSI de {neural_snapshot.get('rsi')}. "
                f"Mi red neuronal detecta {neural_snapshot.get('pattern')} con una probabilidad de acierto estimada del {conf_pct}%. "
                "Si abres el panel de Gráficos verás las velas en vivo junto con las líneas proyectadas de entrada, Stop Loss y Take Profit."
            )
        elif any(w in msg_low for w in ["cuenta", "balance", "saldo", "dinero", "info", "trading"]):
            text = (
                f"Tienes {len(accounts)} cuenta(s) conectada(s) con un balance consolidado de ${total_balance} USD. "
                "En el panel de Info Trading te desgloso cuatro cosas clave sin tecnicismos raros: "
                "1) Balance vs. Equidad (tu dinero real frente al valor flotante), "
                "2) Win Rate y Factor de Beneficio (qué porcentaje de operaciones ganamos), "
                "3) Drawdown y 4) Probabilidad Neuronal MLP+RF de la siguiente oportunidad."
            )
        else:
            text = (
                f"¡Hola! Soy Remy, tu copiloto neuronal. Ahora mismo veo {len(accounts)} cuenta(s) registradas "
                f"(balance total ${total_balance} USD) y el motor está {'OPERANDO' if bot_state.get('is_running') else 'EN PAUSA'}. "
                f"Sobre {sym}, mi modelo híbrido MLP + RandomForest marca {conf_pct}% de confianza ({neural_snapshot.get('pattern')}). "
                "Pregúntame lo que quieras: cómo interpretar tus métricas, cuándo subir el riesgo o por qué tomé una señal."
            )

        return {
            "reply": text,
            "engine": "Remy Neural Core (MLP + RandomForest Local)",
            "neural_confidence": neural_snapshot.get("hybrid_confidence", 0.68),
        }


remy_chat = RemyNeuralChat()
