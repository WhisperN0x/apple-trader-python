import logging
from typing import Any, Dict, Tuple
import httpx
from backend.core.config import settings

logger = logging.getLogger("apple_trader.gemini")


class GeminiAuditService:
    """Comité de auditoría ejecutiva y chat contextual con Gemini."""

    def __init__(self) -> None:
        self._api_key = settings.gemini_api_key
        self._model = settings.gemini_model

    async def audit_trade_signal(
        self,
        symbol: str,
        timeframe: str,
        side: str,
        smc_report: Dict[str, Any],
        ml_report: Dict[str, Any],
        risk_preview: Dict[str, Any],
    ) -> Tuple[bool, str, str]:
        prob = float(ml_report.get("probability_pct", 0.0))
        rr = risk_preview.get("rr_ratio") or smc_report.get("rr_ratio") or 2.0

        if self._api_key:
            try:
                system_instruction = (
                    "Eres el Director de Auditoría Cuantitativa de Apple Trader (Banca Privada Suiza). "
                    "Evalúa la señal SMC, la probabilidad ML/Neuronal y la gestión de riesgo. "
                    "Responde en máximo 3 líneas comenzando con 'APROBADA:' o 'RECHAZADA:'."
                )
                user_content = (
                    f"Activo: {symbol} ({timeframe}) | Lado: {side}\n"
                    f"SMC: {smc_report.get('smc_structure')} | Patrón: {smc_report.get('pattern_mn')}\n"
                    f"Probabilidad ML: {prob}% | Ratio R:B: 1:{rr}"
                )
                url = (
                    f"https://generativelanguage.googleapis.com/v1beta/models/"
                    f"{self._model}:generateContent?key={self._api_key}"
                )
                payload = {
                    "system_instruction": {"parts": [{"text": system_instruction}]},
                    "contents": [{"parts": [{"text": user_content}]}],
                }
                async with httpx.AsyncClient(timeout=14.0) as client:
                    resp = await client.post(url, json=payload)
                    if resp.status_code == 200:
                        data = resp.json()
                        candidates = data.get("candidates", [])
                        if candidates:
                            parts = candidates[0].get("content", {}).get("parts", [])
                            text = "".join(p.get("text", "") for p in parts).strip()
                            if text:
                                approved = not text.upper().startswith("RECHAZADA")
                                return approved, text, "gemini-live"
            except Exception as exc:
                logger.warning("Fallback auditoría Gemini: %s", exc)

        aligned = (side == "BUY" and smc_report.get("bias") == "ALCISTA") or (
            side == "SELL" and smc_report.get("bias") == "BAJISTA"
        )
        if prob >= 64.0 and aligned:
            msg = (
                f"APROBADA: Confluencia validada en {symbol} ({timeframe}). "
                f"Estructura {smc_report.get('smc_structure')}, probabilidad {prob}% y Ratio 1:{rr}."
            )
            return True, msg, "gemini-audit-engine"

        msg = (
            f"RECHAZADA: Falta alineación entre {side} y sesgo {smc_report.get('bias')} "
            f"o probabilidad insuficiente ({prob}%)."
        )
        return False, msg, "gemini-audit-engine"

    async def chat_executive(
        self,
        message: str,
        context_summary: Dict[str, Any],
        attachment_meta: Dict[str, Any] | None = None,
    ) -> Tuple[str, str]:
        if self._api_key:
            try:
                system_instruction = (
                    "Eres el Asesor Cuantitativo Senior de Apple Trader. "
                    "Responde en español con tono ejecutivo, claro y directo (sin emojis). "
                    "Usa el contexto real de cuentas, balance, operaciones abiertas, rango LoL y reglas del bot."
                )
                user_content = (
                    f"Consulta: {message}\n"
                    f"Adjunto: {attachment_meta or 'Ninguno'}\n"
                    f"Contexto del portafolio: {context_summary}"
                )
                url = (
                    f"https://generativelanguage.googleapis.com/v1beta/models/"
                    f"{self._model}:generateContent?key={self._api_key}"
                )
                payload = {
                    "system_instruction": {"parts": [{"text": system_instruction}]},
                    "contents": [{"parts": [{"text": user_content}]}],
                }
                async with httpx.AsyncClient(timeout=15.0) as client:
                    resp = await client.post(url, json=payload)
                    if resp.status_code == 200:
                        data = resp.json()
                        candidates = data.get("candidates", [])
                        if candidates:
                            parts = candidates[0].get("content", {}).get("parts", [])
                            text = "".join(p.get("text", "") for p in parts).strip()
                            if text:
                                return text, "gemini-live"
            except Exception as exc:
                logger.warning("Fallback chat Gemini: %s", exc)

        acc_count = context_summary.get("accounts_count", 0)
        open_count = context_summary.get("open_trades_count", 0)
        equity = context_summary.get("total_equity", 0.0)
        rank_name = context_summary.get("rank_tier", "Oro II")
        reply = (
            f"Auditoría de Portafolio: Tienes {acc_count} cuenta(s) consolidadas con patrimonio total de "
            f"${equity:,.2f} USD y {open_count} operación(es) abierta(s) supervisadas bajo Piloto Automático Total. "
            f"Tu liga actual es {rank_name}. Recuerda que las acciones estadounidenses (NYSE/NASDAQ) permanecen en pausa "
            f"durante fines de semana hasta la apertura de sesión, mientras los pares Cripto operan 24/7."
        )
        return reply, "gemini-executive-engine"


gemini_audit_service = GeminiAuditService()
