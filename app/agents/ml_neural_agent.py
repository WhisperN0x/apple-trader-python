import math
from datetime import datetime, timezone
import numpy as np
from sklearn.ensemble import RandomForestClassifier
from sklearn.neural_network import MLPClassifier
from sklearn.preprocessing import StandardScaler

PATTERN_MAP = {
    "ORDER_BLOCK": 1,
    "BOS_BULLISH": 2,
    "BOS_BEARISH": 3,
    "LIQUIDITY_SWEEP_LOW": 4,
    "LIQUIDITY_SWEEP_HIGH": 5,
    "M_PATTERN": 6,
    "N_PATTERN": 7,
}


class HybridNeuralBrain:
    def __init__(self, min_samples: int = 12):
        self.min_samples = min_samples
        self.scaler = StandardScaler()
        self.rf = RandomForestClassifier(n_estimators=140, max_depth=6, random_state=42)
        self.mlp = MLPClassifier(
            hidden_layer_sizes=(32, 16),
            activation="relu",
            solver="adam",
            max_iter=400,
            early_stopping=True,
            validation_fraction=0.2,
            random_state=42,
        )
        self.is_trained = False
        self.train_count = 0
        self.train_accuracy = 0.0
        self.pattern_stats = {}
        self.symbol_stats = {}

    def _encode_sequence_signature(self, closes: list[float]) -> tuple[float, float]:
        if not closes or len(closes) < 5:
            return 0.0, 0.0
        arr = np.array(closes[-20:], dtype=float)
        rets = np.diff(arr) / np.maximum(arr[:-1], 1e-8)
        seq_momentum = float(np.mean(rets[-5:]) - np.mean(rets[:-5])) if len(rets) > 5 else float(np.mean(rets))
        seq_persistence = float(np.mean(np.sign(rets[-5:]) == np.sign(rets[-1])))
        return round(seq_momentum * 100.0, 4), round(seq_persistence, 4)

    def build_features(self, signal: dict, closes: list[float], is_live: bool = False) -> np.ndarray:
        now = datetime.now(timezone.utc)
        hour = now.hour
        hour_sin = math.sin(2 * math.pi * hour / 24.0)
        hour_cos = math.cos(2 * math.pi * hour / 24.0)
        sym_code = float(sum(ord(c) for c in signal.get("symbol", "GEN")) % 97) / 97.0
        pat_code = float(PATTERN_MAP.get(signal.get("pattern", "ORDER_BLOCK"), 0))
        side_code = 1.0 if signal.get("side") == "BUY" else 0.0
        seq_mom, seq_pers = self._encode_sequence_signature(closes)

        return np.array([
            sym_code,
            pat_code,
            side_code,
            float(signal.get("atr_pct", 0.2)),
            float(signal.get("rsi", 50.0)) / 100.0,
            float(signal.get("ema_slope_pct", 0.0)),
            float(signal.get("base_confidence", 0.65)),
            1.0 if is_live else 0.0,
            hour_sin,
            hour_cos,
            seq_mom,
            seq_pers,
        ], dtype=float)

    def fit(self, closed_trades: list[dict]):
        valid = [t for t in closed_trades if t.get("result") in ("WIN", "LOSS") and "features" in t]
        self.train_count = len(valid)
        self.pattern_stats = {}
        self.symbol_stats = {}

        for t in valid:
            win = 1 if t["result"] == "WIN" else 0
            pat = t.get("pattern", "UNKNOWN")
            sym = t.get("symbol", "UNKNOWN")
            self.pattern_stats.setdefault(pat, {"wins": 0, "total": 0})
            self.pattern_stats[pat]["wins"] += win
            self.pattern_stats[pat]["total"] += 1

            self.symbol_stats.setdefault(sym, {"wins": 0, "total": 0, "pnl": 0.0})
            self.symbol_stats[sym]["wins"] += win
            self.symbol_stats[sym]["total"] += 1
            self.symbol_stats[sym]["pnl"] += float(t.get("pnl_usd", 0.0))

        if len(valid) < self.min_samples:
            self.is_trained = False
            return

        X = np.array([t["features"] for t in valid], dtype=float)
        y = np.array([1 if t["result"] == "WIN" else 0 for t in valid], dtype=int)
        if len(np.unique(y)) < 2:
            self.is_trained = False
            return

        sample_weights = np.array([1.5 if t.get("account_mode") == "LIVE" else 1.0 for t in valid], dtype=float)
        X_scaled = self.scaler.fit_transform(X)
        self.rf.fit(X_scaled, y, sample_weight=sample_weights)
        self.mlp.fit(X_scaled, y)

        rf_preds = self.rf.predict(X_scaled)
        mlp_preds = self.mlp.predict(X_scaled)
        ensemble_preds = ((rf_preds + mlp_preds) >= 1).astype(int)
        self.train_accuracy = round(float(np.mean(ensemble_preds == y)) * 100.0, 2)
        self.is_trained = True

    def predict(self, signal: dict, closes: list[float], is_live: bool = False) -> dict:
        feats = self.build_features(signal, closes, is_live=is_live)
        base_prob = float(signal.get("base_confidence", 0.65))

        if not self.is_trained:
            return {
                "shadow_mode": True,
                "train_count": self.train_count,
                "min_required": self.min_samples,
                "rf_probability": round(base_prob, 3),
                "mlp_probability": round(base_prob, 3),
                "combined_probability": round(base_prob, 3),
                "size_multiplier": 1.0,
                "features": feats.tolist(),
                "gemini_memory_context": self.build_gemini_lessons(signal.get("symbol", ""), signal.get("pattern", "")),
            }

        X_scaled = self.scaler.transform(feats.reshape(1, -1))
        rf_prob = float(self.rf.predict_proba(X_scaled)[0][1])
        mlp_prob = float(self.mlp.predict_proba(X_scaled)[0][1])
        combined = 0.50 * mlp_prob + 0.50 * rf_prob

        if combined >= 0.72:
            size_mult = 1.25
        elif combined >= 0.58:
            size_mult = 1.0
        else:
            size_mult = 0.75

        return {
            "shadow_mode": False,
            "train_count": self.train_count,
            "train_accuracy": self.train_accuracy,
            "rf_probability": round(rf_prob, 3),
            "mlp_probability": round(mlp_prob, 3),
            "combined_probability": round(combined, 3),
            "size_multiplier": size_mult,
            "features": feats.tolist(),
            "gemini_memory_context": self.build_gemini_lessons(signal.get("symbol", ""), signal.get("pattern", "")),
        }

    def build_gemini_lessons(self, symbol: str, pattern: str) -> str:
        lines = [
            f"Historial entrenado: {self.train_count} cierres (Precisión RF+MLP: {self.train_accuracy}%)."
        ]
        if symbol in self.symbol_stats:
            st = self.symbol_stats[symbol]
            wr = round((st["wins"] / max(st["total"], 1)) * 100, 1)
            lines.append(f"En {symbol}: {st['wins']}/{st['total']} ganadas ({wr}%), PnL neto ${st['pnl']:.2f}.")
        if pattern in self.pattern_stats:
            pt = self.pattern_stats[pattern]
            wr_p = round((pt["wins"] / max(pt["total"], 1)) * 100, 1)
            lines.append(f"Patrón {pattern}: {pt['wins']}/{pt['total']} ({wr_p}%).")
        if self.train_count < self.min_samples:
            lines.append("Modo Observación activo recolectando muestras.")
        return " ".join(lines)


neural_brain = HybridNeuralBrain(min_samples=12)
