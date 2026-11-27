import base64
import math
import pickle
from datetime import datetime, timezone
from typing import Any, Dict, List, Optional, Tuple
import numpy as np
from sklearn.ensemble import ExtraTreesClassifier, GradientBoostingClassifier, RandomForestClassifier
from sklearn.feature_extraction import FeatureHasher
from sklearn.linear_model import LogisticRegression
from sklearn.neural_network import MLPClassifier
from sklearn.preprocessing import StandardScaler
from app.agents.polymathematical_engine import get_asset_elo, update_asset_elo
from app.agents.rl_actor_critic import get_rl_agent, get_rl_summary, save_rl_weights_to_db
from app.config.database import get_db, memory_neural_weights, memory_promotions, memory_trades
from app.config.settings import (
    LIVE_MIN_PAPER_SAMPLES,
    LIVE_MIN_PROFIT_FACTOR,
    TIME_DECAY_HALF_LIFE_DAYS,
)

_HASHER = FeatureHasher(n_features=32, input_type="dict")

CANDIDATE_TOPOLOGIES: List[Dict[str, Any]] = [
    {"id": "NN-COMPACT-2L", "layers": (32, 16), "activation": "relu", "alpha": 0.0005},
    {"id": "NN-DEEP-3L", "layers": (64, 32, 16), "activation": "relu", "alpha": 0.0003},
    {"id": "NN-WIDE-4L", "layers": (128, 64, 32, 16), "activation": "relu", "alpha": 0.0002},
    {"id": "NN-TANH-REGIME", "layers": (96, 48, 24), "activation": "tanh", "alpha": 0.0004},
]

_CHAMPION_TOPOLOGY_ID: str = "NN-DEEP-3L"
_ONLINE_MLP: Optional[MLPClassifier] = None
_CHAMPION_MLP: Optional[MLPClassifier] = None
_RF_GUARD: Optional[RandomForestClassifier] = None
_ET_TREE: Optional[ExtraTreesClassifier] = None
_GB_BOOST: Optional[GradientBoostingClassifier] = None
_META_CALIBRATOR: Optional[LogisticRegression] = None
_ONLINE_SCALER: Optional[StandardScaler] = None
_TOTAL_SYNAPTIC_UPDATES: int = 0
_KNOWN_SYMBOLS: set = set()
_KNOWN_PATTERNS: set = set()
_PROMOTED_MAP: Dict[str, Dict[str, Any]] = {}

_LAST_TRAINING_SUMMARY: Dict[str, Any] = {
    "trained_at": None,
    "samples_used": 0,
    "paper_samples": 0,
    "live_samples": 0,
    "total_synaptic_updates": 0,
    "champion_topology": "NN-DEEP-3L (64 -> 32 -> 16)",
    "champion_val_accuracy_pct": 0.0,
    "unique_symbols_learned": 0,
    "unique_patterns_learned": 0,
    "promoted_count": 0,
    "drift_paused_count": 0,
    "model_type": "Apple Trader v6.6 · Zero-Loss Persistence + Gemini Multimodal CIO + Meta-ML + Deep RL",
    "promotions": [],
    "rl_summary": {},
}


async def preload_promotions_from_db() -> int:
    """Restaura inmediatamente el mapa de promociones PAPER->LIVE desde MongoDB antes del primer tick."""
    global _PROMOTED_MAP
    db = get_db()
    restored: Dict[str, Dict[str, Any]] = {}
    if db is not None:
        try:
            async for doc in db.promotions.find():
                doc.pop("_id", None)
                key = str(doc.get("key") or f"{doc.get('symbol')}::{doc.get('pattern')}")
                restored[key] = doc
        except Exception as exc:
            print(f"[PROMO] Error precargando promociones: {exc}")
    elif memory_promotions:
        for doc in memory_promotions:
            key = str(doc.get("key") or f"{doc.get('symbol')}::{doc.get('pattern')}")
            restored[key] = doc
    if restored:
        _PROMOTED_MAP = restored
        _LAST_TRAINING_SUMMARY["promotions"] = list(restored.values())
        _LAST_TRAINING_SUMMARY["promoted_count"] = sum(1 for p in restored.values() if p.get("promoted_to_live"))
    return len(restored)


