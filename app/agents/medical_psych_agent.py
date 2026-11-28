from datetime import datetime, timezone
from typing import Any, Dict, List, Optional
import numpy as np
import pandas as pd

from app.config.database import get_db, memory_psych_logs
from app.config.settings import (
    MAX_PSYCH_DISTRESS_SCORE,
    MED_PSYCH_GUARD_ENABLED,
    MIN_CLINICAL_TRIAGE_SCORE,
)


def diagnose_market_physiology(df: pd.DataFrame, symbol: str, side: str) -> Dict[str, Any]:
    closes = df["close"].astype(float)
    highs = df["high"].astype(float)
    lows = df["low"].astype(float)
    opens = df["open"].astype(float)
    vols = df["volume"].astype(float)

    tr = pd.concat([
        highs - lows,
        (highs - closes.shift(1)).abs(),
        (lows - closes.shift(1)).abs(),
    ], axis=1).max(axis=1)
    atr = float(tr.tail(14).mean())
    atr_baseline = float(tr.mean()) if float(tr.mean()) > 0 else max(atr, 1e-6)
    vol_ratio = atr / atr_baseline

    last_close = float(closes.iloc[-1])
    ema20 = float(df["ema20"].iloc[-1])
    vwap = float(df["vwap"].iloc[-1])
    dist_ema_atr = abs(last_close - ema20) / max(atr, 1e-6)

    recent_returns = closes.pct_change().dropna().tail(12)
    sign_flips = int((np.diff(np.sign(recent_returns)) != 0).sum()) if len(recent_returns) > 2 else 0

    if vol_ratio > 2.3 and sign_flips >= 7:
        cardiac_rhythm = "FIBRILACIÓN VENTRICULAR (Whipsaw Errático)"
        rhythm_penalty = 38.0
    elif vol_ratio > 1.85:
        cardiac_rhythm = "TAQUICARDIA AGUDA (Expansión Extrema)"
        rhythm_penalty = 20.0
    elif vol_ratio < 0.45:
        cardiac_rhythm = "BRADICARDIA / HIPOTERMIA (Sin Liquidez)"
        rhythm_penalty = 24.0
    else:
        cardiac_rhythm = "RITMO SINUSAL NORMAL (Saludable)"
        rhythm_penalty = 0.0

    recent_vol = float(vols.tail(5).mean())
    avg_vol = float(vols.mean()) if float(vols.mean()) > 0 else 1.0
    perfusion_ratio = recent_vol / avg_vol
    perfusion_bonus = 10.0 if perfusion_ratio >= 1.1 else (-12.0 if perfusion_ratio < 0.65 else 2.0)

    if dist_ema_atr > 2.4:
        inflammation_status = "HIPERTERMIA SEVERA (Sobreextendido)"
        fever_penalty = 25.0
    elif dist_ema_atr > 1.6:
        inflammation_status = "FEBRÍCULA (Estiramiento Moderado)"
        fever_penalty = 10.0
    else:
        inflammation_status = "NORMOTERMIA (Zona Óptima)"
        fever_penalty = 0.0

    trend_up = last_close >= ema20 and ema20 >= vwap * 0.999
    trend_down = last_close <= ema20 and ema20 <= vwap * 1.001
    aligned = (side.upper() == "BUY" and trend_up) or (side.upper() == "SELL" and trend_down)
    alignment_score = 14.0 if aligned else -8.0

    body_ratios = []
    for i in range(-3, 0):
        rng_bar = max(float(highs.iloc[i] - lows.iloc[i]), 1e-6)
        body_bar = abs(float(closes.iloc[i] - opens.iloc[i]))
        body_ratios.append(body_bar / rng_bar)
    tissue_integrity = float(np.mean(body_ratios))
    tissue_bonus = 8.0 if tissue_integrity >= 0.55 else (-8.0 if tissue_integrity < 0.28 else 0.0)

    clinical_score = float(np.clip(72.0 - rhythm_penalty - fever_penalty + perfusion_bonus + alignment_score + tissue_bonus, 0.0, 100.0))

    if clinical_score >= 75.0:
        triage_level = "VERDE · APTO PARA CIRUGÍA DE PRECISIÓN"
    elif clinical_score >= MIN_CLINICAL_TRIAGE_SCORE:
        triage_level = "AMARILLO · OBSERVACIÓN CON DOSIS REDUCIDA"
    else:
        triage_level = "ROJO · CONTRAINDICACIÓN CLÍNICA (NO OPERAR)"

    return {
        "symbol": symbol,
        "side": side.upper(),
        "clinical_score": round(clinical_score, 2),
        "triage_level": triage_level,
        "cardiac_rhythm": cardiac_rhythm,
        "inflammation_status": inflammation_status,
        "perfusion_ratio": round(perfusion_ratio, 2),
        "volatility_ratio": round(vol_ratio, 2),
        "dist_ema_atr": round(dist_ema_atr, 2),
        "tissue_integrity": round(tissue_integrity, 2),
        "atr": round(atr, 6),
        "approved": clinical_score >= MIN_CLINICAL_TRIAGE_SCORE,
    }


