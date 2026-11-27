from typing import Any, Callable, Coroutine, Dict, Optional
import httpx
from app.agents.polymathematical_engine import get_all_asset_elos
from app.agents.postmortem_agent import ask_gemini_copilot, generate_gemini_postmortem
from app.config.settings import PUBLIC_BASE_URL, TELEGRAM_BOT_TOKEN, TELEGRAM_CHAT_ID, TELEGRAM_WEBHOOK_SECRET
from app.services.notifier import send_telegram_alert


async def register_telegram_webhook() -> Dict[str, Any]:
    """Registra automaticamente el webhook en Telegram si PUBLIC_BASE_URL esta definida en Render."""
    if not TELEGRAM_BOT_TOKEN or not PUBLIC_BASE_URL:
        return {"registered": False, "reason": "Falta TELEGRAM_BOT_TOKEN o PUBLIC_BASE_URL."}
    webhook_url = f"{PUBLIC_BASE_URL}/api/v1/telegram/webhook"
    api_url = f"https://api.telegram.org/bot{TELEGRAM_BOT_TOKEN}/setWebhook"
    payload: Dict[str, Any] = {"url": webhook_url, "allowed_updates": ["message"]}
    if TELEGRAM_WEBHOOK_SECRET:
        payload["secret_token"] = TELEGRAM_WEBHOOK_SECRET
    try:
        async with httpx.AsyncClient(timeout=8.0) as client:
            resp = await client.post(api_url, json=payload)
            return {"registered": resp.status_code == 200, "webhook_url": webhook_url, "response": resp.json()}
    except Exception as exc:
        return {"registered": False, "error": str(exc)}


async def handle_telegram_update(
    update: Dict[str, Any],
    get_snapshot_fn: Callable[[], Coroutine[Any, Any, Dict[str, Any]]],
    set_auto_trade_fn: Callable[[bool, str], Coroutine[Any, Any, bool]],
) -> Dict[str, Any]:
    msg = update.get("message") or update.get("edited_message") or {}
    chat = msg.get("chat") or {}
    chat_id = str(chat.get("id") or "")
    text = str(msg.get("text") or "").strip()

    if not chat_id or not text:
        return {"ok": True, "ignored": True}

    if TELEGRAM_CHAT_ID and chat_id != str(TELEGRAM_CHAT_ID).strip():
        return {"ok": False, "detail": "Chat ID no autorizado."}

    cmd = text.split()[0].lower()

    if cmd in ("/start", "/ayuda", "/help"):
        reply = (
            "Apple Trader v6.6 · Control Remoto & Copiloto Gemini:
"
            "/estado — PnL LIVE, Piso Trailing Profit Lock, Equity y RL
"
            "/pausar — Activa Kill-Switch (detiene Auto-Trade y persiste en DB)
"
            "/reanudar — Reactiva Auto-Trade autonomo
"
            "/elo — Ranking ELO persistido de activos
"
            "/postmortem — Ejecuta auditoria nocturna de perdidas con Gemini
"
            "O escribe cualquier pregunta libre para consultar al Copiloto Gemini."
        )
        await send_telegram_alert(reply, chat_id_override=chat_id)
        return {"ok": True, "command": cmd}

    if cmd == "/pausar":
        await set_auto_trade_fn(False, "TELEGRAM_KILL_SWITCH")
        await send_telegram_alert("KILL-SWITCH ACTIVADO: Auto-Trade pausado y guardado en MongoDB Atlas.", chat_id_override=chat_id)
        return {"ok": True, "command": cmd, "auto_trade_enabled": False}

    if cmd == "/reanudar":
        await set_auto_trade_fn(True, "TELEGRAM_RESUME")
        await send_telegram_alert("AUTO-TRADE REANUDADO: El bot volvio a escanear mercados y persistio el estado.", chat_id_override=chat_id)
        return {"ok": True, "command": cmd, "auto_trade_enabled": True}

    if cmd == "/estado":
        snap = await get_snapshot_fn()
        pnl = snap.get("pnl") or {}
        rl = snap.get("rl_summary") or {}
        ml = snap.get("ml_summary") or {}
        reply = (
            f"Apple Trader v6.6 · Estado en Vivo
"
            f"• Auto-Trade: {'ON' if snap.get('auto_trade_enabled') else 'OFF (Kill-Switch)'}
"
            f"• PnL LIVE hoy: ${pnl.get('live_daily_pnl_usd', 0):.2f} USD (Pico: ${pnl.get('live_peak_pnl_usd', 0):.2f})
"
            f"• Piso Trailing Profit Lock: ${pnl.get('locked_profit_floor_usd', 0):.2f} USD
"
            f"• Equity Referencia: ${snap.get('reference_equity_usd', 0):.2f} USD
"
            f"• Meta-ML Campeón: {ml.get('champion_topology')} | Promovidos: {ml.get('promoted_count', 0)}
"
            f"• Deep RL pasos: {rl.get('rl_training_steps', 0)} | Recompensa: {rl.get('cumulative_risk_reward', 0)}"
        )
        await send_telegram_alert(reply, chat_id_override=chat_id)
        return {"ok": True, "command": cmd}

    if cmd == "/elo":
        elos = get_all_asset_elos()
        if not elos:
            reply = "Aún no hay variaciones de ELO registradas; todos los activos parten en 1500.0."
        else:
            lines = [f"• {sym}: {score}" for sym, score in list(elos.items())[:12]]
            reply = "Ranking ELO Persistido por Activo:
" + "
".join(lines)
        await send_telegram_alert(reply, chat_id_override=chat_id)
        return {"ok": True, "command": cmd}

    if cmd == "/postmortem":
        report = await generate_gemini_postmortem()
        reply = f"Post-Mortem Gemini ({report['wins_analyzed']} WIN / {report['losses_analyzed']} LOSS):
{report['diagnosis']}"
        await send_telegram_alert(reply, chat_id_override=chat_id)
        return {"ok": True, "command": cmd}

    snap = await get_snapshot_fn()
    copilot_res = await ask_gemini_copilot(text, snap)
    await send_telegram_alert(copilot_res["answer"], chat_id_override=chat_id)
    return {"ok": True, "copilot": True}