def build_unlimited_feature_vector(
    symbol: str,
    pattern: str,
    session: str,
    momentum: float,
    volatility: float,
    rsi_proxy: float,
    structure_score: float,
    hour_utc: int,
    spread_ratio: float,
    rr_ratio: float = 2.0,
) -> np.ndarray:
    hour_sin = math.sin(2.0 * math.pi * (hour_utc / 24.0))
    hour_cos = math.cos(2.0 * math.pi * (hour_utc / 24.0))
    numeric_feats = np.array([
        float(momentum),
        float(volatility),
        float(rsi_proxy) / 100.0,
        float(structure_score),
        hour_sin,
        hour_cos,
        float(spread_ratio),
        float(rr_ratio) / 3.0,
        float(momentum) / max(float(volatility), 1e-5),
    ], dtype=float)

    cat_dict = {
        f"sym={str(symbol).upper()}": 1.0,
        f"pat={str(pattern).upper()}": 1.0,
        f"ses={str(session).upper()}": 1.0,
        f"combo={str(symbol).upper()}::{str(pattern).upper()}": 1.0,
    }
    hashed_cats = _HASHER.transform([cat_dict]).toarray()[0]
    return np.concatenate([numeric_feats, hashed_cats]).reshape(1, -1)


def _init_meta_ml_brain() -> Tuple[
    MLPClassifier,
    MLPClassifier,
    RandomForestClassifier,
    ExtraTreesClassifier,
    GradientBoostingClassifier,
    StandardScaler,
]:
    global _ONLINE_MLP, _CHAMPION_MLP, _RF_GUARD, _ET_TREE, _GB_BOOST, _ONLINE_SCALER
    if (
        _ONLINE_MLP is not None
        and _CHAMPION_MLP is not None
        and _RF_GUARD is not None
        and _ET_TREE is not None
        and _GB_BOOST is not None
        and _ONLINE_SCALER is not None
    ):
        return _ONLINE_MLP, _CHAMPION_MLP, _RF_GUARD, _ET_TREE, _GB_BOOST, _ONLINE_SCALER

    rng = np.random.default_rng(777)
    x_list = []
    y_list = []
    sample_syms = ["AAPL", "NVDA", "MSFT", "QQQ", "BTC/USD", "XAU_USD", "EUR_USD", "ETH-USD"]
    sample_pats = ["BULLISH_BOS_N", "BEARISH_CHoCH_M", "ORDER_BLOCK_DEMAND", "ORDER_BLOCK_SUPPLY"]
    for i in range(320):
        sym = sample_syms[i % len(sample_syms)]
        pat = sample_pats[i % len(sample_pats)]
        mom = float(rng.normal(0.0, 0.015))
        vol = float(abs(rng.normal(0.006, 0.0025)))
        rsi = float(np.clip(rng.normal(50.0, 15.0), 15.0, 85.0))
        struct = float(np.clip(rng.normal(0.68, 0.18), 0.25, 0.96))
        hr = int(rng.integers(0, 24))
        spr = float(abs(rng.normal(0.003, 0.0015)))
        vec = build_unlimited_feature_vector(sym, pat, "NEW_YORK", mom, vol, rsi, struct, hr, spr, 2.0)[0]
        label = int(((mom > 0.001) and (struct >= 0.58)) or (rsi < 33.0))
        x_list.append(vec)
        y_list.append(label)

    x_boot = np.array(x_list, dtype=float)
    y_boot = np.array(y_list, dtype=int)

    scaler = StandardScaler()
    scaler.partial_fit(x_boot)
    x_scaled = scaler.transform(x_boot)

    online_mlp = MLPClassifier(
        hidden_layer_sizes=(128, 64, 32),
        activation="relu",
        solver="adam",
        alpha=0.0002,
        learning_rate_init=0.0015,
        warm_start=True,
        random_state=42,
    )
    online_mlp.partial_fit(x_scaled, y_boot, classes=np.array([0, 1]))

    champion_mlp = MLPClassifier(
        hidden_layer_sizes=(64, 32, 16),
        activation="relu",
        max_iter=400,
        random_state=42,
    )
    champion_mlp.fit(x_scaled, y_boot)

    rf_guard = RandomForestClassifier(n_estimators=100, max_depth=10, random_state=42)
    rf_guard.fit(x_boot, y_boot)

    et_tree = ExtraTreesClassifier(n_estimators=100, max_depth=10, random_state=42)
    et_tree.fit(x_boot, y_boot)

    gb_boost = GradientBoostingClassifier(n_estimators=90, max_depth=4, learning_rate=0.06, random_state=42)
    gb_boost.fit(x_boot, y_boot)

    _ONLINE_MLP, _CHAMPION_MLP, _RF_GUARD, _ET_TREE, _GB_BOOST, _ONLINE_SCALER = (
        online_mlp,
        champion_mlp,
        rf_guard,
        et_tree,
        gb_boost,
        scaler,
    )
    return online_mlp, champion_mlp, rf_guard, et_tree, gb_boost, scaler


