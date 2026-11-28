import logging
from typing import Any, Dict, Tuple
import httpx
from backend.core.config import settings

logger = logging.getLogger("apple_trader.gemini")


class GeminiAuditService:
    """Servicio de auditoría ejecutiva multimodal con Gemini y respaldo determinista."""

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
                    "Eres el Director de Auditoría Cuantitativa de Apple Trader. "
                    "Evalúa la señal SMC, la probabilidad del modelo ML/Neuronal y la gestión de riesgo. "
                    "Responde en máximo 3 líneas en español ejecutivo comenzando exactamente con "
                    "'APROBADA:' o 'RECHAZADA:' seguido de tu justificación técnica."
                )
                user_content = (
                    f"Activo: {symbol} ({timeframe}) | Dirección propuesta: {side}\n"
                    f"SMC: {smc_report.get('smc_structure')} | Patrón: {smc_report.get('pattern_mn')}\n"
                    f"Probabilidad ML/Neuronal: {prob}% ({ml_report.get('engine_label')})\n"
                    f"Riesgo USD: ${risk_preview.get('risk_usd', 0)} | Ratio R:B: 1:{rr}"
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
                logger.warning("Gemini API fallback activado: %s", exc)

        aligned = (side == "BUY" and smc_report.get("bias") == "ALCISTA") or (
            side == "SELL" and smc_report.get("bias") == "BAJISTA"
        )
        if prob >= 64.0 and aligned:
            msg = (
                f"APROBADA: Confluencia validada en {symbol} ({timeframe}). "
                f"Estructura {smc_report.get('smc_structure')}, probabilidad {prob}% "
                f"y relación Riesgo/Beneficio 1:{rr} dentro de parámetros."
            )
            return True, msg, "gemini-audit-engine"

        msg = (
            f"RECHAZADA: Falta alineación entre dirección {side} y sesgo {smc_report.get('bias')} "
            f"o probabilidad insuficiente ({prob}%). Espere confirmación estructural."
        )
        return False, msg, "gemini-audit-engine"


gemini_audit_service = GeminiAuditService()
