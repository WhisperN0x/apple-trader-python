from typing import Any, Dict
import httpx

from app.agents.backtest_agent import run_historical_backtest_training
from app.agents.ml_agent import ml_neural_agent
from app.agents.orchestrator_agent import run_autonomous_cycle
from app.agents.risk_agent import get_daily_pnl_status
from app.config.database import memory_system_state
from app.config.settings import PUBLIC_BASE_URL, TELEGRAM_BOT_TOKEN, TELEGRAM_CHAT_ID
from app.services.notifier import send_telegram_alert


async def register_telegram_webhook() -> Dict[str, Any]:
    if not TELEGRAM_BOT_TOKEN or not PUBLIC_BASE_URL:
        return {"ok": False, "detail": "Falta TELEGRAM_BOT_TOKEN o PUBLIC_BASE_URL."}
    webhook_url = f"{PUBLIC_BASE_URL}/api/v1/telegram/webhook"
    url = f"https://api.telegram.org/bot{TELEGRAM_BOT_TOKEN}/setWebhook"
    try:
        async with httpx.AsyncClient(timeout=10.0) as client:
            res = await client.post(url, json={"url": webhook_url})
            return {"ok": res.status_code == 200, "webhook_url": webhook_url, "telegram": res.json()}
    except Exception as exc:
        return {"ok": False, "detail": str(exc)}


async def handle_telegram_command(update: Dict[str, Any]) -> Dict[str, Any]:
    msg = update.get("message") or update.get("edited_message") or {}
    text = str(msg.get("text", "")).strip()
    chat_id = str((msg.get("chat") or {}).get("id", "")).strip()

    if not text or not chat_id:
        return {"ok": True, "ignored": True}

    if TELEGRAM_CHAT_ID and chat_id != TELEGRAM_CHAT_ID:
        await send_telegram_alert("⛔ Acceso no autorizado a este bot.", chat_id_override=chat_id)
        return {"ok": False, "detail": "Chat ID no autorizado."}

    cmd = text.split()[0].lower()

    if cmd in ("/start", "/ayuda", "/help"):
        reply = (
            "🍏 <b>Apple Trader — Control Remoto</b>\n"
            "• <code>/estado</code> — Balance del dia, meta y red neuronal\n"
            "• <code>/backtest</code> — Entrenar red con velas pasadas ahora\n"
            "• <code>/ciclo</code> — Ejecutar escaneo inmediato\n"
            "• <code>/noticias</code> — Ver estado del escudo macro\n"
            "• <code>/pausar</code> — Activar Kill Switch (detener todo)\n"
            "• <code>/reanudar</code> — Reactivar bot autonomo"
        )
        await send_telegram_alert(reply, chat_id_override=chat_id)
        return {"ok": True, "command": cmd}

    if cmd == "/estado":
        pnl = await get_daily_pnl_status()
        reply = (
            f"📊 <b>Estado Apple Trader</b>\n"
            f"• Balance Hoy: <b>{pnl['net_pnl_usd']:+.2f} USD</b> (Meta: ${pnl['active_target_usd']:.2f})\n"
            f"• Ahorro {pnl['saving_goal_name']}: <b>${pnl['cumulative_pnl_usd']:.2f} / ${pnl['saving_goal_usd']:.2f}</b> ({pnl['goal_progress_pct']}%)\n"
            f"• Estado: {'🔴 BLOQUEADO (' + pnl['lock_reason'] + ')' if pnl['locked'] else '🟢 AUTONOMO ACTIVO'}\n"
            f"• Cerebro IA: <code>{ml_neural_agent.mode}</code> ({ml_neural_agent.samples_count} muestras"
            f"{', ' + str(ml_neural_agent.train_accuracy) + '%' if ml_neural_agent.train_accuracy else ''})"
        )
        await send_telegram_alert(reply, chat_id_override=chat_id)
        return {"ok": True, "command": cmd}

    if cmd == "/backtest":
        await send_telegram_alert("⏳ Ejecutando backtesting historico y entrenando red neuronal...", chat_id_override=chat_id)
        rep = await run_historical_backtest_training(candles_limit=240, clear_previous_backtest=True)
        st = rep.get("ml_status", {})
        reply = (
            f"🧠 <b>Backtest Completado</b>\n"
            f"• Activos: {', '.join(rep.get('symbols_analyzed', []))}\n"
            f"• Muestras generadas: <b>{rep.get('generated_samples', 0)}</b>\n"
            f"• Modo IA: <code>{st.get('mode')}</code> (Precision: {st.get('train_accuracy') or '-'}%)"
        )
        await send_telegram_alert(reply, chat_id_override=chat_id)
        return {"ok": True, "command": cmd}

    if cmd == "/ciclo":
        cyc = await run_autonomous_cycle(force_ignore_window=True)
        reply = (
            f"⚡ <b>Ciclo Manual</b>\n"
            f"• Abiertas: {cyc.get('executed', 0)} | Cerradas auto: {cyc.get('auto_closed', 0)}\n"
            f"• Nota: {cyc.get('skipped_reason', 'Escaneo completado')}"
        )
        await send_telegram_alert(reply, chat_id_override=chat_id)
        return {"ok": True, "command": cmd}

    if cmd == "/noticias":
        pnl = await get_daily_pnl_status()
        ms = pnl.get("macro_shield", {})
        upcoming = ms.get("upcoming_24h") or []
        lines = "\n".join([f"  - {u['title']} (en {u['in_hours']}h)" for u in upcoming]) or "  - Sin eventos USD de alto impacto proximos."
        reply = (
            f"🛡️ <b>Escudo Noticias Macro</b>\n"
            f"• Bloqueado ahora: {'SI (' + str(ms.get('active_event')) + ')' if ms.get('blocked') else 'NO'}\n"
            f"• Proximas 24h:\n{lines}"
        )
        await send_telegram_alert(reply, chat_id_override=chat_id)
        return {"ok": True, "command": cmd}

    if cmd == "/pausar":
        memory_system_state["kill_switch"] = True
        await send_telegram_alert("🛑 <b>KILL SWITCH ACTIVADO</b> desde Telegram. Nuevas operaciones detenidas.", chat_id_override=chat_id)
        return {"ok": True, "command": cmd}

    if cmd == "/reanudar":
        memory_system_state["kill_switch"] = False
        await send_telegram_alert("🟢 <b>Bot Reactivado</b> desde Telegram.", chat_id_override=chat_id)
        return {"ok": True, "command": cmd}

    await send_telegram_alert("Comando no reconocido. Escribe /ayuda para ver las opciones.", chat_id_override=chat_id)
    return {"ok": True, "command": "unknown"}