async def save_neural_weights_to_db() -> None:
    if _ONLINE_MLP is None or _ONLINE_SCALER is None:
        return
    try:
        blob = base64.b64encode(
            pickle.dumps({
                "online_mlp": _ONLINE_MLP,
                "champion_mlp": _CHAMPION_MLP,
                "rf_guard": _RF_GUARD,
                "et_tree": _ET_TREE,
                "gb_boost": _GB_BOOST,
                "meta_calibrator": _META_CALIBRATOR,
                "online_scaler": _ONLINE_SCALER,
                "champion_id": _CHAMPION_TOPOLOGY_ID,
                "updates": _TOTAL_SYNAPTIC_UPDATES,
            })
        ).decode("ascii")
        doc = {
            "_id": "meta_ml_neural_brain_v6_6",
            "weights_b64": blob,
            "champion_topology": _CHAMPION_TOPOLOGY_ID,
            "total_synaptic_updates": _TOTAL_SYNAPTIC_UPDATES,
            "updated_at": datetime.now(timezone.utc),
        }
        db = get_db()
        if db is not None:
            await db.neural_weights.replace_one({"_id": "meta_ml_neural_brain_v6_6"}, doc, upsert=True)
        else:
            memory_neural_weights.update(doc)
    except Exception as exc:
        print(f"[NN] Aviso guardando pesos Meta-ML: {exc}")


async def load_neural_weights_from_db() -> bool:
    global _ONLINE_MLP, _CHAMPION_MLP, _RF_GUARD, _ET_TREE, _GB_BOOST, _META_CALIBRATOR, _ONLINE_SCALER, _CHAMPION_TOPOLOGY_ID, _TOTAL_SYNAPTIC_UPDATES
    _init_meta_ml_brain()
    try:
        db = get_db()
        doc = None
        if db is not None:
            doc = await db.neural_weights.find_one({"_id": "meta_ml_neural_brain_v6_6"})
        elif memory_neural_weights.get("weights_b64"):
            doc = memory_neural_weights
        if doc and doc.get("weights_b64"):
            state = pickle.loads(base64.b64decode(doc["weights_b64"].encode("ascii")))
            _ONLINE_MLP = state["online_mlp"]
            _CHAMPION_MLP = state["champion_mlp"]
            if state.get("rf_guard") is not None:
                _RF_GUARD = state["rf_guard"]
            if state.get("et_tree") is not None:
                _ET_TREE = state["et_tree"]
            if state.get("gb_boost") is not None:
                _GB_BOOST = state["gb_boost"]
            _META_CALIBRATOR = state.get("meta_calibrator")
            _ONLINE_SCALER = state["online_scaler"]
            _CHAMPION_TOPOLOGY_ID = state.get("champion_id", _CHAMPION_TOPOLOGY_ID)
            _TOTAL_SYNAPTIC_UPDATES = int(state.get("updates", 0))
            return True
    except Exception as exc:
        print(f"[NN] Aviso cargando pesos Meta-ML previos: {exc}")
    return False