async def evaluate_trader_psychiatric_state(
    recent_trades: List[Dict[str, Any]],
    self_report: Optional[Dict[str, Any]] = None,
) -> Dict[str, Any]:
    distress = 12.0
    findings: List[str] = []

    now = datetime.now(timezone.utc)
    if recent_trades:
        consecutive_losses = 0
        for t in recent_trades[:8]:
            pnl = float(t.get("pnl_usd", 0.0))
            if pnl < 0:
                consecutive_losses += 1
            elif pnl > 0:
                break
        if consecutive_losses >= 3:
            distress += 28.0
            findings.append(f"Racha de {consecutive_losses} pérdidas consecutivas: alto riesgo de Revenge Trading.")
        elif consecutive_losses == 2:
            distress += 12.0
            findings.append("2 pérdidas seguidas: vigilar sesgo de recuperación inmediata.")

        if len(recent_trades) >= 2:
            last_t = recent_trades[0]
            prev_t = recent_trades[1]
            if float(prev_t.get("pnl_usd", 0.0)) < 0 and float(last_t.get("amount_usd", 0.0)) > float(prev_t.get("amount_usd", 1.0)) * 1.35:
                distress += 24.0
                findings.append("Escalada de tamaño tras pérdida detectada (patrón Martingala / impulsividad).")

        burst_count = 0
        for t in recent_trades[:15]:
            created = t.get("created_at")
            if isinstance(created, str):
                try:
                    created = datetime.fromisoformat(created.replace("Z", "+00:00"))
                except Exception:
                    created = None
            if isinstance(created, datetime):
                if created.tzinfo is None:
                    created = created.replace(tzinfo=timezone.utc)
                if (now - created).total_seconds() <= 1800:
                    burst_count += 1
        if burst_count >= 5:
            distress += 22.0
            findings.append(f"Hiperactividad operativa ({burst_count} órdenes en 30 min): posible sobreestimulación dopaminérgica.")

    if not self_report:
        db = get_db()
        if db is not None:
            latest = await db.psych_checkins.find_one(sort=[("created_at", -1)])
            if latest:
                self_report = latest
        elif memory_psych_logs:
            self_report = memory_psych_logs[0]

    if self_report:
        anxiety = float(self_report.get("anxiety_level", 2))
        fatigue = float(self_report.get("fatigue_level", 2))
        impulsivity = float(self_report.get("impulsivity_level", 2))
        sleep_hours = float(self_report.get("sleep_hours", 7.5))
        mood = str(self_report.get("mood", "SERENO")).upper()

        if sleep_hours < 5.5:
            distress += 18.0
            findings.append(f"Privación de sueño ({sleep_hours}h): deterioro ejecutivo y mayor tolerancia errónea al riesgo.")
        if anxiety >= 7:
            distress += (anxiety - 5) * 6.5
            findings.append(f"Ansiedad elevada ({anxiety}/10): riesgo de cierre prematuro o entrada por FOMO.")
        if fatigue >= 7:
            distress += (fatigue - 5) * 5.5
            findings.append(f"Fatiga cognitiva ({fatigue}/10): reducción de atención sostenida.")
        if impulsivity >= 7:
            distress += (impulsivity - 5) * 7.0
            findings.append(f"Impulsividad alta ({impulsivity}/10): activar fricción cognitiva obligatoria.")
        if mood in {"TILT", "ANSIOSO", "EUFORICO", "FRUSTRADO", "AGOTADO"}:
            distress += 15.0
            findings.append(f"Estado afectivo reportado: {mood}.")

    distress = float(np.clip(distress, 0.0, 100.0))

    if not findings:
        findings.append("Homeostasis emocional estable: claridad ejecutiva y disciplina normativa.")

    if not MED_PSYCH_GUARD_ENABLED:
        status = "BYPASS_DESACTIVADO"
        risk_multiplier = 1.0
        blocked = False
        protocol = "Guardia psiquiátrica desactivada por configuración."
    elif distress >= MAX_PSYCH_DISTRESS_SCORE:
        status = "BLOQUEO_TERAPÉUTICO_TILT"
        risk_multiplier = 0.0
        blocked = True
        protocol = "Pausa obligatoria de 30 min, respiración 4-7-8 y revisión sin pantallas antes de volver a operar."
    elif distress >= MAX_PSYCH_DISTRESS_SCORE * 0.72:
        status = "PRECAUCIÓN_DOSIS_REDUCIDA"
        risk_multiplier = 0.5
        blocked = False
        protocol = "Reducir tamaño de posición al 50% y exigir confluencia máxima SMC + Gemini."
    else:
        status = "ÓPTIMO_CLARIDAD_EJECUTIVA"
        risk_multiplier = 1.0
        blocked = False
        protocol = "Estado mental apto para ejecución normal dentro del plan."

    return {
        "enabled": MED_PSYCH_GUARD_ENABLED,
        "distress_score": round(distress, 2),
        "max_allowed_distress": MAX_PSYCH_DISTRESS_SCORE,
        "status": status,
        "risk_multiplier": risk_multiplier,
        "blocked": blocked,
        "findings": findings,
        "protocol": protocol,
    }


async def save_psych_checkin(payload: Dict[str, Any]) -> Dict[str, Any]:
    doc = {
        "mood": str(payload.get("mood", "SERENO")).upper(),
        "anxiety_level": float(payload.get("anxiety_level", 2)),
        "fatigue_level": float(payload.get("fatigue_level", 2)),
        "impulsivity_level": float(payload.get("impulsivity_level", 2)),
        "sleep_hours": float(payload.get("sleep_hours", 7.5)),
        "notes": str(payload.get("notes", "")).strip(),
        "created_at": datetime.now(timezone.utc),
    }
    db = get_db()
    if db is not None:
        res = await db.psych_checkins.insert_one({**doc})
        doc["_id"] = str(res.inserted_id)
    else:
        doc["_id"] = str(int(datetime.now(timezone.utc).timestamp() * 1000))
        memory_psych_logs.insert(0, doc)
    return {k: (v.isoformat() if isinstance(v, datetime) else v) for k, v in doc.items()}
