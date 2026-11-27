from datetime import datetime, timezone
from typing import Any, Dict, List
import httpx
from app.config.database import get_db, memory_postmortems, memory_trades
from app.config.settings import GEMINI_API_KEY, GEMINI_DEEP_MODEL, GEMINI_FAST_MODEL
from app.config.state_store import append_copilot_turn, get_copilot_history


async def _fetch_recent_trades(limit: int = 40) -> List[Dict[str, Any]]:
    db = get_db()
    if db is not None:
        docs: List[Dict[str, Any]] = []
        cursor = db.trades.find().sort("created_at", -1).limit(limit)
        async for doc in cursor:
            doc["_id"] = str(doc["_id"])
            docs.append(doc)
        return docs
    return list(memory_trades[:limit])


async def generate_gemini_postmortem() -> Dict[str, Any]:
    trades = await _fetch_recent_trades(limit=60)
    losses = [t for t in trades if str(t.get("outcome", "")).upper() == "LOSS" or float(t.get("pnl_usd", 0.0) or 0.0) < 0]
    wins = [t for t in trades if str(t.get("outcome", "")).upper() == "WIN" or float(t.get("pnl_usd", 0.0) or 0.0) > 0]

    compact_losses = [
        {
            "symbol": t.get("symbol"),
            "side": t.get("side"),
            "env": t.get("environment"),
            "pattern": t.get("pattern"),
            "hour_utc": t.get("hour_utc"),
            "ml_prob": t.get("ml_probability"),
            "pnl_usd": t.get("pnl_usd"),
            "hurst": (t.get("polymathematical") or {}).get("hurst_exponent"),
            "kl_div": (t.get("polymathematical") or {}).get("kl_regime_divergence"),
        }
        for t in losses[:15]
    ]

    now = datetime.now(timezone.utc)
    if not GEMINI_API_KEY:
        diagnosis = (
            f"Post-Mortem local ({now.strftime('%Y-%m-%d')}): {len(wins)} WIN vs {len(losses)} LOSS analizadas. "
            f"Mantener filtro de Exponente de Hurst >= 0.45 y prioridad en sesiones Londres/NY."
        )
    else:
        prompt = (
            f"Eres el Director Cuantitativo de Apple Trader. Analiza estas operaciones recientes "
            f"(Total={len(trades)}, WIN={len(wins)}, LOSS={len(losses)}). Muestra de perdidas: {compact_losses}. "
            f"Redacta un diagnostico accionable de maximo 4 lineas en espanol identificando patrones de fallo "
            f"(horarios, activos, Hurst bajo o Divergencia KL alta) y ajustes concretos de umbral."
        )
        url = f"https://generativelanguage.googleapis.com/v1beta/models/{GEMINI_DEEP_MODEL}:generateContent?key={GEMINI_API_KEY}"
        diagnosis = ""
        try:
            async with httpx.AsyncClient(timeout=12.0) as client:
                resp = await client.post(url, json={"contents": [{"parts": [{"text": prompt}]}]})
                if resp.status_code == 200:
                    data = resp.json()
                    diagnosis = (
                        data.get("candidates", [{}])[0]
                        .get("content", {})
                        .get("parts", [{}])[0]
                        .get("text", "")
                        .strip()
                    )
        except Exception:
            pass
        if not diagnosis:
            diagnosis = f"Post-Mortem ({now.strftime('%Y-%m-%d')}): {len(wins)} WIN, {len(losses)} LOSS. Revisar activos con Hurst < 0.48."

    record = {
        "created_at": now.isoformat(),
        "wins_analyzed": len(wins),
        "losses_analyzed": len(losses),
        "diagnosis": diagnosis,
    }
    db = get_db()
    if db is not None:
        await db.postmortems.insert_one({**record})
    else:
        memory_postmortems.insert(0, record)
    return record


async def ask_gemini_copilot(question: str, system_snapshot: Dict[str, Any]) -> Dict[str, Any]:
    clean_q = (question or "").strip() or "Resume el estado actual de riesgo, ML y Deep RL del sistema."
    history = await get_copilot_history()

    if not GEMINI_API_KEY:
        pnl = system_snapshot.get("pnl") or {}
        ans = (
            f"Estado actual: PnL LIVE=${pnl.get('live_daily_pnl_usd', 0):.2f} USD | "
            f"Piso Trailing Profit Lock=${pnl.get('locked_profit_floor_usd', 0):.2f} USD | "
            f"Auto-Trade={'ON' if system_snapshot.get('auto_trade_enabled') else 'OFF'}. "
            f"Configura GEMINI_API_KEY en Render para activar razonamiento conversacional completo."
        )
        await append_copilot_turn(clean_q, ans)
        return {"answer": ans, "model_used": "local-telemetry-fallback"}

    prompt = (
        f"Eres el Copiloto Cuantitativo IA de Apple Trader v6.6. Responde en espanol claro, directo y accionable "
        f"basandote en esta telemetria real persistida del sistema:
{system_snapshot}

"
        f"Historial reciente del chat:
{history[-4:]}

"
        f"Pregunta del trader: {clean_q}"
    )
    url = f"https://generativelanguage.googleapis.com/v1beta/models/{GEMINI_FAST_MODEL}:generateContent?key={GEMINI_API_KEY}"
    try:
        async with httpx.AsyncClient(timeout=12.0) as client:
            resp = await client.post(
                url,
                json={
                    "contents": [{"parts": [{"text": prompt}]}],
                    "tools": [{"google_search": {}}],
                },
            )
            if resp.status_code == 200:
                data = resp.json()
                parts = data.get("candidates", [{}])[0].get("content", {}).get("parts", [])
                answer = "
".join(p.get("text", "") for p in parts if p.get("text")).strip()
                if answer:
                    await append_copilot_turn(clean_q, answer)
                    return {"answer": answer, "model_used": GEMINI_FAST_MODEL}
    except Exception as exc:
        return {"answer": f"No se pudo consultar Gemini en este instante: {exc}", "model_used": "error-fallback"}

    return {"answer": "Gemini no devolvio respuesta textual en este intento.", "model_used": GEMINI_FAST_MODEL}