async def online_synaptic_step(trade_doc: Dict[str, Any]) -> Dict[str, Any]:
    global _TOTAL_SYNAPTIC_UPDATES
    online_mlp, _, _, _, _, scaler = _init_meta_ml_brain()
    net_pnl = compute_realistic_net_pnl(trade_doc)
    sym = str(trade_doc.get("symbol", "UNKNOWN"))
    pat = str(trade_doc.get("pattern", "SMC_SETUP"))
    _KNOWN_SYMBOLS.add(sym)
    _KNOWN_PATTERNS.add(pat)

    vec = build_unlimited_feature_vector(
        symbol=sym,
        pattern=pat,
        session=str(trade_doc.get("session", "NEW_YORK")),
        momentum=float(trade_doc.get("momentum", 0.0)),
        volatility=float(trade_doc.get("volatility", 0.006)),
        rsi_proxy=float(trade_doc.get("rsi_proxy", 50.0)),
        structure_score=float(trade_doc.get("structure_score", 0.7)),
        hour_utc=int(trade_doc.get("hour_utc", 14)),
        spread_ratio=float(trade_doc.get("spread_ratio", 0.003)),
        rr_ratio=float(trade_doc.get("rr_ratio", 2.0)),
    )
    scaler.partial_fit(vec)
    vec_scaled = scaler.transform(vec)

    new_elo = get_asset_elo(sym)
    if net_pnl != 0.0:
        is_win = net_pnl > 0
        label = 1 if is_win else 0
        repeats = 2 if (trade_doc.get("environment") or "").upper() == "LIVE" else 1
        for _ in range(repeats):
            online_mlp.partial_fit(vec_scaled, np.array([label], dtype=int))
            _TOTAL_SYNAPTIC_UPDATES += 1
        new_elo = await update_asset_elo(sym, is_win=is_win, expected_prob=float(trade_doc.get("ml_probability", 60.0)) / 100.0)

    rl_agent = get_rl_agent()
    rl_metrics = rl_agent.record_experience_and_learn(
        state=vec_scaled,
        action_id=int(trade_doc.get("rl_action_id", 2)),
        pnl_usd=net_pnl,
        stake_usd=float(trade_doc.get("amount_usd", 10.0)),
        mae_usd=float(trade_doc.get("mae_usd", 0.0)),
        rr_ratio=float(trade_doc.get("rr_ratio", 2.0)),
    )
    await save_neural_weights_to_db()
    await save_rl_weights_to_db()
    rl_metrics["updated_elo"] = new_elo
    return rl_metrics


def predict_ensemble_probability(
    momentum: float,
    volatility: float,
    rsi_proxy: float,
    structure_score: float,
    hour_utc: int,
    spread_ratio: float,
    symbol: str = "GENERIC",
    pattern: str = "SMC_SETUP",
    session: str = "NEW_YORK",
    rr_ratio: float = 2.0,
) -> Dict[str, Any]:
    online_mlp, champion_mlp, rf_guard, et_tree, gb_boost, scaler = _init_meta_ml_brain()
    vec = build_unlimited_feature_vector(
        symbol=symbol,
        pattern=pattern,
        session=session,
        momentum=momentum,
        volatility=volatility,
        rsi_proxy=rsi_proxy,
        structure_score=structure_score,
        hour_utc=hour_utc,
        spread_ratio=spread_ratio,
        rr_ratio=rr_ratio,
    )
    vec_scaled = scaler.transform(vec)

    online_p = float(online_mlp.predict_proba(vec_scaled)[0][1])
    champ_p = float(champion_mlp.predict_proba(vec_scaled)[0][1])
    rf_p = float(rf_guard.predict_proba(vec)[0][1])
    et_p = float(et_tree.predict_proba(vec)[0][1])
    gb_p = float(gb_boost.predict_proba(vec)[0][1])

    stacked_vec = np.array([[online_p, champ_p, rf_p, et_p, gb_p]], dtype=float)
    if _META_CALIBRATOR is not None:
        meta_p = float(_META_CALIBRATOR.predict_proba(stacked_vec)[0][1]) * 100.0
    else:
        meta_p = (0.32 * online_p + 0.28 * champ_p + 0.15 * rf_p + 0.12 * et_p + 0.13 * gb_p) * 100.0

    clipped_meta = round(float(np.clip(meta_p, 25.0, 96.8)), 1)
    return {
        "state_vector_scaled": vec_scaled,
        "online_nn_probability": round(float(np.clip(online_p * 100.0, 20.0, 97.0)), 1),
        "mlp_probability": round(float(np.clip(champ_p * 100.0, 20.0, 97.0)), 1),
        "rf_probability": round(float(np.clip(rf_p * 100.0, 20.0, 97.0)), 1),
        "gb_probability": round(float(np.clip(gb_p * 100.0, 20.0, 97.0)), 1),
        "meta_ml_probability": clipped_meta,
        "ml_probability": clipped_meta,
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
    sl_atr_multiplier: float = 1.8,
    exploration_mode: bool = False,
) -> Dict[str, Any]:
    rng = np.random.default_rng()
    sl_cushion_factor = float(np.clip(0.88 + (sl_atr_multiplier - 1.1) * 0.07, 0.88, 1.04))
    rr_difficulty = float(np.clip(1.12 - (rr_ratio - 1.3) * 0.09, 0.80, 1.10))
    base_prob = (ml_probability / 100.0) * sl_cushion_factor * rr_difficulty
    win_prob = float(np.clip(base_prob * (0.90 if exploration_mode else 0.98), 0.24, 0.86))

    is_win = bool(rng.random() < win_prob)
    risk_usd = round(max(1.0, amount_usd * 0.10), 2)
    gross_pnl = round(risk_usd * rr_ratio, 2) if is_win else -risk_usd
    net_pnl = round(gross_pnl - (amount_usd * 0.0012), 2)
    mae_usd = round(float(rng.uniform(0.12, 0.88)) * risk_usd, 2)
    return {
        "outcome": "WIN" if net_pnl > 0 else "LOSS",
        "gross_pnl_usd": gross_pnl,
        "pnl_usd": net_pnl,
        "mae_usd": mae_usd,
    }


