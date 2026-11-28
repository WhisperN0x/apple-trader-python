import hashlib
from typing import Any, Dict, List, Tuple
import httpx
import numpy as np
import pandas as pd
from sklearn.linear_model import Ridge
from backend.core.config import settings
from backend.core.domain import (
    LOL_RANK_LADDER,
    LOSS_TERROR_TITLES,
    WIN_TERROR_TITLES,
    LolRankTier,
)


class RankAndTerrorEngine:
    """Calcula rangos estilo LoL, insignias NFT de terror y títulos temáticos por trade."""

    @staticmethod
    def resolve_lol_tier(lp: int) -> Dict[str, Any]:
        clamped_lp = max(0, int(lp))
        selected: LolRankTier = LOL_RANK_LADDER[0]
        for tier in LOL_RANK_LADDER:
            if clamped_lp >= tier.min_lp and (tier.max_lp is None or clamped_lp <= tier.max_lp):
                selected = tier
                break
        next_tier = None
        idx = LOL_RANK_LADDER.index(selected)
        if idx + 1 < len(LOL_RANK_LADDER):
            next_tier = LOL_RANK_LADDER[idx + 1]

        progress_pct = 100
        lp_to_next = 0
        if next_tier is not None:
            span = max(1, next_tier.min_lp - selected.min_lp)
            progress_pct = max(0, min(100, int(((clamped_lp - selected.min_lp) / span) * 100)))
            lp_to_next = max(0, next_tier.min_lp - clamped_lp)

        return {
            "name": selected.name,
            "division_label": selected.division_label,
            "badge_color": selected.badge_color,
            "lp": clamped_lp,
            "next_tier_name": next_tier.name if next_tier else "Máximo Nivel",
            "lp_to_next": lp_to_next,
            "progress_pct": progress_pct,
        }

    @staticmethod
    def assign_trade_identity(trade_id: str, pnl_usd: float, respected_sl: bool) -> Dict[str, str]:
        digest = int(hashlib.md5(trade_id.encode("utf-8")).hexdigest(), 16)
        is_win = pnl_usd >= 0
        titles = WIN_TERROR_TITLES if is_win else LOSS_TERROR_TITLES
        roast_title = titles[digest % len(titles)]

        if is_win and respected_sl:
            nft_code = "NFT-TERROR-09"
            nft_name = "Cosechador de Velas"
            visual_motif = "Guadaña de Cristal Líquido y Brillo Carmesí"
        elif is_win:
            nft_code = "NFT-TERROR-06"
            nft_name = "Espectro del Rebote"
            visual_motif = "Sombra Ácida con Núcleo Eléctrico"
        elif not respected_sl:
            nft_code = "NFT-TERROR-02"
            nft_name = "Payaso del Abismo"
            visual_motif = "Máscara Agrietada y Chispa de Alerta"
        else:
            nft_code = "NFT-TERROR-04"
            nft_name = "Gárgola del Retroceso"
            visual_motif = "Silueta Gótica en Niebla Oscura"

        return {
            "roast_title": roast_title,
            "terror_nft_code": nft_code,
            "terror_nft_name": nft_name,
            "visual_motif": visual_motif,
        }


class MLSignalAndNotificationService:
    """Evaluación ML con pandas/numpy/scikit-learn para señales, Stop Loss, LP y alertas."""

    @staticmethod
    def score_asset(symbol: str, prices: List[float]) -> Dict[str, Any]:
        if len(prices) < 4:
            return {"confidence": 0.62, "bias": "NEUTRAL", "suggested_sl_pct": settings.default_sl_percent}

        df = pd.DataFrame({"price": prices})
        df["ret"] = df["price"].pct_change().fillna(0.0)
        rolling_vol = float(df["ret"].rolling(window=5, min_periods=1).std().iloc[-1] * 100.0)

        x_idx = np.arange(len(df)).reshape(-1, 1)
        y_vals = df["price"].to_numpy(dtype=float)
        model = Ridge(alpha=1.0)
        model.fit(x_idx, y_vals)
        slope = float(model.coef_[0])

        pct_change = ((y_vals[-1] - y_vals[0]) / max(0.0001, y_vals[0])) * 100.0
        confidence = round(min(0.96, max(0.54, 0.66 + abs(pct_change) * 0.08)), 2)
        bias = "ALCISTA" if (slope >= 0 and pct_change >= -0.25) else "BAJISTA"
        suggested_sl_pct = round(
            max(0.6, min(3.5, settings.default_sl_percent + rolling_vol * 0.65)), 2
        )
        return {
            "confidence": confidence,
            "bias": bias,
            "pct_change": round(pct_change, 2),
            "suggested_sl_pct": suggested_sl_pct,
        }

    @staticmethod
    def compute_lp_delta(pnl_usd: float, respected_sl: bool) -> int:
        if pnl_usd >= 0:
            base_gain = max(12, min(65, int(abs(pnl_usd) * 0.25) + 15))
            return base_gain + (5 if respected_sl else 0)
        penalty = max(10, min(55, int(abs(pnl_usd) * 0.22) + 12))
        return -penalty


class GeminiAssistantService:
    """Genera notificaciones ligeras y respuestas profesionales multimodales con Gemini."""

    def __init__(self) -> None:
        self._api_key = settings.gemini_api_key
        self._model = settings.gemini_model

    def craft_light_notification(self, event_type: str, summary: str, tag: str = "ML+IA") -> Dict[str, str]:
        return {
            "tag": tag,
            "event_type": event_type,
            "message": summary[:135],
        }

    async def ask_professional(
        self,
        prompt: str,
        context_payload: Dict[str, Any],
        attachment_meta: Dict[str, Any] | None = None,
    ) -> Tuple[str, str]:
        if self._api_key:
            try:
                system_instruction = (
                    "Eres el asistente profesional de trading de Apple Trader. "
                    "Responde con claridad ejecutiva, precisión y tono profesional (nunca coloquial). "
                    "Analiza el contexto de activos, posiciones, Stop Loss, ML y rankings LoL."
                )
                user_content = (
                    f"Consulta del usuario: {prompt}
"
                    f"Adjunto: {attachment_meta or 'Ninguno'}
"
                    f"Contexto actual: {context_payload}"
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
            except Exception:
                pass

        active_count = len(context_payload.get("assets", []))
        trade_count = len(context_payload.get("trades", []))
        tier_info = context_payload.get("rank", {})
        attachment_note = (
            f" Se registró el adjunto '{attachment_meta.get('name')}' ({attachment_meta.get('kind')})."
            if attachment_meta
            else ""
        )
        reply = (
            f"Análisis ejecutivo aplicado a su consulta: '{prompt}'.{attachment_note} "
            f"Actualmente mantiene {active_count} activo(s) monitoreado(s) y {trade_count} operación(es) "
            f"registrada(s) en el ranking (Rango actual: {tier_info.get('name', 'Hierro / Basura')} con "
            f"{tier_info.get('lp', 0)} LP). Verifique siempre que el Stop Loss proteja el capital "
            f"antes de habilitar la ejecución autónoma del activo."
        )
        return reply, "gemini-structured-engine"
