import base64
import pickle
from collections import deque
from datetime import datetime, timezone
from typing import Any, Deque, Dict, List, Optional
import numpy as np
from app.config.database import get_db, memory_rl_weights
from app.config.settings import (
    BASE_STAKE_USD,
    MAX_STAKE_USD,
    RISK_PER_TRADE_PCT,
    RL_DISCOUNT_GAMMA,
    RL_LEARNING_RATE,
)

DQN_ACTIONS: List[Dict[str, Any]] = [
    {"id": 0, "name": "SKIP_HOLD", "size_mult": 0.0},
    {"id": 1, "name": "DEFENSIVE_0.5X", "size_mult": 0.5},
    {"id": 2, "name": "STANDARD_1.0X", "size_mult": 1.0},
    {"id": 3, "name": "CONFIDENT_1.5X", "size_mult": 1.5},
    {"id": 4, "name": "CONVICTION_2.0X", "size_mult": 2.0},
]


def _leaky_relu(x: np.ndarray) -> np.ndarray:
    return np.where(x > 0.0, x, 0.05 * x)


def _leaky_relu_grad(x: np.ndarray) -> np.ndarray:
    return np.where(x > 0.0, 1.0, 0.05)


def _softmax(logits: np.ndarray) -> np.ndarray:
    shifted = logits - np.max(logits)
    exps = np.exp(np.clip(shifted, -20.0, 20.0))
    return exps / np.maximum(np.sum(exps), 1e-8)


