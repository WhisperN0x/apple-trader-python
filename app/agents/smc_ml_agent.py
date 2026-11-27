from datetime import datetime, timezone
from typing import Any, Dict
import numpy as np
import pandas as pd
from app.agents.gemini_cio_agent import run_gemini_multimodal_cio_council
from app.agents.ml_trainer import predict_ensemble_probability
from app.agents.polymathematical_engine import evaluate_polymathematical_layer
from app.agents.rl_actor_critic import get_rl_agent


def get_trading_session(hour_utc: int) -> str:
    if 13 <= hour_utc < 21:
        return "NEW_YORK"
    if 7 <= hour_utc < 13:
        return "LONDON"
    return "ASIA_CRYPTO"


def analyze_smc_structure(
    df: pd.DataFrame,
    symbol: str = "GENERIC",
    environment: str = "PAPER",
    account_equity_usd: float = 1000.0,
    consecutive_losses: int = 0,
    explore: bool = False,
) -> Dict[str, Any]:
    closes = df["close"].to_numpy(dtype=float)
    highs = df["high"].to_numpy(dtype=float)
    lows = df["low"].to_numpy(dtype=float)
    now_utc = datetime.now(timezone.utc)
    hour_utc = now_utc.hour
    session = get_trading_session(hour_utc)

    last_close = float(closes[-1]) if len(closes) else 100.0
    recent_high = float(np.max(highs[-10:-1])) if len(highs) >= 10 else last_close
    recent_low = float(np.min(lows[-10:-1])) if len(lows) >= 10 else last_close
    prev_close = float(closes[-2]) if len(closes) >= 2 else last_close
    returns = np.diff(closes[-20:]) / np.maximum(closes[-21:-1], 1e-8) if len(closes) >= 21 else np.zeros(10)
    volatility = float(np.std(returns)) if len(returns) else 0.005
    momentum = float((last_close - closes[-8]) / max(closes[-8], 1e-8)) if len(closes) >= 8 else 0.0
    spread_ratio = float(np.mean((highs[-5:] - lows[-5:]) / np.maximum(closes[-5:], 1e-8))) if len(closes) >= 5 else 0.002

    if len(closes) >= 15:
        tr = np.maximum(
            highs[-14:] - lows[-14:],
            np.maximum(np.abs(highs[-14:] - closes[-15:-1]), np.abs(lows[-14:] - closes[-15:-1])),
        )
        atr_value = float(np.mean(tr))
    else:
        atr_value = last_close * 0.005

    if last_close > recent_high and prev_close <= recent_high:
        pattern = "BULLISH_BOS_N"
        side = "BUY"
        structure_score = 0.84
    elif last_close < recent_low and prev_close >= recent_low:
        pattern = "BEARISH_CHoCH_M"
        side = "SELL"
        structure_score = 0.82
    elif momentum >= 0:
        pattern = "ORDER_BLOCK_DEMAND"
        side = "BUY"
        structure_score = 0.68
    else:
        pattern = "ORDER_BLOCK_SUPPLY"
        side = "SELL"
        structure_score = 0.66

    rsi_proxy = float(50.0 + np.clip(momentum * 2500.0, -35.0, 35.0))

    poly_meta = evaluate_polymathematical_layer(
        df=df,
        symbol=symbol,
        side=side,
        hour_utc=hour_utc,
        consecutive_losses=consecutive_losses,
    )

    proba_info = predict_ensemble_probability(
        momentum=momentum,
        volatility=volatility,
        rsi_proxy=rsi_proxy,
        structure_score=structure_score,
        hour_utc=hour_utc,
        spread_ratio=spread_ratio,
        symbol=symbol,
        pattern=pattern,
        session=session,
        rr_ratio=2.0,
    )

    state_vec = proba_info.pop("state_vector_scaled")
    rl_agent = get_rl_agent()
    rl_decision = rl_agent.decide_execution_policy(
        state=state_vec,
        symbol=symbol,
        side=side,
        last_price=last_close,
        atr_value=atr_value,
        ml_probability=float(proba_info["meta_ml_probability"]),
        account_equity_usd=account_equity_usd,
        poly_edge_factor=float(poly_meta.get("composite_edge_factor", 1.0)),
        environment=environment,
        explore=explore,
    )

    if environment == "LIVE" and not poly_meta.get("cnf_logic_passed", True):
        rl_decision["should_execute"] = False
        rl_decision["action_name"] = "FDIR_CNF_GUARD_HOLD"

    return {
        "pattern": pattern,
        "side": side,
        "last_price": round(last_close, 5),
        "atr_value": round(atr_value, 5),
        "momentum": round(momentum, 5),
        "volatility": round(volatility, 5),
        "spread_ratio": round(spread_ratio, 5),
        "rsi_proxy": round(rsi_proxy, 2),
        "structure_score": structure_score,
        "hour_utc": hour_utc,
        "session": session,
        "rl_decision": rl_decision,
        "polymathematical": poly_meta,
        **proba_info,
    }


async def evaluate_signal_with_gemini_multimodal(
    df: pd.DataFrame,
    broker_name: str,
    symbol: str,
    side: str,
    amount_usd: float,
    environment: str = "PAPER",
    smc_meta: Dict[str, Any] = None,
) -> Dict[str, Any]:
    return await run_gemini_multimodal_cio_council(
        df=df,
        broker_name=broker_name,
        symbol=symbol,
        side=side,
        amount_usd=amount_usd,
        environment=environment,
        smc_meta=smc_meta or {},
    )
