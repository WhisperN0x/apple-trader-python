import math
from datetime import datetime, timezone
from typing import Any, Dict, List, Optional, Tuple
import numpy as np
from sklearn.ensemble import RandomForestClassifier
from sklearn.neural_network import MLPClassifier
from sklearn.preprocessing import StandardScaler
from app.config.database import get_db, memory_promotions, memory_trades
from app.config.settings import (
    LIVE_MIN_PAPER_SAMPLES,
    LIVE_MIN_PROFIT_FACTOR,
    TIME_DECAY_HALF_LIFE_DAYS,
)

_RF_MODEL: Optional[RandomForestClassifier] = None
_MLP_MODEL: Optional[MLPClassifier] = None
_SCALER: Optional[StandardScaler] = None
_PROMOTED_MAP: Dict[str, Dict[str, Any]] = {}
_LAST_TRAINING_SUMMARY: Dict[str, Any] = {
    "trained_at": None,
    "samples_used": 0,
    "paper_samples": 0,
    "live_samples": 0,
    "promoted_count": 0,
    "drift_paused_count": 0,
    "model_type": "RandomForest + MLP Neural Network (Bootstrap)",
    "promotions": [],
}


def _bootstrap_models() -> Tuple[RandomForestClassifier, MLPClassifier, StandardScaler]:
    global _RF_MODEL, _MLP_MODEL, _SCALER
    if _RF_MODEL is not None and _MLP_MODEL is not None and _SCALER is not None:
        return _RF_MODEL, _MLP_MODEL, _SCALER

    rng = np.random.default_rng(123)
    x_train = rng.normal(
        loc=[0.0, 0.006, 50.0, 0.65, 0.0, 0.004],
        scale=[0.015, 0.003, 15.0, 0.22, 0.7, 0.002],
        size=(300, 6),
    )
    y_train = (((x_train[:, 0] > 0.001) & (x_train[:, 3] >= 0.58)) | (x_train[:, 2] < 34)).astype(int)

    scaler = StandardScaler()
    x_scaled = scaler.fit_transform(x_train)

    rf = RandomForestClassifier(n_estimators=80, max_depth=8, random_state=42)
    rf.fit(x_train, y_train)

    mlp = MLPClassifier(hidden_layer_sizes=(24, 12), max_iter=300, random_state=42)
    mlp.fit(x_scaled, y_train)

    _RF_MODEL, _MLP_MODEL, _SCALER = rf, mlp, scaler
    return rf, mlp, scaler


def predict_ensemble_probability(
    momentum: float,
    volatility: float,
    rsi_proxy: float,
    structure_score: float,
    hour_utc: int,
    spread_ratio: float,
) -> Dict[str, float]:
    rf, mlp, scaler = _bootstrap_models()
    hour_sin = math.sin(2.0 * math.pi * (hour_utc / 24.0))
    feats = np.array([[momentum, volatility, rsi_proxy, structure_score, hour_sin, spread_ratio]], dtype=float)

    rf_prob = float(rf.predict_proba(feats)[0][1]) * 100.0
    mlp_prob = float(mlp.predict_proba(scaler.transform(feats))[0][1]) * 100.0
    ensemble = 0.55 * rf_prob + 0.45 * mlp_prob

    return {
        "rf_probability": round(float(np.clip(rf_prob, 25.0, 96.0)), 1),
        "mlp_probability": round(float(np.clip(mlp_prob, 25.0, 96.0)), 1),
        "ml_probability": round(float(np.clip(ensemble, 30.0, 95.0)), 1),
    }


def compute_realistic_net_pnl(trade: Dict[str, Any]) -> float:
    raw_pnl = float(trade.get("pnl_usd", 0.0) or 0.0)
    amount = float(trade.get("amount_usd", 10.0) or 10.0)
    env = (trade.get("environment") or "PAPER").upper()
    if env == "PAPER":
        slippage_fee = round(amount * 0.0012, 4)
        return raw_pnl - slippage_fee
    return raw_pnl


def simulate_paper_outcome(
    ml_probability: float,
    rr_ratio: float,
    amount_usd: float,
    exploration_mode: bool = False,
) -> Dict[str, Any]:
    rng = np.random.default_rng()
    win_prob = np.clip((ml_probability / 100.0) * (0.88 if exploration_mode else 0.96), 0.25, 0.85)
    is_win = bool(rng.random() < win_prob)
    risk_usd = round(max(1.0, amount_usd * 0.10), 2)
    gross_pnl = round(risk_usd * rr_ratio, 2) if is_win else -risk_usd
    net_pnl = round(gross_pnl - (amount_usd * 0.0012), 2)
    mae_usd = round(float(rng.uniform(0.15, 0.85)) * risk_usd, 2)
    return {
        "outcome": "WIN" if net_pnl > 0 else "LOSS",
        "gross_pnl_usd": gross_pnl,
        "pnl_usd": net_pnl,
        "mae_usd": mae_usd,
    }


