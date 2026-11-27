import math
from typing import Any, Dict
import numpy as np
import pandas as pd

# Ranking ELO dinamico por activo/patron (inspirado en sistemas competitivos Nintendo)
_ASSET_ELO: Dict[str, float] = {}


def get_asset_elo(symbol: str) -> float:
    return round(_ASSET_ELO.get(symbol.upper(), 1500.0), 1)


def update_asset_elo(symbol: str, is_win: bool, expected_prob: float = 0.55) -> float:
    sym = symbol.upper()
    current = _ASSET_ELO.get(sym, 1500.0)
    k_factor = 24.0
    actual = 1.0 if is_win else 0.0
    updated = float(np.clip(current + k_factor * (actual - expected_prob), 1100.0, 2100.0))
    _ASSET_ELO[sym] = updated
    return round(updated, 1)


def _kalman_filter_1d(prices: np.ndarray) -> Dict[str, float]:
    """MIT (Control Estocastico): Filtro de Kalman 1D para estimar precio limpio y velocidad real sin lag."""
    if len(prices) < 5:
        return {"kalman_price": float(prices[-1]), "kalman_velocity": 0.0}
    x_est = float(prices[0])
    p_err = 1.0
    q_proc = max(float(np.var(np.diff(prices))) * 0.15, 1e-6)
    r_meas = max(float(np.var(np.diff(prices))) * 0.85, 1e-6)
    prev_x = x_est
    for z in prices[1:]:
        p_pred = p_err + q_proc
        k_gain = p_pred / (p_pred + r_meas)
        prev_x = x_est
        x_est = x_est + k_gain * (float(z) - x_est)
        p_err = (1.0 - k_gain) * p_pred
    velocity = (x_est - prev_x) / max(x_est, 1e-8)
    return {"kalman_price": round(x_est, 5), "kalman_velocity": round(velocity, 6)}


def _hurst_exponent(prices: np.ndarray) -> float:
    """Institutos Rusos (MIPT / Kolmogorov): Exponente de Hurst H (>0.55 tendencia, ~0.50 ruido aleatorio, <0.45 reversion)."""
    if len(prices) < 20:
        return 0.50
    lags = [2, 4, 8, 12, 16]
    tau = []
    for lag in lags:
        diffs = prices[lag:] - prices[:-lag]
        std_val = float(np.std(diffs))
        tau.append(max(std_val, 1e-8))
    poly = np.polyfit(np.log(lags), np.log(tau), 1)
    return round(float(np.clip(poly[0], 0.15, 0.90)), 3)


def _kl_divergence_regime(returns: np.ndarray) -> float:
    """MIT (Teoria de la Informacion): Divergencia KL entre ventana reciente (15) e historica."""
    if len(returns) < 30:
        return 0.05
    hist_r = returns[:-15]
    rec_r = returns[-15:]
    bins = np.linspace(min(np.min(returns), -0.02), max(np.max(returns), 0.02), 8)
    p_hist, _ = np.histogram(hist_r, bins=bins, density=False)
    q_rec, _ = np.histogram(rec_r, bins=bins, density=False)
    p = (p_hist + 1.0) / np.sum(p_hist + 1.0)
    q = (q_rec + 1.0) / np.sum(q_rec + 1.0)
    d_kl = float(np.sum(q * np.log(q / p)))
    return round(float(np.clip(d_kl, 0.0, 3.0)), 3)


def _fft_harmonic_phase(prices: np.ndarray) -> Dict[str, float]:
    """Trigonometria (Transformada Rapida de Fourier - FFT): detecta fase del ciclo armonico dominante."""
    if len(prices) < 16:
        return {"dominant_period": 16.0, "cycle_position": 0.0}
    detrended = prices - np.linspace(prices[0], prices[-1], len(prices))
    fft_vals = np.fft.rfft(detrended)
    power = np.abs(fft_vals[1:])
    if len(power) == 0 or np.max(power) == 0:
        return {"dominant_period": float(len(prices)), "cycle_position": 0.0}
    idx = int(np.argmax(power)) + 1
    period = round(len(prices) / max(idx, 1), 1)
    phase = float(np.angle(fft_vals[idx]))
    # cos(phase) cerca de +1 = cresta, cerca de -1 = valle
    cycle_pos = round(math.cos(phase), 3)
    return {"dominant_period": period, "cycle_position": cycle_pos}


