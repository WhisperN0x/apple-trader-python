import numpy as np
import pandas as pd
from typing import Any, Dict, List
from sklearn.ensemble import RandomForestClassifier
from sklearn.neural_network import MLPClassifier
from sklearn.preprocessing import StandardScaler


class NeuralMLEngine:
    def __init__(self):
        self.scaler = StandardScaler()
        self.mlp = MLPClassifier(hidden_layer_sizes=(32, 16), activation="relu", max_iter=350, random_state=42)
        self.rf = RandomForestClassifier(n_estimators=60, max_depth=6, random_state=42)
        self.is_trained = False
        self._bootstrap_prior_knowledge()

    def _bootstrap_prior_knowledge(self):
        rng = np.random.default_rng(42)
        n = 180
        rsi = rng.uniform(20, 80, n)
        momentum = rng.normal(0, 1.2, n)
        volatility = rng.uniform(0.1, 2.5, n)
        smc_score = rng.uniform(0.3, 1.0, n)
        pattern_mn = rng.integers(0, 2, n)
        X = np.column_stack([rsi, momentum, volatility, smc_score, pattern_mn])
        y = ((smc_score > 0.62) & ((rsi < 38) | (rsi > 62) | (pattern_mn == 1))).astype(int)
        X_scaled = self.scaler.fit_transform(X)
        self.mlp.fit(X_scaled, y)
        self.rf.fit(X_scaled, y)
        self.is_trained = True

    def extract_features(self, candles: List[Dict[str, Any]]) -> Dict[str, Any]:
        df = pd.DataFrame(candles)
        closes = df["close"].astype(float)
        highs = df["high"].astype(float)
        lows = df["low"].astype(float)

        delta = closes.diff().fillna(0.0)
        gain = delta.clip(lower=0).rolling(14, min_periods=1).mean()
        loss = (-delta.clip(upper=0)).rolling(14, min_periods=1).mean()
        rs = gain / (loss + 1e-9)
        rsi = float((100 - (100 / (1 + rs))).iloc[-1])

        ema_fast = float(closes.ewm(span=9, adjust=False).mean().iloc[-1])
        ema_slow = float(closes.ewm(span=21, adjust=False).mean().iloc[-1])
        momentum = ((ema_fast - ema_slow) / (ema_slow + 1e-9)) * 100.0
        volatility = float(((highs - lows) / (closes + 1e-9)).tail(14).mean() * 100.0)

        recent_high = float(highs.tail(20).max())
        recent_low = float(lows.tail(20).min())
        last_close = float(closes.iloc[-1])
        range_pos = (last_close - recent_low) / (recent_high - recent_low + 1e-9)

        pattern = "NEUTRAL"
        side = "HOLD"
        smc_score = 0.55

        if range_pos <= 0.32 or rsi <= 36:
            pattern = "PATRON_N_OB_ALCISTA"
            side = "BUY"
            smc_score = 0.78
        elif range_pos >= 0.68 or rsi >= 64:
            pattern = "PATRON_M_LIQUIDEZ_BAJISTA"
            side = "SELL"
            smc_score = 0.77
        elif ema_fast > ema_slow and momentum > 0.04:
            pattern = "BOS_CONTINUACION_ALCISTA"
            side = "BUY"
            smc_score = 0.69
        elif ema_fast < ema_slow and momentum < -0.04:
            pattern = "CHOCH_CONTINUACION_BAJISTA"
            side = "SELL"
            smc_score = 0.69

        pattern_flag = 1.0 if "PATRON" in pattern else 0.0
        vec = np.array([[rsi, momentum, volatility, smc_score, pattern_flag]], dtype=float)
        vec_scaled = self.scaler.transform(vec)
        prob_mlp = float(self.mlp.predict_proba(vec_scaled)[0][1])
        prob_rf = float(self.rf.predict_proba(vec_scaled)[0][1])
        hybrid_prob = round(0.55 * prob_mlp + 0.45 * prob_rf, 4)

        return {
            "last_price": last_close,
            "rsi": round(rsi, 2),
            "momentum": round(momentum, 4),
            "volatility_pct": round(volatility, 4),
            "pattern": pattern,
            "side": side,
            "smc_score": smc_score,
            "mlp_probability": round(prob_mlp, 4),
            "rf_probability": round(prob_rf, 4),
            "hybrid_confidence": hybrid_prob,
            "trend_label": "Alcista" if ema_fast >= ema_slow else "Bajista",
        }


neural_engine = NeuralMLEngine()
