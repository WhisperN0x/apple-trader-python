import numpy as np
from sklearn.ensemble import RandomForestClassifier


class MachineLearningAgent:
    """Agente 2: Modelo RandomForest (Scikit-Learn) para probabilidad y ajuste dinámico de lote."""

    name = "Agente ML (RandomForest)"

    def __init__(self):
        self.model = RandomForestClassifier(n_estimators=50, random_state=42)
        self._X = [
            [5.0, 1.0, 45.0, 82.0],
            [10.0, 1.0, 35.0, 85.0],
            [15.0, 0.0, 68.0, 84.0],
            [50.0, 0.0, 76.0, 60.0],
            [80.0, 1.0, 22.0, 58.0],
            [12.0, 1.0, 42.0, 86.0],
            [20.0, 0.0, 64.0, 81.0],
            [100.0, 1.0, 80.0, 52.0],
        ]
        self._y = [1, 1, 1, 0, 0, 1, 1, 0]
        self.model.fit(np.array(self._X), np.array(self._y))

    def predict(self, amount_usd: float, side: str, rsi: float, smc_confidence: float) -> dict:
        side_num = 1.0 if side.upper() == "BUY" else 0.0
        features = np.array([[float(amount_usd), side_num, float(rsi), float(smc_confidence)]])
        win_prob = float(self.model.predict_proba(features)[0][1]) * 100.0
        size_multiplier = 1.0 if win_prob >= 65.0 else 0.5
        return {
            "agent": self.name,
            "win_probability": round(win_prob, 1),
            "size_multiplier": size_multiplier,
            "approved": win_prob >= 50.0,
        }

    def record_outcome(self, amount_usd: float, side: str, rsi: float, smc_confidence: float, won: bool):
        side_num = 1.0 if side.upper() == "BUY" else 0.0
        self._X.append([float(amount_usd), side_num, float(rsi), float(smc_confidence)])
        self._y.append(1 if won else 0)
        if len(self._X) > 200:
            self._X = self._X[-200:]
            self._y = self._y[-200:]
        self.model.fit(np.array(self._X), np.array(self._y))