class DeepRLActorCriticDQN:
    """
    Agente Profundo Dueling-DQN + Advantage Actor-Critic (A2C) Continuo conectado al balance real:
    - Calcula el riesgo base como porcentaje exacto del Equity real de la cuenta (RISK_PER_TRADE_PCT).
    - Escala el tamano de posicion segun politica RL + factor polimatematico (Kalman/Hurst/ELO/Fatiga).
    - Optimiza Stop Loss dinamico basado en ATR y Take Profit (R:B) por activo.
    """

    def __init__(self, state_dim: int = 41, hidden1: int = 64, hidden2: int = 32):
        self.state_dim = state_dim
        self.hidden1 = hidden1
        self.hidden2 = hidden2
        rng = np.random.default_rng(2026)

        self.w1 = rng.normal(0.0, np.sqrt(2.0 / state_dim), size=(state_dim, hidden1))
        self.b1 = np.zeros(hidden1, dtype=float)
        self.w2 = rng.normal(0.0, np.sqrt(2.0 / hidden1), size=(hidden1, hidden2))
        self.b2 = np.zeros(hidden2, dtype=float)

        self.w_actor_disc = rng.normal(0.0, 0.05, size=(hidden2, len(DQN_ACTIONS)))
        self.b_actor_disc = np.array([-0.2, 0.1, 0.4, 0.15, -0.1], dtype=float)

        self.w_actor_cont = rng.normal(0.0, 0.05, size=(hidden2, 3))
        self.b_actor_cont = np.array([0.0, 0.0, 0.15], dtype=float)

        self.w_critic = rng.normal(0.0, 0.05, size=(hidden2, 1))
        self.b_critic = np.zeros(1, dtype=float)

        self.w_q_adv = rng.normal(0.0, 0.05, size=(hidden2, len(DQN_ACTIONS)))
        self.b_q_adv = np.zeros(len(DQN_ACTIONS), dtype=float)

        self.replay_buffer: Deque[Dict[str, Any]] = deque(maxlen=5000)
        self.rl_steps: int = 0
        self.cumulative_reward: float = 0.0
        self.avg_advantage: float = 0.0
        self.asset_profiles: Dict[str, Dict[str, Any]] = {}

    def forward(self, state: np.ndarray) -> Dict[str, np.ndarray]:
        s = np.nan_to_num(state.reshape(-1), nan=0.0, posinf=3.0, neginf=-3.0)
        s = np.clip(s, -5.0, 5.0)
        z1 = s @ self.w1 + self.b1
        h1 = _leaky_relu(z1)
        z2 = h1 @ self.w2 + self.b2
        h2 = _leaky_relu(z2)

        logits = h2 @ self.w_actor_disc + self.b_actor_disc
        probs = _softmax(logits)

        cont_raw = h2 @ self.w_actor_cont + self.b_actor_cont
        pos_mult = 0.40 + 1.80 * (1.0 / (1.0 + np.exp(-np.clip(cont_raw[0], -10.0, 10.0))))
        sl_atr_mult = 1.10 + 2.10 * (1.0 / (1.0 + np.exp(-np.clip(cont_raw[1], -10.0, 10.0))))
        tp_rr_ratio = 1.30 + 2.20 * (1.0 / (1.0 + np.exp(-np.clip(cont_raw[2], -10.0, 10.0))))

        value = float((h2 @ self.w_critic + self.b_critic)[0])
        adv_q = h2 @ self.w_q_adv + self.b_q_adv
        q_values = value + (adv_q - np.mean(adv_q))

        return {
            "s": s,
            "z1": z1,
            "h1": h1,
            "z2": z2,
            "h2": h2,
            "probs": probs,
            "q_values": q_values,
            "value": value,
            "pos_mult": float(pos_mult),
            "sl_atr_mult": float(sl_atr_mult),
            "tp_rr_ratio": float(tp_rr_ratio),
        }

    def decide_execution_policy(
        self,
        state: np.ndarray,
        symbol: str,
        side: str,
        last_price: float,
        atr_value: float,
        ml_probability: float,
        account_equity_usd: float = 1000.0,
        poly_edge_factor: float = 1.0,
        environment: str = "PAPER",
        explore: bool = False,
    ) -> Dict[str, Any]:
        out = self.forward(state)
        probs = out["probs"]
        q_vals = out["q_values"]

        if explore and environment == "PAPER":
            action_id = int(np.random.choice(len(DQN_ACTIONS), p=probs))
        else:
            combined_scores = 0.55 * q_vals + 0.45 * np.log(np.maximum(probs, 1e-6))
            if ml_probability < 62.0 and environment == "LIVE":
                action_id = 0
            else:
                action_id = int(np.argmax(combined_scores))
                if action_id == 0 and ml_probability >= 78.0:
                    action_id = 2

        action_info = DQN_ACTIONS[action_id]
        raw_mult = 0.5 * action_info["size_mult"] + 0.5 * (out["pos_mult"] if action_id > 0 else 0.0)
        blended_mult = raw_mult * float(np.clip(poly_edge_factor, 0.45, 1.45))

        if environment == "LIVE":
            blended_mult = float(np.clip(blended_mult, 0.40, 1.65)) if action_id > 0 else 0.0
        else:
            blended_mult = float(np.clip(blended_mult, 0.40, 2.20)) if action_id > 0 else 0.0

        # Sizing Porcentual Real: riesgo = RISK_PER_TRADE_PCT% del Equity real; notional = riesgo * 10 (10% stop equiv.)
        equity = max(float(account_equity_usd), 50.0)
        pct_risk_usd = equity * (RISK_PER_TRADE_PCT / 100.0)
        dynamic_base_notional = max(BASE_STAKE_USD, pct_risk_usd * 10.0)
        stake_usd = round(float(np.clip(dynamic_base_notional * blended_mult, 0.0, MAX_STAKE_USD)), 2)

        sl_atr = round(out["sl_atr_mult"], 2)
        rr_opt = round(out["tp_rr_ratio"], 2)
        safe_atr = max(float(atr_value), float(last_price) * 0.0025)
        sl_distance = safe_atr * sl_atr
        tp_distance = sl_distance * rr_opt

        clean_side = "BUY" if str(side).upper() in ("BUY", "LONG") else "SELL"
        if clean_side == "BUY":
            stop_loss_price = round(last_price - sl_distance, 5)
            take_profit_price = round(last_price + tp_distance, 5)
        else:
            stop_loss_price = round(last_price + sl_distance, 5)
            take_profit_price = round(last_price - tp_distance, 5)

        decision = {
            "action_id": action_id,
            "action_name": action_info["name"],
            "should_execute": action_id > 0 and stake_usd >= 1.0,
            "account_equity_usd": round(equity, 2),
            "risk_pct_applied": round(RISK_PER_TRADE_PCT * blended_mult, 2),
            "position_multiplier": round(blended_mult, 2),
            "recommended_stake_usd": stake_usd,
            "sl_atr_multiplier": sl_atr,
            "optimal_rr_ratio": rr_opt,
            "stop_loss_price": stop_loss_price,
            "take_profit_price": take_profit_price,
            "state_value_v": round(out["value"], 3),
            "q_value_selected": round(float(q_vals[action_id]), 3),
            "policy_confidence_pct": round(float(probs[action_id]) * 100.0, 1),
        }
        self.asset_profiles[symbol] = {
            "symbol": symbol,
            "last_action": action_info["name"],
            "account_equity_usd": round(equity, 2),
            "recommended_stake_usd": stake_usd,
            "sl_atr_multiplier": sl_atr,
            "optimal_rr_ratio": rr_opt,
            "state_value_v": decision["state_value_v"],
            "updated_at": datetime.now(timezone.utc).isoformat(),
        }
        return decision

    def compute_risk_adjusted_reward(
        self,
        pnl_usd: float,
        stake_usd: float,
        mae_usd: float,
        rr_ratio: float,
        action_id: int,
    ) -> float:
        denom = max(float(stake_usd) * 0.15, 1.0)
        roi_norm = float(pnl_usd) / denom
        mae_penalty = 0.45 * (float(mae_usd) / denom)
        rr_bonus = 0.12 * (float(rr_ratio) - 1.5) if pnl_usd > 0 else 0.0
        reward = roi_norm - mae_penalty + rr_bonus
        if action_id == 0:
            reward = 0.05 if pnl_usd < 0 else -0.05
        return float(np.clip(reward, -4.0, 4.0))

    def train_step(
        self,
        state: np.ndarray,
        action_id: int,
        reward: float,
        next_state: Optional[np.ndarray] = None,
        lr: float = RL_LEARNING_RATE,
    ) -> Dict[str, float]:
        out = self.forward(state)
        next_v = self.forward(next_state)["value"] if next_state is not None else 0.0

        td_target = reward + RL_DISCOUNT_GAMMA * next_v
        advantage = float(np.clip(td_target - out["value"], -3.0, 3.0))

        h2, h1, s, probs = out["h2"], out["h1"], out["s"], out["probs"]

        grad_v = -advantage
        self.w_critic -= lr * np.outer(h2, np.array([grad_v]))
        self.b_critic -= lr * np.array([grad_v])

        q_err = float(np.clip(out["q_values"][action_id] - td_target, -3.0, 3.0))
        grad_q = np.zeros(len(DQN_ACTIONS), dtype=float)
        grad_q[action_id] = q_err
        self.w_q_adv -= lr * np.outer(h2, grad_q)
        self.b_q_adv -= lr * grad_q

        grad_logits = probs.copy()
        grad_logits[action_id] -= 1.0
        grad_logits *= advantage
        self.w_actor_disc -= lr * np.outer(h2, grad_logits)
        self.b_actor_disc -= lr * grad_logits

        grad_cont = np.array([
            -0.25 * advantage * (1.0 if action_id >= 2 else -0.5),
            0.20 * advantage if reward < 0 else -0.10 * advantage,
            -0.25 * advantage,
        ], dtype=float)
        self.w_actor_cont -= lr * np.outer(h2, grad_cont)
        self.b_actor_cont -= lr * grad_cont

        dh2 = (
            self.w_critic[:, 0] * grad_v
            + self.w_q_adv @ grad_q
            + self.w_actor_disc @ grad_logits
            + self.w_actor_cont @ grad_cont
        )
        dz2 = np.clip(dh2 * _leaky_relu_grad(out["z2"]), -2.0, 2.0)
        self.w2 -= (lr * 0.5) * np.outer(h1, dz2)
        self.b2 -= (lr * 0.5) * dz2

        dh1 = self.w2 @ dz2
        dz1 = np.clip(dh1 * _leaky_relu_grad(out["z1"]), -2.0, 2.0)
        self.w1 -= (lr * 0.25) * np.outer(s, dz1)
        self.b1 -= (lr * 0.25) * dz1

        self.rl_steps += 1
        self.cumulative_reward = round(self.cumulative_reward + reward, 3)
        self.avg_advantage = round(0.95 * self.avg_advantage + 0.05 * advantage, 4)
        return {"reward": round(reward, 3), "advantage": round(advantage, 3), "value_v": round(out["value"], 3)}

    def record_experience_and_learn(
        self,
        state: np.ndarray,
        action_id: int,
        pnl_usd: float,
        stake_usd: float,
        mae_usd: float,
        rr_ratio: float,
        next_state: Optional[np.ndarray] = None,
    ) -> Dict[str, float]:
        reward = self.compute_risk_adjusted_reward(pnl_usd, stake_usd, mae_usd, rr_ratio, action_id)
        self.replay_buffer.append({
            "state": state.reshape(-1).copy(),
            "action_id": int(action_id),
            "reward": reward,
            "next_state": next_state.reshape(-1).copy() if next_state is not None else None,
        })
        res = self.train_step(state, action_id, reward, next_state=next_state)

        if len(self.replay_buffer) >= 12:
            indices = np.random.choice(len(self.replay_buffer), size=min(8, len(self.replay_buffer)), replace=False)
            for idx in indices:
                exp = self.replay_buffer[int(idx)]
                self.train_step(
                    exp["state"],
                    exp["action_id"],
                    exp["reward"],
                    next_state=exp["next_state"],
                    lr=RL_LEARNING_RATE * 0.4,
                )
        return res