async def _stream_all_labeled_trades() -> List[Dict[str, Any]]:
    db = get_db()
    if db is not None:
        docs: List[Dict[str, Any]] = []
        cursor = db.trades.find().sort("created_at", 1).batch_size(500)
        async for doc in cursor:
            docs.append(doc)
        return docs
    return list(reversed(memory_trades))


async def retrain_from_paper_and_live() -> Dict[str, Any]:
    global _CHAMPION_MLP, _RF_GUARD, _ET_TREE, _GB_BOOST, _META_CALIBRATOR, _CHAMPION_TOPOLOGY_ID, _PROMOTED_MAP, _LAST_TRAINING_SUMMARY
    online_mlp, champion_mlp, rf_guard, et_tree, gb_boost, scaler = _init_meta_ml_brain()
    rl_agent = get_rl_agent()
    now = datetime.now(timezone.utc)
    trades = await _stream_all_labeled_trades()

    closed = [t for t in trades if t.get("outcome") in ("WIN", "LOSS") or float(t.get("pnl_usd", 0.0) or 0.0) != 0.0]
    paper_count = sum(1 for t in closed if (t.get("environment") or "PAPER").upper() == "PAPER")
    live_count = sum(1 for t in closed if (t.get("environment") or "PAPER").upper() == "LIVE")

    x_rows: List[np.ndarray] = []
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
        env_mult = 1.30 if (t.get("environment") or "").upper() == "LIVE" else 1.0
        sym = str(t.get("symbol", "UNKNOWN"))
        pat = str(t.get("pattern", "SMC_SETUP"))
        _KNOWN_SYMBOLS.add(sym)
        _KNOWN_PATTERNS.add(pat)

        vec = build_unlimited_feature_vector(
            symbol=sym,
            pattern=pat,
            session=str(t.get("session", "NEW_YORK")),
            momentum=float(t.get("momentum", 0.001)),
            volatility=float(t.get("volatility", 0.006)),
            rsi_proxy=float(t.get("rsi_proxy", 52.0)),
            structure_score=float(t.get("structure_score", 0.7)),
            hour_utc=int(t.get("hour_utc", 14)),
            spread_ratio=float(t.get("spread_ratio", 0.003)),
            rr_ratio=float(t.get("rr_ratio", 2.0)),
        )[0]
        x_rows.append(vec)
        y_rows.append(label)
        weights.append(decay_weight * env_mult)

    best_val_acc = 0.0
    champion_desc = f"{_CHAMPION_TOPOLOGY_ID} {champion_mlp.hidden_layer_sizes}"

    if len(x_rows) >= 16 and len(set(y_rows)) == 2:
        x_arr = np.array(x_rows, dtype=float)
        y_arr = np.array(y_rows, dtype=int)
        w_arr = np.array(weights, dtype=float)

        for start in range(0, len(x_arr), 256):
            batch_x = x_arr[start:start + 256]
            batch_y = y_arr[start:start + 256]
            scaler.partial_fit(batch_x)
            online_mlp.partial_fit(scaler.transform(batch_x), batch_y)

        x_scaled = scaler.transform(x_arr)
        split = max(12, int(len(x_arr) * 0.8))
        x_tr, y_tr = x_scaled[:split], y_arr[:split]
        x_va, y_va = x_scaled[split:], y_arr[split:]
        if len(set(y_tr)) < 2:
            x_tr, y_tr = x_scaled, y_arr
            x_va, y_va = x_scaled, y_arr

        best_model = champion_mlp
        best_score = -1.0
        for topo in CANDIDATE_TOPOLOGIES:
            cand = MLPClassifier(
                hidden_layer_sizes=topo["layers"],
                activation=topo["activation"],
                alpha=topo["alpha"],
                max_iter=450,
                early_stopping=len(x_tr) >= 40,
                random_state=42,
            )
            cand.fit(x_tr, y_tr)
            acc = float(cand.score(x_va, y_va)) if len(x_va) > 0 else float(cand.score(x_tr, y_tr))
            if acc >= best_score:
                best_score = acc
                best_model = cand
                _CHAMPION_TOPOLOGY_ID = topo["id"]
                champion_desc = f"{topo['id']} {topo['layers']}"

        best_model.fit(x_scaled, y_arr)
        _CHAMPION_MLP = best_model
        best_val_acc = round(best_score * 100.0, 1)

        rf_new = RandomForestClassifier(n_estimators=120, max_depth=12, random_state=42)
        rf_new.fit(x_arr, y_arr, sample_weight=w_arr)
        _RF_GUARD = rf_new

        et_new = ExtraTreesClassifier(n_estimators=120, max_depth=12, random_state=42)
        et_new.fit(x_arr, y_arr, sample_weight=w_arr)
        _ET_TREE = et_new

        gb_new = GradientBoostingClassifier(n_estimators=100, max_depth=4, learning_rate=0.06, random_state=42)
        gb_new.fit(x_arr, y_arr, sample_weight=w_arr)
        _GB_BOOST = gb_new

        if len(x_arr) >= 25:
            meta_features = np.column_stack([
                online_mlp.predict_proba(x_scaled)[:, 1],
                best_model.predict_proba(x_scaled)[:, 1],
                rf_new.predict_proba(x_arr)[:, 1],
                et_new.predict_proba(x_arr)[:, 1],
                gb_new.predict_proba(x_arr)[:, 1],
            ])
            calibrator = LogisticRegression(C=1.0)
            calibrator.fit(meta_features, y_arr, sample_weight=w_arr)
            _META_CALIBRATOR = calibrator

        for idx in range(max(0, len(closed) - 120), len(closed)):
            t = closed[idx]
            rl_agent.record_experience_and_learn(
                state=x_scaled[idx],
                action_id=int(t.get("rl_action_id", 2)),
                pnl_usd=compute_realistic_net_pnl(t),
                stake_usd=float(t.get("amount_usd", 10.0)),
                mae_usd=float(t.get("mae_usd", 0.0)),
                rr_ratio=float(t.get("rr_ratio", 2.0)),
            )

    await save_neural_weights_to_db()
    await save_rl_weights_to_db()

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
            rr = round(float(item.get("rr_ratio", 2.0) or 2.0), 1)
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

    if promoted_list:
        _PROMOTED_MAP = new_promoted_map
        db = get_db()
        if db is not None:
            await db.promotions.delete_many({})
            await db.promotions.insert_many([{**r} for r in promoted_list])
        else:
            memory_promotions[:] = promoted_list

    _LAST_TRAINING_SUMMARY = {
        "trained_at": now.isoformat(),
        "samples_used": len(x_rows),
        "paper_samples": paper_count,
        "live_samples": live_count,
        "total_synaptic_updates": _TOTAL_SYNAPTIC_UPDATES,
        "champion_topology": champion_desc,
        "champion_val_accuracy_pct": best_val_acc,
        "meta_calibrator_active": _META_CALIBRATOR is not None,
        "unique_symbols_learned": len(_KNOWN_SYMBOLS),
        "unique_patterns_learned": len(_KNOWN_PATTERNS),
        "promoted_count": sum(1 for p in _PROMOTED_MAP.values() if p.get("promoted_to_live")),
        "drift_paused_count": sum(1 for p in _PROMOTED_MAP.values() if p.get("drift_paused")),
        "model_type": "Apple Trader v6.6 · Zero-Loss Persistence + Gemini Multimodal CIO + Meta-ML + Deep RL",
        "promotions": list(_PROMOTED_MAP.values()),
        "rl_summary": get_rl_summary(),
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
    summary = dict(_LAST_TRAINING_SUMMARY)
    summary["rl_summary"] = get_rl_summary()
    return summary
