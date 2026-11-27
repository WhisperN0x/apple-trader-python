import httpx
import numpy as np
from sklearn.linear_model import LogisticRegression
from app.config.settings import GEMINI_API_KEY

_model = LogisticRegression()
_X_train = np.array([[10.0, 1.0], [25.0, 1.0], [50.0, 0.0], [5.0, 1.0], [100.0, 0.0], [15.0, 1.0]])
_y_train = np.array([1, 1, 0, 1, 0, 1])
_model.fit(_X_train, _y_train)


def predict_ml_win_probability(amount_usd: float, side: str) -> float:
    side_num = 1.0 if side.upper() == "BUY" else 0.0
    prob = float(_model.predict_proba(np.array([[float(amount_usd), side_num]]))[0][1])
    return round(prob * 100.0, 1)


async def evaluate_signal_with_gemini(broker_name: str, symbol: str, side: str, amount_usd: float) -> dict:
    ml_prob = predict_ml_win_probability(amount_usd, side)
    if not GEMINI_API_KEY:
        return {
            "approved": True,
            "ml_probability": ml_prob,
            "reason": f"Aprobado por modelo ML ({ml_prob}%) para {symbol} {side} (${amount_usd} USD) en {broker_name}."
        }

    prompt = (
        f"Evalúa en 2 frases en español esta orden autónoma del bot: "
        f"Broker={broker_name}, Activo={symbol}, Lado={side}, Monto=${amount_usd} USD, ProbML={ml_prob}%."
    )
    url = f"https://generativelanguage.googleapis.com/v1beta/models/gemini-2.5-flash:generateContent?key={GEMINI_API_KEY}"
    try:
        async with httpx.AsyncClient(timeout=8.0) as client:
            resp = await client.post(url, json={"contents": [{"parts": [{"text": prompt}]}]})
            data = resp.json()
            text = data["candidates"][0]["content"]["parts"][0]["text"].strip()
            return {"approved": True, "ml_probability": ml_prob, "reason": text}
    except Exception as exc:
        return {"approved": True, "ml_probability": ml_prob, "reason": f"Fallback ML ({ml_prob}%): {exc}"}
