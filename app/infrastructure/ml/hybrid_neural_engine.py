import numpy as np
from sklearn.ensemble import RandomForestClassifier
from sklearn.neural_network import MLPClassifier


class HybridNeuralEngine:
    def __init__(self):
        self.rf = RandomForestClassifier(n_estimators=40, max_depth=5, random_state=42)
        self.mlp = MLPClassifier(hidden_layer_sizes=(16, 8), max_iter=200, random_state=42)
        self._bootstrap_fit()

    def _bootstrap_fit(self):
        rng = np.random.default_rng(42)
        X = rng.normal(0, 1, size=(120, 5))
        y = ((X[:, 0] + X[:, 1] - 0.5 * X[:, 2]) > 0.2).astype(int)
        self.rf.fit(X, y)
        self.mlp.fit(X, y)

    def evaluate_signal(self, features: list[float]) -> dict:
        arr = np.array([features], dtype=float)
        p_rf = float(self.rf.predict_proba(arr)[0][1])
        p_mlp = float(self.mlp.predict_proba(arr)[0][1])
        ensemble_prob = round((0.55 * p_rf + 0.45 * p_mlp) * 100, 1)
        direction = "LONG" if features[0] >= 0 else "SHORT"
        return {
            "direction": direction,
            "confidence_pct": ensemble_prob,
            "rf_prob": round(p_rf * 100, 1),
            "mlp_prob": round(p_mlp * 100, 1)
        }