async def _fetch_all_labeled_trades() -> List[Dict[str, Any]]:
    db = get_db()
    if db is not None:
        docs: List[Dict[str, Any]] = []
        async for doc in db.trades.find().sort("created_at", 1).limit(2000):
            docs.append(doc)
        return docs
    return list(memory_trades)


async def retrain_from_paper_and_live() -> Dict[str, Any]:
    global _RF_MODEL, _MLP_MODEL, _SCALER, _PROMOTED_MAP, _LAST_TRAINING_SUMMARY
    now = datetime.now(timezone.utc)
    trades = await _fetch_all_labeled_trades()

    closed = [t for t in trades if t.get("outcome") in ("WIN", "LOSS") or float(t.get("pnl_usd", 0.0) or 0.0) != 0.0]
    paper_count = sum(1 for t in closed if (t.get("environment") or "PAPER").upper() == "PAPER")
    live_count = sum(1 for t in closed if (t.get("environment") or "PAPER").upper() == "LIVE")

    x_rows: List[List[float]] = []
    y_rows: List[int] = []
    weights: List[float] = []

    for t in closed:
        net_pnl = compute_realistic_net_pnl(t)
        label = 1 if net_pnl > 0 else 0
        dt = t.get("created_at")
        if isinstance(dt, datetime):
            dt_aware = dt if dt.tzinfo else dt.replace(tzinfo=timezone.utc)
            age_days = max(0.0, (now - dt_aware).total_seconds() / 86400.0)
        else:
            age_days = 1.0

        decay_weight = math.pow(0.5, age_days / max(1.0, TIME_DECAY_HALF_LIFE_DAYS))
        env_mult = 1.25 if (t.get("environment") or "").upper() == "LIVE" else 1.0
        hour_utc = int(t.get("hour_utc", 14))
        hour_sin = math.sin(2.0 * math.pi * (hour_utc / 24.0))

        x_rows.append([
            float(t.get("momentum", 0.001)),
            float(t.get("volatility", 0.006)),
            float(t.get("rsi_proxy", 52.0)),
            float(t.get("structure_score", 0.7)),
            hour_sin,
            float(t.get("spread_ratio", 0.003)),
        ])
        y_rows.append(label)
        weights.append(decay_weight * env_mult)

    if len(x_rows) >= 12 and len(set(y_rows)) == 2:
        x_arr = np.array(x_rows, dtype=float)
        y_arr = np.array(y_rows, dtype=int)
        w_arr = np.array(weights, dtype=float)

        scaler = StandardScaler()
        x_scaled = scaler.fit_transform(x_arr)

        rf = RandomForestClassifier(n_estimators=100, max_depth=8, random_state=42)
        rf.fit(x_arr, y_arr, sample_weight=w_arr)

        mlp = MLPClassifier(hidden_layer_sizes=(32, 16), max_iter=400, random_state=42)
        mlp.fit(x_scaled, y_arr)

        _RF_MODEL, _MLP_MODEL, _SCALER = rf, mlp, scaler
        model_label = "RandomForest + MLP Neural Network (Entrenado con PAPER+LIVE)"
    else:
        _bootstrap_models()
        model_label = "RandomForest + MLP Neural Network (Bootstrap + Validacion Estadistica)"

    buckets: Dict[str, List[Dict[str, Any]]] = {}
    for t in closed:
        if (t.get("environment") or "PAPER").upper() != "PAPER":
            continue
        sym = str(t.get("symbol", "UNKNOWN"))
        pat = str(t.get("pattern", "SMC_SETUP"))
        key = f"{sym}::{pat}"
        buckets.setdefault(key, []).append(t)

    promoted_list: List[Dict[str, Any]] = []
    new_promoted_map: Dict[str, Dict[str, Any]] = {}

    for key, items in buckets.items():
        sym, pat = key.split("::", 1)
        pnls = [compute_realistic_net_pnl(x) for x in items]
        wins = [p for p in pnls if p > 0]
        losses = [abs(p) for p in pnls if p < 0]
        total = len(pnls)
        win_rate = round((len(wins) / total) * 100.0, 1) if total else 0.0
        gross_win = sum(wins)
        gross_loss = sum(losses)
        profit_factor = round(gross_win / gross_loss, 2) if gross_loss > 0 else (3.0 if gross_win > 0 else 0.0)
        expectancy = round(sum(pnls) / total, 3) if total else 0.0

        recent_15 = pnls[-15:]
        recent_wr = (sum(1 for p in recent_15 if p > 0) / len(recent_15) * 100.0) if recent_15 else 0.0
        drift_alert = len(recent_15) >= 10 and recent_wr < 40.0

        rr_scores: Dict[float, float] = {}
        for item, p in zip(items, pnls):
            rr = float(item.get("rr_ratio", 2.0) or 2.0)
            rr_scores[rr] = rr_scores.get(rr, 0.0) + p
        best_rr = max(rr_scores.items(), key=lambda kv: kv[1])[0] if rr_scores else 2.0

        hour_pnl: Dict[int, float] = {}
        for item, p in zip(items, pnls):
            hr = int(item.get("hour_utc", 14))
            hour_pnl[hr] = hour_pnl.get(hr, 0.0) + p
        allowed_hours = sorted([h for h, val in hour_pnl.items() if val > 0])

        promoted = (
            total >= LIVE_MIN_PAPER_SAMPLES
            and profit_factor >= LIVE_MIN_PROFIT_FACTOR
            and expectancy > 0
            and not drift_alert
        )

        record = {
            "key": key,
            "symbol": sym,
            "pattern": pat,
            "paper_samples": total,
            "win_rate_pct": win_rate,
            "recent_15_win_rate_pct": round(recent_wr, 1),
            "profit_factor": profit_factor,
            "expectancy_usd": expectancy,
            "best_rr_ratio": best_rr,
            "allowed_hours_utc": allowed_hours,
            "drift_paused": drift_alert,
            "promoted_to_live": promoted,
            "updated_at": now.isoformat(),
        }
        promoted_list.append(record)
        new_promoted_map[key] = record

    _PROMOTED_MAP = new_promoted_map
    db = get_db()
    if db is not None:
        await db.promotions.delete_many({})
        if promoted_list:
            await db.promotions.insert_many([{**r} for r in promoted_list])
    else:
        memory_promotions[:] = promoted_list

    _LAST_TRAINING_SUMMARY = {
        "trained_at": now.isoformat(),
        "samples_used": len(x_rows),
        "paper_samples": paper_count,
        "live_samples": live_count,
        "promoted_count": sum(1 for p in promoted_list if p["promoted_to_live"]),
        "drift_paused_count": sum(1 for p in promoted_list if p["drift_paused"]),
        "model_type": model_label,
        "promotions": promoted_list,
    }
    return _LAST_TRAINING_SUMMARY


