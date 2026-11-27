from datetime import datetime, timezone
from typing import Any, Dict, List, Optional
from zoneinfo import ZoneInfo

import numpy as np
from sklearn.ensemble import HistGradientBoostingClassifier, RandomForestClassifier
from sklearn.metrics import accuracy_score
from sklearn.neural_network import MLPClassifier
from sklearn.pipeline import Pipeline
from sklearn.preprocessing import StandardScaler

from app.config.database import get_db, memory_ml_metrics, memory_trades

BOGOTA_TZ = ZoneInfo("America/Bogota")

PATTERN_MAP = {
    "BOS": 1.0,
    "CHOCH": 2.0,
    "ORDER_BLOCK": 3.0,
    "LIQUIDITY_SWEEP": 4.0,
    "M_PATTERN": 5.0,
    "N_PATTERN": 6.0,
}

SIDE_MAP = {
    "BUY": 1.0,
    "SELL": -1.0,
}


class MultiAssetMLNeuralAgent:
    """
    Agente 2 (Ensamble Triple: Red Neuronal MLP + RandomForest + HistGradientBoosting):
    - Ponderacion por origen: 1.5x LIVE / 1.0x PAPER / 0.75x BACKTEST.
    - Auto-pausa de activos debiles si caen por debajo del 40% de acierto en >= 12 cierres.
    """

    def __init__(self, min_samples: int = 20):
        self.min_samples = min_samples
        self.is_trained = False
        self.samples_count = 0
        self.live_paper_samples = 0
        self.backtest_samples = 0
        self.last_trained_at: Optional[str] = None
        self.mode = "observation"
        self.train_accuracy: Optional[float] = None
        self.per_symbol_stats: Dict[str, Dict[str, Any]] = {}

        self.rf_model = RandomForestClassifier(
            n_estimators=150,
            max_depth=6,
            min_samples_leaf=2,
            random_state=42,
        )

        self.gb_model = HistGradientBoostingClassifier(
            max_iter=120,
            max_depth=4,
            learning_rate=0.06,
            random_state=42,
        )

        self.mlp_model = Pipeline(
            [
                ("scaler", StandardScaler()),
                (
                    "mlp",
                    MLPClassifier(
                        hidden_layer_sizes=(32, 16),
                        activation="relu",
                        solver="adam",
                        alpha=0.015,
                        max_iter=450,
                        early_stopping=True,
                        random_state=42,
                    ),
                ),
            ]
        )

    @staticmethod
    def _symbol_code(symbol: str) -> float:
        clean = (symbol or "UNKNOWN").strip().upper()
        digest = sum((i + 1) * ord(ch) for i, ch in enumerate(clean))
        return float((digest % 997) / 997.0)

    def extract_features(self, context: Dict[str, Any]) -> np.ndarray:
        now_bogota = datetime.now(BOGOTA_TZ)
        hour = float(context.get("hour_bogota", now_bogota.hour))
        weekday = float(context.get("day_of_week", now_bogota.weekday()))

        symbol_feat = self._symbol_code(context.get("symbol", ""))
        pattern_key = str(context.get("pattern", "BOS")).strip().upper()
        pattern_feat = PATTERN_MAP.get(pattern_key, 0.0)
        side_feat = SIDE_MAP.get(str(context.get("side", "BUY")).strip().upper(), 1.0)

        atr_pct = float(context.get("atr_pct", context.get("atr", 0.0)) or 0.0)
        rsi = float(context.get("rsi", 50.0) or 50.0)
        ema_slope_pct = float(context.get("ema_slope_pct", 0.0) or 0.0)
        base_conf = float(context.get("base_confidence", context.get("gemini_confidence", 0.65)) or 0.65)
        is_live = 1.0 if str(context.get("environment", "PAPER")).upper() == "LIVE" else 0.0

        hour_sin = float(np.sin(2 * np.pi * hour / 24.0))
        hour_cos = float(np.cos(2 * np.pi * hour / 24.0))

        return np.array(
            [
                symbol_feat,
                pattern_feat,
                side_feat,
                atr_pct,
                rsi,
                ema_slope_pct,
                base_conf,
                is_live,
                hour_sin,
                hour_cos,
                weekday,
            ],
            dtype=np.float64,
        )

    def _compute_symbol_breakdown(self, valid_trades: List[Dict[str, Any]]) -> Dict[str, Dict[str, Any]]:
        grouped: Dict[str, List[Dict[str, Any]]] = {}
        for t in valid_trades:
            sym = str(t.get("symbol", "UNKNOWN")).upper()
            grouped.setdefault(sym, []).append(t)

        summary: Dict[str, Dict[str, Any]] = {}
        for sym, rows in grouped.items():
            recent = rows[:15]
            wins = sum(1 for r in recent if str(r.get("result", "")).upper() == "WIN")
            total = len(recent)
            win_rate = round((wins / total) * 100.0, 1) if total else 0.0
            auto_paused = total >= 12 and win_rate < 40.0
            pnl = round(
                sum(
                    float(r.get("pnl_usd", 0.0) or 0.0)
                    for r in rows
                    if str(r.get("environment", "")).upper() != "BACKTEST"
                ),
                2,
            )
            summary[sym] = {
                "trades": len(rows),
                "recent_sample": total,
                "wins": wins,
                "losses": total - wins,
                "win_rate": win_rate,
                "auto_paused": auto_paused,
                "net_pnl_usd": pnl,
            }
        return summary

    def is_symbol_auto_paused(self, symbol: str) -> bool:
        st = self.per_symbol_stats.get(symbol.upper())
        return bool(st and st.get("auto_paused", False))

    def fit_from_history(self, closed_trades: List[Dict[str, Any]]) -> Dict[str, Any]:
        valid = [
            t for t in closed_trades
            if str(t.get("result", "")).upper() in ("WIN", "LOSS")
        ]
        self.samples_count = len(valid)
        self.backtest_samples = sum(1 for t in valid if str(t.get("environment", "")).upper() == "BACKTEST")
        self.live_paper_samples = self.samples_count - self.backtest_samples
        self.per_symbol_stats = self._compute_symbol_breakdown(valid)

        if len(valid) < self.min_samples:
            self.is_trained = False
            self.mode = "observation"
            status = {
                "trained": False,
                "mode": self.mode,
                "samples": len(valid),
                "live_paper_samples": self.live_paper_samples,
                "backtest_samples": self.backtest_samples,
                "required": self.min_samples,
                "train_accuracy": None,
                "per_symbol": self.per_symbol_stats,
                "last_trained_at": self.last_trained_at,
            }
            memory_ml_metrics.update(status)
            return status

        X = np.vstack([self.extract_features(t) for t in valid])
        y = np.array([1 if str(t["result"]).upper() == "WIN" else 0 for t in valid], dtype=int)

        weights = []
        for t in valid:
            env = str(t.get("environment", "PAPER")).upper()
            if env == "LIVE":
                weights.append(1.5)
            elif env == "BACKTEST":
                weights.append(0.75)
            else:
                weights.append(1.0)
        sample_weights = np.array(weights, dtype=np.float64)

        if len(np.unique(y)) < 2:
            self.is_trained = False
            self.mode = "observation_single_class"
            status = {
                "trained": False,
                "mode": self.mode,
                "samples": len(valid),
                "live_paper_samples": self.live_paper_samples,
                "backtest_samples": self.backtest_samples,
                "required": self.min_samples,
                "train_accuracy": None,
                "per_symbol": self.per_symbol_stats,
                "last_trained_at": self.last_trained_at,
            }
            memory_ml_metrics.update(status)
            return status

        self.rf_model.fit(X, y, sample_weight=sample_weights)
        self.gb_model.fit(X, y, sample_weight=sample_weights)
        self.mlp_model.fit(X, y)

        rf_probs = self.rf_model.predict_proba(X)[:, 1]
        gb_probs = self.gb_model.predict_proba(X)[:, 1]
        mlp_probs = self.mlp_model.predict_proba(X)[:, 1]
        ens_preds = (((rf_probs + gb_probs + mlp_probs) / 3.0) >= 0.5).astype(int)
        self.train_accuracy = round(float(accuracy_score(y, ens_preds)) * 100.0, 2)

        self.is_trained = True
        self.mode = "active_triple_mlp_rf_gb"
        self.last_trained_at = datetime.now(timezone.utc).isoformat()

        status = {
            "trained": True,
            "mode": self.mode,
            "samples": len(valid),
            "live_paper_samples": self.live_paper_samples,
            "backtest_samples": self.backtest_samples,
            "required": self.min_samples,
            "train_accuracy": self.train_accuracy,
            "per_symbol": self.per_symbol_stats,
            "last_trained_at": self.last_trained_at,
        }
        memory_ml_metrics.update(status)
        return status

    def evaluate(
        self,
        context: Dict[str, Any],
        symbol_history: Optional[List[Dict[str, Any]]] = None,
    ) -> Dict[str, Any]:
        base_conf = float(context.get("base_confidence", 0.65) or 0.65)
        symbol = str(context.get("symbol", "")).upper()
        pattern = str(context.get("pattern", "BOS")).upper()
        atr_pct = float(context.get("atr_pct", 0.0) or 0.0)

        if self.is_symbol_auto_paused(symbol):
            return {
                "mode": self.mode,
                "ml_probability": 0.0,
                "rf_probability": None,
                "gb_probability": None,
                "mlp_probability": None,
                "local_win_rate": None,
                "confidence_adjustment": -0.25,
                "adjusted_confidence": 0.1,
                "size_multiplier": 0.0,
                "recommend_trade": False,
                "samples": self.samples_count,
                "required": self.min_samples,
                "reason": f"Activo {symbol} auto-pausado por bajo win-rate (<40% en ultimas operaciones).",
            }

        local_win_rate: Optional[float] = None
        if symbol_history:
            filtered = [
                t for t in symbol_history
                if str(t.get("result", "")).upper() in ("WIN", "LOSS")
                and (not symbol or str(t.get("symbol", "")).upper() == symbol)
            ]
            if len(filtered) >= 4:
                recent = filtered[-25:]
                wins = sum(1 for t in recent if str(t["result"]).upper() == "WIN")
                local_win_rate = round(wins / len(recent), 4)

        min_prob_threshold = 0.50 if atr_pct > 0.65 else 0.44

        if not self.is_trained:
            adj = 0.0
            if local_win_rate is not None:
                if local_win_rate >= 0.65:
                    adj = 0.05
                elif local_win_rate <= 0.35:
                    adj = -0.05

            adjusted_conf = max(0.05, min(0.99, base_conf + adj))
            size_multiplier = 1.15 if (local_win_rate or 0.5) >= 0.65 else 1.0
            return {
                "mode": "observation",
                "ml_probability": round(adjusted_conf * 100.0, 2),
                "rf_probability": None,
                "gb_probability": None,
                "mlp_probability": None,
                "local_win_rate": local_win_rate,
                "confidence_adjustment": round(adj, 4),
                "adjusted_confidence": round(adjusted_conf, 4),
                "size_multiplier": size_multiplier,
                "recommend_trade": True,
                "samples": self.samples_count,
                "required": self.min_samples,
                "reason": (
                    f"Modo observacion ({self.samples_count}/{self.min_samples} muestras). "
                    f"Analizando {symbol} ({pattern})."
                ),
            }

        x_vec = self.extract_features(context).reshape(1, -1)
        rf_prob = float(self.rf_model.predict_proba(x_vec)[0][1])
        gb_prob = float(self.gb_model.predict_proba(x_vec)[0][1])
        mlp_prob = float(self.mlp_model.predict_proba(x_vec)[0][1])

        combined_prob = (0.40 * mlp_prob) + (0.30 * rf_prob) + (0.30 * gb_prob)

        raw_delta = (combined_prob - 0.5) * 0.32
        confidence_adjustment = max(-0.16, min(0.14, raw_delta))
        adjusted_confidence = max(0.05, min(0.99, base_conf + confidence_adjustment))

        if combined_prob >= 0.68:
            size_multiplier = 1.25
        elif combined_prob <= 0.48:
            size_multiplier = 0.75
        else:
            size_multiplier = 1.0

        recommend_trade = combined_prob >= min_prob_threshold

        return {
            "mode": "active_triple_mlp_rf_gb",
            "ml_probability": round(combined_prob * 100.0, 2),
            "rf_probability": round(rf_prob * 100.0, 2),
            "gb_probability": round(gb_prob * 100.0, 2),
            "mlp_probability": round(mlp_prob * 100.0, 2),
            "local_win_rate": local_win_rate,
            "confidence_adjustment": round(confidence_adjustment, 4),
            "adjusted_confidence": round(adjusted_confidence, 4),
            "size_multiplier": size_multiplier,
            "recommend_trade": recommend_trade,
            "samples": self.samples_count,
            "required": self.min_samples,
            "reason": (
                f"MLP={mlp_prob:.0%} + RF={rf_prob:.0%} + GB={gb_prob:.0%} -> "
                f"Consenso={combined_prob:.0%} ({'APROBADA' if recommend_trade else 'FILTRADA'})."
            ),
        }


ml_neural_agent = MultiAssetMLNeuralAgent(min_samples=20)


async def retrain_ml_from_db() -> Dict[str, Any]:
    database = get_db()
    closed: List[Dict[str, Any]] = []
    if database is not None:
        cursor = database.trades.find({"result": {"$in": ["WIN", "LOSS"]}}).sort("created_at", -1).limit(800)
        async for doc in cursor:
            closed.append(doc)
    else:
        closed = [t for t in memory_trades if str(t.get("result", "")).upper() in ("WIN", "LOSS")]

    return ml_neural_agent.fit_from_history(closed)


async def get_symbol_history(symbol: str) -> List[Dict[str, Any]]:
    database = get_db()
    rows: List[Dict[str, Any]] = []
    if database is not None:
        cursor = (
            database.trades.find({"symbol": symbol.upper(), "result": {"$in": ["WIN", "LOSS"]}})
            .sort("created_at", -1)
            .limit(50)
        )
        async for doc in cursor:
            rows.append(doc)
    else:
        rows = [
            t for t in memory_trades
            if str(t.get("symbol", "")).upper() == symbol.upper()
            and str(t.get("result", "")).upper() in ("WIN", "LOSS")
        ]
    return rows
