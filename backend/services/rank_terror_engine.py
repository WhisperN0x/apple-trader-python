import hashlib
from typing import Any, Dict, List

LOL_RANK_LADDER: List[Dict[str, Any]] = [
    {"name": "Hierro IV", "min_lp": 0, "max_lp": 99, "metal": "Obsidiana"},
    {"name": "Bronce II", "min_lp": 100, "max_lp": 249, "metal": "Bronce Cepillado"},
    {"name": "Plata I", "min_lp": 250, "max_lp": 449, "metal": "Plata Helvética"},
    {"name": "Oro II", "min_lp": 450, "max_lp": 699, "metal": "Oro 24K"},
    {"name": "Platino I", "min_lp": 700, "max_lp": 999, "metal": "Platino Suizo"},
    {"name": "Diamante", "min_lp": 1000, "max_lp": 1499, "metal": "Diamante"},
    {"name": "Challenger", "min_lp": 1500, "max_lp": None, "metal": "Sello Soberano"},
]

WIN_TERROR_TITLES = [
    "Cosechador de Liquidez Institucional",
    "Ejecución Quirúrgica en Bloque de Órdenes",
    "Arquitecto de Tendencia Confirmada",
    "Dominio Absoluto del Riesgo",
]

LOSS_TERROR_TITLES = [
    "Retroceso Controlado bajo Stop Loss",
    "Barrido de Liquidez Absorbiendo Volatilidad",
    "Exposición Sobredimensionada sin Confirmación",
    "Entrada Prematura contra Estructura Mayor",
]


class RankAndTerrorEngine:
    """Calcula liga estilo LoL, Rango Global por operación (S+, A, B, C) y sello NFT suizo."""

    @staticmethod
    def resolve_lol_tier(lp: int) -> Dict[str, Any]:
        clamped = max(0, int(lp))
        selected = LOL_RANK_LADDER[0]
        idx = 0
        for i, tier in enumerate(LOL_RANK_LADDER):
            if clamped >= tier["min_lp"] and (tier["max_lp"] is None or clamped <= tier["max_lp"]):
                selected = tier
                idx = i
                break

        next_tier = LOL_RANK_LADDER[idx + 1] if idx + 1 < len(LOL_RANK_LADDER) else None
        if next_tier:
            span = max(1, next_tier["min_lp"] - selected["min_lp"])
            progress_pct = max(0, min(100, int(((clamped - selected["min_lp"]) / span) * 100)))
            lp_in_division = clamped - selected["min_lp"]
            lp_to_next = max(0, next_tier["min_lp"] - clamped)
        else:
            progress_pct = 100
            lp_in_division = clamped - selected["min_lp"]
            lp_to_next = 0

        return {
            "tier_name": selected["name"],
            "metal_finish": selected["metal"],
            "total_lp": clamped,
            "division_lp": lp_in_division,
            "next_tier_name": next_tier["name"] if next_tier else "Máximo Rango",
            "lp_to_next": lp_to_next,
            "progress_pct": progress_pct,
        }

    @staticmethod
    def score_operation_global_rank(trade: Dict[str, Any]) -> Dict[str, Any]:
        trade_id = str(trade.get("trade_id") or trade.get("symbol") or "TRD-001")
        digest = int(hashlib.md5(trade_id.encode("utf-8")).hexdigest(), 16)

        has_sl = float(trade.get("stop_loss") or 0) > 0
        rr = float(trade.get("rr_ratio") or 1.8)
        ml_prob = float(trade.get("ml_probability_pct") or 70.0)
        pnl = float(trade.get("pnl_usd") or 0.0)
        status = str(trade.get("status") or "OPEN").upper()

        score = 50
        if has_sl:
            score += 18
        if rr >= 2.2:
            score += 12
        elif rr >= 1.5:
            score += 7
        if ml_prob >= 78.0:
            score += 12
        elif ml_prob >= 70.0:
            score += 7

        if status == "WIN" or pnl > 0:
            score += 8
        elif status == "LOSS" and not has_sl:
            score -= 22

        score = max(35, min(99, score))

        if score >= 90:
            grade = "S+"
            grade_label = "Institucional"
            nft_serial = "CH-NFT-09"
            nft_name = "Cosechador de Velas"
            lp_delta = 24 if status != "OPEN" else 12
        elif score >= 80:
            grade = "A"
            grade_label = "Ejecución Limpia"
            nft_serial = "CH-NFT-06"
            nft_name = "Espectro del Rebote"
            lp_delta = 16 if status != "OPEN" else 8
        elif score >= 68:
            grade = "B"
            grade_label = "Estándar"
            nft_serial = "CH-NFT-04"
            nft_name = "Gárgola del Retroceso"
            lp_delta = 6 if pnl >= 0 else -8
        else:
            grade = "C"
            grade_label = "Riesgo Elevado"
            nft_serial = "CH-NFT-02"
            nft_name = "Payaso del Abismo"
            lp_delta = -18

        titles = WIN_TERROR_TITLES if (status == "WIN" or pnl >= 0) else LOSS_TERROR_TITLES
        audit_note = titles[digest % len(titles)]

        return {
            "global_grade": grade,
            "global_label": grade_label,
            "global_score": score,
            "nft_serial": nft_serial,
            "nft_name": nft_name,
            "lp_delta": lp_delta,
            "audit_note": audit_note,
        }