def check_live_promotion_gate(symbol: str, pattern: str, hour_utc: int, strict_gate: bool = True) -> Dict[str, Any]:
    if not strict_gate:
        return {"allowed": True, "reason": "Filtro estricto desactivado en cuenta LIVE.", "best_rr_ratio": 2.0}

    key = f"{symbol}::{pattern}"
    rec = _PROMOTED_MAP.get(key)
    if not rec:
        return {
            "allowed": False,
            "reason": f"Bloqueado en LIVE: {symbol} ({pattern}) aún no tiene historial suficiente validado en PAPER ({LIVE_MIN_PAPER_SAMPLES} muestras requeridas).",
            "best_rr_ratio": 2.0,
        }
    if rec.get("drift_paused"):
        return {
            "allowed": False,
            "reason": f"Pausado en LIVE por Concept Drift: precisión reciente en PAPER cayó a {rec.get('recent_15_win_rate_pct')}%.",
            "best_rr_ratio": rec.get("best_rr_ratio", 2.0),
        }
    if not rec.get("promoted_to_live"):
        return {
            "allowed": False,
            "reason": f"No promovido a LIVE: Profit Factor={rec.get('profit_factor')} (mín {LIVE_MIN_PROFIT_FACTOR}) o muestras={rec.get('paper_samples')}/{LIVE_MIN_PAPER_SAMPLES}.",
            "best_rr_ratio": rec.get("best_rr_ratio", 2.0),
        }
    allowed_hours = rec.get("allowed_hours_utc") or []
    if allowed_hours and hour_utc not in allowed_hours:
        return {
            "allowed": False,
            "reason": f"Horario {hour_utc}:00 UTC fuera de la lista blanca rentable aprendida en PAPER {allowed_hours}.",
            "best_rr_ratio": rec.get("best_rr_ratio", 2.0),
        }
    return {
        "allowed": True,
        "reason": f"Aprobado por Puente PAPER->LIVE (PF={rec.get('profit_factor')}, WR={rec.get('win_rate_pct')}%, R:B={rec.get('best_rr_ratio')}).",
        "best_rr_ratio": rec.get("best_rr_ratio", 2.0),
    }


def get_training_summary() -> Dict[str, Any]:
    return _LAST_TRAINING_SUMMARY