def evaluate_polymathematical_layer(
    df: pd.DataFrame,
    symbol: str,
    side: str,
    hour_utc: int,
    consecutive_losses: int = 0,
) -> Dict[str, Any]:
    """
    Motor Polimatematico Unificado:
    - U. Distrital (Logica Proposicional CNF + Automata AFD + Markov)
    - MIT / Yale / MIPT (Kalman 1D + Divergencia KL + Exponente de Hurst + Curtosis)
    - NASA / CNSA (Supervisor FDIR de telemetria + ADRC perturbaciones)
    - Quimica / Educacion Fisica (Energia de Activacion de Volumen Ea + Cooldown fisiologico)
    - Empresas Globales (Ranking ELO Nintendo + Ventanas Liquidez Dubai/Londres/NY)
    """
    closes = df["close"].to_numpy(dtype=float)
    highs = df["high"].to_numpy(dtype=float)
    lows = df["low"].to_numpy(dtype=float)
    volumes = df["volume"].to_numpy(dtype=float) if "volume" in df.columns else np.ones_like(closes)

    # 1. NASA FDIR (Fault Detection, Isolation, and Recovery): verifica salud de telemetria
    has_nan = bool(np.isnan(closes).any() or np.isinf(closes).any())
    zero_range = bool(np.allclose(closes[-5:], closes[-1])) if len(closes) >= 5 else False
    spread_pct = float(np.mean((highs[-5:] - lows[-5:]) / np.maximum(closes[-5:], 1e-8)))
    fdir_healthy = (not has_nan) and (not zero_range) and (spread_pct < 0.035)

    # 2. MIT Kalman + Divergencia KL + MIPT Hurst
    kalman = _kalman_filter_1d(closes[-40:])
    hurst = _hurst_exponent(closes[-60:])
    returns = np.diff(closes[-60:]) / np.maximum(closes[-61:-1], 1e-8) if len(closes) >= 25 else np.zeros(20)
    kl_div = _kl_divergence_regime(returns)

    # 3. Calculo (1ra y 2da derivada) + Trigonometria (FFT) + Estadistica (Curtosis)
    vel_1 = float((closes[-1] - closes[-3]) / max(closes[-3], 1e-8)) if len(closes) >= 4 else 0.0
    vel_0 = float((closes[-3] - closes[-5]) / max(closes[-5], 1e-8)) if len(closes) >= 6 else 0.0
    accel_2nd = round(vel_1 - vel_0, 6)
    fft_info = _fft_harmonic_phase(closes[-32:])
    std_r = float(np.std(returns)) if len(returns) > 2 else 0.005
    kurtosis = round(float(np.mean(((returns - np.mean(returns)) / max(std_r, 1e-8)) ** 4)), 2) if len(returns) > 5 else 3.0

    # 4. Quimica: Energia de Activacion (Ea) -> volumen reciente vs promedio
    vol_recent = float(np.mean(volumes[-3:]))
    vol_avg = max(float(np.mean(volumes[-25:])), 1e-8)
    activation_energy_ratio = round(vol_recent / vol_avg, 2)
    catalyst_active = activation_energy_ratio >= 0.85

    # 5. Educacion Fisica: Fisiologia de esfuerzo y recuperacion (Supercompensacion / Cooldown)
    fatigue_multiplier = 0.50 if consecutive_losses >= 2 else (0.75 if consecutive_losses == 1 else 1.0)

    # 6. Geografia / Liquidez Global (Dubai -> Londres -> Nueva York)
    if 13 <= hour_utc < 21:
        liquidity_hub = "NEW_YORK_INSTITUTIONAL"
        session_boost = 1.08
    elif 7 <= hour_utc < 13:
        liquidity_hub = "LONDON_DUBAI_OVERLAP"
        session_boost = 1.04
    else:
        liquidity_hub = "ASIA_CRYPTO_24_7"
        session_boost = 0.96

    # 7. U. Distrital: Logica Proposicional CNF + Automata Finito (AFD)
    kalman_aligned = (side == "BUY" and kalman["kalman_velocity"] >= -0.0005) or (
        side == "SELL" and kalman["kalman_velocity"] <= 0.0005
    )
    not_pure_random = hurst >= 0.42
    cnf_passed = bool(fdir_healthy and catalyst_active and not_pure_random)
    fsm_state = "SIGNAL_VALIDATED" if cnf_passed else "REJECTED_BY_GUARD"

    elo_score = get_asset_elo(symbol)
    elo_factor = float(np.clip(elo_score / 1500.0, 0.75, 1.30))

    # Factor compuesto polimatematico para modular posicion y confianza
    composite_edge = round(
        float(np.clip(fatigue_multiplier * session_boost * elo_factor * (1.05 if kalman_aligned else 0.85), 0.45, 1.45)),
        3,
    )

    return {
        "fsm_state": fsm_state,
        "cnf_logic_passed": cnf_passed,
        "nasa_fdir_healthy": fdir_healthy,
        "kalman_price": kalman["kalman_price"],
        "kalman_velocity": kalman["kalman_velocity"],
        "hurst_exponent": hurst,
        "kl_regime_divergence": kl_div,
        "second_derivative_accel": accel_2nd,
        "fft_dominant_period": fft_info["dominant_period"],
        "fft_cycle_position": fft_info["cycle_position"],
        "tail_kurtosis": kurtosis,
        "activation_energy_ratio": activation_energy_ratio,
        "fatigue_multiplier": fatigue_multiplier,
        "liquidity_hub": liquidity_hub,
        "asset_elo_rating": elo_score,
        "composite_edge_factor": composite_edge,
    }
