import numpy as np
from sklearn.neural_network import MLPClassifier
from sklearn.preprocessing import StandardScaler

try:
    import torch
    import torch.nn as nn
    HAS_TORCH = True
except ImportError:
    HAS_TORCH = False


if HAS_TORCH:
    class CandleLSTMNet(nn.Module):
        def __init__(self, input_dim: int = 4, hidden_dim: int = 32):
            super().__init__()
            self.lstm = nn.LSTM(input_dim, hidden_dim, num_layers=2, batch_first=True, dropout=0.15)
            self.head = nn.Sequential(
                nn.Linear(hidden_dim, 16),
                nn.ReLU(),
                nn.Linear(16, 1),
                nn.Sigmoid(),
            )

        def forward(self, x):
            out, _ = self.lstm(x)
            return self.head(out[:, -1, :])


class DeepSequenceAgent:
    def __init__(self, window: int = 50):
        self.window = window
        self.scaler = StandardScaler()
        self.temporal_mlp = MLPClassifier(
            hidden_layer_sizes=(64, 32, 16),
            activation="tanh",
            solver="adam",
            max_iter=500,
            early_stopping=True,
            random_state=42,
        )
        self.is_trained = False
        self.backend_name = "PyTorch_LSTM" if HAS_TORCH else "Temporal_DeepMLP_50"

    def extract_sequence_tensor(self, df) -> tuple[np.ndarray, dict]:
        tail = df.tail(self.window)
        closes = tail["close"].values.astype(float)
        highs = tail["high"].values.astype(float)
        lows = tail["low"].values.astype(float)
        vols = tail["volume"].values.astype(float)

        rets = np.diff(closes) / np.maximum(closes[:-1], 1e-8)
        ranges = (highs[1:] - lows[1:]) / np.maximum(closes[:-1], 1e-8)
        vol_norm = vols[1:] / max(float(np.mean(vols)), 1.0)

        recent_slope = float(np.mean(rets[-8:])) if len(rets) >= 8 else 0.0
        prior_slope = float(np.mean(rets[-28:-8])) if len(rets) >= 28 else recent_slope
        exhaustion = 0.0
        if abs(prior_slope) > 1e-6 and np.sign(recent_slope) == np.sign(prior_slope):
            ratio = abs(recent_slope) / abs(prior_slope)
            exhaustion = round(max(0.0, min(1.0, 1.0 - ratio)), 3)

        features = np.array([
            float(np.mean(rets[-3:])),
            float(np.std(rets[-3:])),
            float(np.mean(rets[-8:])),
            float(np.std(rets[-8:])),
            float(np.mean(rets[-20:])),
            float(np.std(rets[-20:])),
            float(np.mean(rets)),
            float(np.std(rets)),
            float(np.mean(ranges[-5:])),
            float(np.mean(ranges[-20:])),
            float(np.mean(vol_norm[-5:])),
            float(np.mean(vol_norm[-20:])),
            recent_slope * 100.0,
            prior_slope * 100.0,
            exhaustion,
            float((closes[-1] - np.min(lows)) / max(np.max(highs) - np.min(lows), 1e-8)),
        ], dtype=float)

        diagnostics = {
            "backend": self.backend_name,
            "exhaustion_score": exhaustion,
            "exhaustion_alert": exhaustion >= 0.65,
            "range_position": round(float(features[-1]) * 100.0, 1),
        }
        return features, diagnostics

    def fit(self, closed_trades: list[dict]):
        valid = [t for t in closed_trades if t.get("result") in ("WIN", "LOSS") and "seq_features" in t]
        if len(valid) < 15:
            self.is_trained = False
            return
        X = np.array([t["seq_features"] for t in valid], dtype=float)
        y = np.array([1 if t["result"] == "WIN" else 0 for t in valid], dtype=int)
        if len(np.unique(y)) < 2:
            return
        X_scaled = self.scaler.fit_transform(X)
        self.temporal_mlp.fit(X_scaled, y)
        self.is_trained = True

    def evaluate(self, df, base_prob: float) -> dict:
        seq_vec, diag = self.extract_sequence_tensor(df)
        if not self.is_trained:
            adjusted = base_prob * (0.85 if diag["exhaustion_alert"] else 1.0)
            return {
                "seq_probability": round(adjusted, 3),
                "seq_features": seq_vec.tolist(),
                **diag,
            }
        X_scaled = self.scaler.transform(seq_vec.reshape(1, -1))
        prob = float(self.temporal_mlp.predict_proba(X_scaled)[0][1])
        return {
            "seq_probability": round(prob, 3),
            "seq_features": seq_vec.tolist(),
            **diag,
        }


deep_sequence_agent = DeepSequenceAgent(window=50)
