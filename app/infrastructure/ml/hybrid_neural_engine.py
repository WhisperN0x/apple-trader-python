import numpy as np
import pandas as pd
from typing import List
from sklearn.ensemble import RandomForestClassifier
from sklearn.neural_network import MLPClassifier
from sklearn.preprocessing import StandardScaler

from app.domain.functional_core import compute_protection_levels
from app.domain.models import Candle, NeuralSignal, RiskParameters, TradeSide
from app.domain.ports import NeuralInferencePort


class HybridNeuralEngine(NeuralInferencePort):
    def __init__(self):
        self._scaler = StandardScaler()
        self._mlp = MLPClassifier(hidden_layer_sizes=(32, 16), activation="relu", max_iter=350, random_state=42)
        self._rf = RandomForestClassifier(n_estimators=60, max_depth=6, random_state=42)
        self._fit_prior_weights()

    def _fit_prior_weights(self) -> None:
        rng = np.random.default_rng(42)
        n = 180
        rsi = rng.uniform(20, 80, n)
        momentum = rng.normal(0, 1.2, n)
        volatility = rng.uniform(0.1, 2.5, n)
        smc_score = rng.uniform(0.3, 1.0, n)
        pattern_mn = rng.integers(0, 2, n)
        X = np.column_stack([rsi, momentum, volatility, smc_score, pattern_mn])
        y = ((smc_score > 0.62) & ((rsi < 38) | (rsi > 62) | (pattern_mn == 1))).astype(int)
        X_scaled = self._scaler.fit_transform(X)
        self._mlp.fit(X_scaled, y)
        self._rf.fit(X_scaled, y)

    def analyze_market(self, symbol: str, candles: List[Candle], risk: RiskParameters) -> NeuralSignal:
        df = pd.DataFrame([{"o": c.open, "h": c.high, "l": c.low, "c": c.close} for c in candles])
        closes = df["c"].astype(float)
        highs = df["h"].astype(float)
        lows = df["l"].astype(float)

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
        side = TradeSide.HOLD
        smc_score = 0.55

        if range_pos <= 0.32 or rsi <= 36:
            pattern = "PATRON_N_OB_ALCISTA"
            side = TradeSide.BUY
            smc_score = 0.78
        elif range_pos >= 0.68 or rsi >= 64:
            pattern = "PATRON_M_LIQUIDEZ_BAJISTA"
            side = TradeSide.SELL
            smc_score = 0.77
        elif ema_fast > ema_slow and momentum > 0.04:
            pattern = "BOS_ALCISTA"
            side = TradeSide.BUY
            smc_score = 0.69
        elif ema_fast < ema_slow and momentum < -0.04:
            pattern = "CHOCH_BAJISTA"
            side = TradeSide.SELL
            smc_score = 0.69

        pattern_flag = 1.0 if "PATRON" in pattern else 0.0
        vec = np.array([[rsi, momentum, volatility, smc_score, pattern_flag]], dtype=float)
        vec_scaled = self._scaler.transform(vec)
        prob_mlp = float(self._mlp.predict_proba(vec_scaled)[0][1])
        prob_rf = float(self._rf.predict_proba(vec_scaled)[0][1])
        hybrid_prob = round(0.55 * prob_mlp + 0.45 * prob_rf, 4)

        stop_loss, take_profit = compute_protection_levels(last_close, side, risk)

        return NeuralSignal(
            symbol=symbol,
            last_price=last_close,
            rsi=round(rsi, 2),
            pattern=pattern,
            side=side,
            hybrid_confidence=hybrid_prob,
            trend_label="Alcista" if ema_fast >= ema_slow else "Bajista",
            stop_loss=stop_loss,
            take_profit=take_profit,
        )