_RL_AGENT: Optional[DeepRLActorCriticDQN] = None


def get_rl_agent() -> DeepRLActorCriticDQN:
    global _RL_AGENT
    if _RL_AGENT is None:
        _RL_AGENT = DeepRLActorCriticDQN(state_dim=41)
    return _RL_AGENT


async def save_rl_weights_to_db() -> None:
    agent = get_rl_agent()
    try:
        blob = base64.b64encode(pickle.dumps(agent)).decode("ascii")
        doc = {
            "_id": "deep_rl_actor_critic_dqn_v6",
            "weights_b64": blob,
            "rl_steps": agent.rl_steps,
            "cumulative_reward": agent.cumulative_reward,
            "updated_at": datetime.now(timezone.utc),
        }
        db = get_db()
        if db is not None:
            await db.rl_weights.replace_one({"_id": "deep_rl_actor_critic_dqn_v6"}, doc, upsert=True)
        else:
            memory_rl_weights.update(doc)
    except Exception as exc:
        print(f"[RL] Aviso guardando pesos Actor-Critic/DQN: {exc}")


async def load_rl_weights_from_db() -> bool:
    global _RL_AGENT
    get_rl_agent()
    try:
        db = get_db()
        doc = None
        if db is not None:
            doc = await db.rl_weights.find_one({"_id": "deep_rl_actor_critic_dqn_v6"})
        elif memory_rl_weights.get("weights_b64"):
            doc = memory_rl_weights
        if doc and doc.get("weights_b64"):
            loaded = pickle.loads(base64.b64decode(doc["weights_b64"].encode("ascii")))
            if isinstance(loaded, DeepRLActorCriticDQN):
                _RL_AGENT = loaded
                return True
    except Exception as exc:
        print(f"[RL] Aviso cargando pesos Actor-Critic/DQN: {exc}")
    return False


def get_rl_summary() -> Dict[str, Any]:
    agent = get_rl_agent()
    return {
        "algorithm": "Dueling DQN + Advantage Actor-Critic (A2C) + Equity % Sizing",
        "rl_training_steps": agent.rl_steps,
        "replay_buffer_size": len(agent.replay_buffer),
        "cumulative_risk_reward": agent.cumulative_reward,
        "avg_td_advantage": agent.avg_advantage,
        "asset_policies": list(agent.asset_profiles.values()),
    }
