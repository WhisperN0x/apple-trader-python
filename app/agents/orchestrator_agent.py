from datetime import datetime
import pytz
from app.core.database import db_manager
from app.brokers.executor import BrokerExecutor
from app.agents.smc_agent import SMCAgent
from app.agents.ml_agent import ml_agent
from app.agents.gemini_agent import GeminiAgent
from app.agents.risk_agent import RiskAgent
from app.services.notifier import NotifierService

BOGOTA_TZ = pytz.timezone("America/Bogota")

class OrchestratorAgent:
    """Agente 5: Orquestación multi-cuenta cada 20s en las 3 ventanas horarias de Bogotá."""

    @staticmethod
    def get_active_session_bogota() -> tuple[bool, str]:
        now = datetime.now(BOGOTA_TZ)
        mins = now.hour * 60 + now.minute
        # Ventana 1: 8:35 AM (515) - 11:30 AM (690)
        if 515 <= mins <= 690:
            return True, "Ventana 1 (Apertura NY / Mañana Bogotá 08:35-11:30)"
        # Ventana 2: 2:00 PM (840) - 3:50 PM (950)
        if 840 <= mins <= 950:
            return True, "Ventana 2 (Cierre NY / Tarde Bogotá 14:00-15:50)"
        # Ventana 3: 7:00 PM (1140) - 11:00 PM (1380)
        if 1140 <= mins <= 1380:
            return True, "Ventana 3 (Sesión Asiática & Cripto 19:00-23:00)"
        return False, f"Fuera de ventana operativa ({now.strftime('%H:%M')} COT)"

    @classmethod
    async def run_cycle(cls):
        state = await db_manager.get_state()
        gate = RiskAgent.evaluate_gate(state)
        if not gate["can_trade"]:
            return

        in_window, session_name = cls.get_active_session_bogota()
        if not in_window:
            return

        accounts = await db_manager.list_accounts()
        active_accounts = [a for a in accounts if a.get("enabled")]
        if not active_accounts:
            return

        trades = await db_manager.list_trades(limit=50)
        ml_agent.retrain(trades)

        for acc in active_accounts:
            broker = acc.get("broker", "alpaca")
            symbols = acc.get("symbols") or (["AAPL", "BTC/USD"] if broker == "alpaca" else ["XAU_USD", "EUR_USD"])
            for symbol in symbols:
                bars = await BrokerExecutor.fetch_market_bars(
                    broker=broker,
                    symbol=symbol,
                    api_key_enc=acc.get("api_key_enc", ""),
                    api_secret_enc=acc.get("api_secret_enc", ""),
                    mode=acc.get("mode", "PAPER"),
                )
                if not bars:
                    continue
                smc = SMCAgent.analyze(bars)
                if smc["signal"] == "HOLD":
                    continue
                ml_prob = ml_agent.predict_win_probability(smc)
                if ml_prob < 0.62:
                    continue
                audit = await GeminiAgent.audit_signal(symbol, smc, ml_prob)
                if not audit["approved"]:
                    await db_manager.log_event("FILTER", f"{symbol} descartada por Gemini: {audit['note']}")
                    continue

                stake = RiskAgent.calculate_bullet_stake(float(acc.get("balance", 10.0)))
                order_res = await BrokerExecutor.submit_order(
                    account=acc,
                    symbol=symbol,
                    side=smc["signal"],
                    stake_usd=stake,
                    sl_price=smc["sl"],
                    tp_price=smc["tp"],
                )
                if order_res.get("ok"):
                    trade_doc = {
                        "account_label": acc.get("label", broker.upper()),
                        "broker": broker,
                        "mode": acc.get("mode", "PAPER"),
                        "symbol": symbol,
                        "side": smc["signal"],
                        "pattern": smc["pattern"],
                        "stake": stake,
                        "rsi": smc["rsi"],
                        "smc_conf": smc["confidence"],
                        "ml_prob": ml_prob,
                        "order_id": order_res.get("order_id"),
                        "session": session_name,
                        "pnl": 0.0,
                    }
                    await db_manager.record_trade(trade_doc)
                    await db_manager.log_event("TRADE", f"Orden {smc['signal']} {symbol} (${stake}) en {acc.get('label')}")
                    await NotifierService.broadcast(
                        f"🍏 *Apple Trader Ejecución*\n"
                        f"• Cuenta: {acc.get('label')} ({acc.get('mode')})\n"
                        f"• Activo: {symbol} ({smc['signal']})\n"
                        f"• Patrón: {smc['pattern']} | ML: {ml_prob*100:.1f}%\n"
                        f"• Monto: ${stake:.2f} USD"
                    )
