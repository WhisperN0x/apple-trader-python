import numpy as np
from sklearn.ensemble import RandomForestClassifier

class MLAgent:
    """Agente 2: Modelo RandomForestClassifier (Scikit-Learn) con reentrenamiento incremental."""

    def __init__(self):
        self.model = RandomForestClassifier(n_estimators=60, max_depth=5, random_state=42)
        self.is_trained = False
        self._bootstrap_prior()

    def _bootstrap_prior(self):
        # Prior institucional base antes de acumular historial real en MongoDB
        X = np.array([
            [55.0, 0.78, 1],
            [62.0, 0.82, 1],
            [40.0, 0.76, -1],
            [36.0, 0.80, -1],
            [74.0, 0.55, 1],
            [24.0, 0.52, -1],
            [50.0, 0.40, 0],
            [48.0, 0.60, 1],
        ])
        y = np.array([1, 1, 1, 1, 0, 0, 0, 0])
        self.model.fit(X, y)
        self.is_trained = True

    def retrain(self, closed_trades: list[dict]):
        valid = [t for t in closed_trades if "pnl" in t and "rsi" in t]
        if len(valid) < 8:
            return
        X = []
        y = []
        for t in valid:
            direction = 1 if t.get("side") == "BUY" else -1
            X.append([float(t.get("rsi", 50.0)), float(t.get("smc_conf", 0.7)), direction])
            y.append(1 if float(t.get("pnl", 0.0)) > 0 else 0)
        if len(set(y)) >= 2:
            self.model.fit(np.array(X), np.array(y))
            self.is_trained = True

    def predict_win_probability(self, smc_result: dict) -> float:
        sig = smc_result.get("signal", "HOLD")
        if sig == "HOLD":
            return 0.0
        direction = 1 if sig == "BUY" else -1
        features = np.array([[
            float(smc_result.get("rsi", 50.0)),
            float(smc_result.get("confidence", 0.75)),
            direction
        ]])
        proba = float(self.model.predict_proba(features)[0][1])
        return round(proba, 3)

ml_agent = MLAgent()
