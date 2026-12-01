from datetime import datetime, timezone
import random
from typing import Any, Dict
from app.application.risk_allocator import AssetClassRiskAllocator
from app.infrastructure.config.settings import settings


class TradingApplicationService:
    def __init__(self, accounts_repo, trades_repo, state_repo, idempotency_store, broker_gateway, ml_engine, outbox, remy_advisor, cipher):
        self.accounts = accounts_repo
        self.trades = trades_repo
        self.state = state_repo
        self.store = idempotency_store
        self.broker = broker_gateway
        self.ml = ml_engine
        self.outbox = outbox
        self.remy = remy_advisor
        self.cipher = cipher

    def _sanitize_account(self, acc: Dict[str, Any]) -> Dict[str, Any]:
        return {k: v for k, v in acc.items() if k != "credentials_vault"}

    async def get_full_dashboard_state(self) -> Dict[str, Any]:
        bot_state = await self.state.get_state()
        raw_accounts = await self.accounts.list_accounts()
        accounts = [self._sanitize_account(a) for a in raw_accounts]
        trades = await self.trades.list_trades(limit=60)

        total_equity = round(sum(float(a.get("equity", 0.0)) for a in accounts), 2)
        total_free = round(sum(float(a.get("free_balance", 0.0)) for a in accounts), 2)
        total_in_use = round(sum(float(a.get("in_use_balance", 0.0)) for a in accounts), 2)
        total_daily_pnl = round(sum(float(a.get("daily_pnl", 0.0)) for a in accounts), 2)
        start_total = total_equity - total_daily_pnl
        daily_pnl_pct = round((total_daily_pnl / start_total) * 100, 2) if start_total > 0 else 0.0

        wins = [t for t in trades if float(t.get("pnl", 0.0)) > 0]
        win_rate = round((len(wins) / len(trades)) * 100, 1) if trades else 0.0

        return {
            "bot": bot_state,
            "ml_telemetry": self.ml.get_telemetry(),
            "portfolio": {
                "has_accounts": len(accounts) > 0,
                "connected_count": len(accounts),
                "total_equity": total_equity,
                "total_free_balance": total_free,
                "total_in_use_balance": total_in_use,
                "daily_pnl": total_daily_pnl,
                "daily_pnl_pct": daily_pnl_pct,
                "win_rate": win_rate,
                "total_trades": len(trades),
                "accounts": accounts
            },
            "trades": trades,
            "broker_schemas": self.broker.get_schemas()
        }

    async def retrain_neural_model_now(self) -> Dict[str, Any]:
        trades = await self.trades.list_trades(limit=500)
        stats = self.ml.retrain_from_trade_history(trades)
        now = datetime.now(timezone.utc)
        bot_state = await self.state.get_state()
        logs = bot_state.get("error_logs", [])
        logs.insert(0, {
            "timestamp": now.strftime("%Y-%m-%d %H:%M:%S UTC"),
            "level": "SUCCESS",
            "source": "Hybrid Neural Engine",
            "message": f"Reentrenamiento completado: {stats['model_version']} • Precisión: {stats['accuracy_pct']}% ({stats['real_samples']} muestras reales)."
        })
        await self.state.update_state({
            "ml_model_version": stats["model_version"],
            "ml_accuracy_pct": stats["accuracy_pct"],
            "ml_last_trained": stats["trained_at"],
            "error_logs": logs[:50]
        })
        return stats

    async def update_risk_profile(
        self,
        deriv_stake_usd: float,
        equity_risk_pct: float,
        max_daily_loss_pct: float = 4.0,
        sl_percent: float = 1.5,
        tp_percent: float = 3.0
    ) -> Dict[str, Any]:
        deriv_val = round(max(1.0, min(deriv_stake_usd, 250.0)), 2)
        eq_pct = round(max(0.25, min(equity_risk_pct, 15.0)), 2)
        max_loss = round(max(0.5, min(max_daily_loss_pct, 25.0)), 2)
        sl_val = round(max(0.2, min(sl_percent, 15.0)), 2)
        tp_val = round(max(0.4, min(tp_percent, 30.0)), 2)

        now = datetime.now(timezone.utc)
        bot_state = await self.state.get_state()
        logs = bot_state.get("error_logs", [])
        logs.insert(0, {
            "timestamp": now.strftime("%Y-%m-%d %H:%M:%S UTC"),
            "level": "INFO",
            "source": "Gestor de Riesgo & Circuit Breaker",
            "message": (
                f"Parámetros actualizados: Deriv ${deriv_val:.2f} | Equity {eq_pct:.2f}% | "
                f"Circuit Breaker -{max_loss:.2f}% diario | Bracket SL {sl_val:.2f}% / TP {tp_val:.2f}%"
            )
        })
        return await self.state.update_state({
            "deriv_stake_usd": deriv_val,
            "equity_risk_pct": eq_pct,
            "max_daily_loss_pct": max_loss,
            "sl_percent": sl_val,
            "tp_percent": tp_val,
            "circuit_breaker_tripped": False,
            "circuit_breaker_reason": "",
            "risk_mode": f"Deriv ${deriv_val:.2f} | {eq_pct:.2f}% Eq | CB -{max_loss:.1f}% | SL {sl_val:.1f}%/TP {tp_val:.1f}%",
            "error_logs": logs[:50]
        })

    async def add_or_update_account(self, payload: Dict[str, Any]) -> Dict[str, Any]:
        broker_id = payload.get("broker_id", "").strip().lower()
        environment = payload.get("environment", "DEMO").strip().upper()
        account_type = payload.get("account_type")
        raw_credentials = payload.get("credentials", {})

        verified_meta = await self.broker.verify_and_fetch_account(
            broker_id=broker_id,
            environment=environment,
            raw_credentials=raw_credentials,
            account_type=account_type
        )
        encrypted_vault = {k: self.cipher.encrypt(str(v)) for k, v in raw_credentials.items() if v}
        verified_meta["credentials_vault"] = encrypted_vault
        verified_meta["connected_at"] = datetime.now(timezone.utc).isoformat()

        existing_accounts = await self.accounts.list_accounts()
        for ex in existing_accounts:
            if (
                ex.get("broker_id") == verified_meta["broker_id"]
                and ex.get("account_id") == verified_meta["account_id"]
                and ex.get("environment") == verified_meta["environment"]
            ):
                verified_meta["id"] = ex["id"]
                break

        saved = await self.accounts.save_account(verified_meta)
        now_str = datetime.now(timezone.utc).strftime("%Y-%m-%d %H:%M:%S UTC")
        bot_state = await self.state.get_state()
        logs = bot_state.get("error_logs", [])
        logs.insert(0, {
            "timestamp": now_str,
            "level": "SUCCESS",
            "source": verified_meta["broker_name"],
            "message": f"Cuenta {verified_meta['account_id']} ({verified_meta['environment']}) verificada. Equity: ${verified_meta['equity']:,.2f}"
        })

        patch: Dict[str, Any] = {
            "error_logs": logs[:50],
            "last_heartbeat": datetime.now(timezone.utc).isoformat(),
            "last_activity_text": f"Cuenta {verified_meta['broker_name']} ({verified_meta['account_id']}) sincronizada • Motor listo"
        }
        if settings.AUTO_START_ON_ACCOUNT_SAVE:
            patch["active"] = True
            patch["circuit_breaker_tripped"] = False
            patch["circuit_breaker_reason"] = ""

        await self.state.update_state(patch)
        await self.outbox.enqueue(
            "Cuenta Broker Conectada",
            f"Broker: {verified_meta['broker_name']} ({verified_meta['environment']})\nCuenta: {verified_meta['account_id']}\nEquity: ${verified_meta['equity']:,.2f}"
        )
        return self._sanitize_account(saved)

    async def remove_account(self, account_id: str) -> bool:
        deleted = await self.accounts.delete_account(account_id)
        remaining = await self.accounts.list_accounts()
        if not remaining:
            await self.state.update_state({
                "active": False,
                "last_activity_text": "Sin cuentas conectadas • Esperando vinculación API"
            })
        return deleted

    async def clear_all_accounts(self) -> int:
        deleted_count = await self.accounts.delete_all_accounts()
        now = datetime.now(timezone.utc)
        bot_state = await self.state.get_state()
        logs = bot_state.get("error_logs", [])
        logs.insert(0, {
            "timestamp": now.strftime("%Y-%m-%d %H:%M:%S UTC"),
            "level": "INFO",
            "source": "Gestión de Cuentas",
            "message": f"Se desconectaron {deleted_count} cuenta(s) vinculada(s). Portafolio en $0.00."
        })
        await self.state.update_state({
            "active": False,
            "circuit_breaker_tripped": False,
            "circuit_breaker_reason": "",
            "last_activity_text": "Todas las cuentas desconectadas • Esperando nueva vinculación API",
            "error_logs": logs[:50]
        })
        return deleted_count

    async def toggle_bot(self, active: bool) -> Dict[str, Any]:
        accounts = await self.accounts.list_accounts()
        if active and not accounts:
            raise ValueError("Conecta al menos una cuenta de broker (Demo o Real) antes de activar el motor.")
        now = datetime.now(timezone.utc)
        bot_state = await self.state.get_state()
        logs = bot_state.get("error_logs", [])
        logs.insert(0, {
            "timestamp": now.strftime("%Y-%m-%d %H:%M:%S UTC"),
            "level": "INFO",
            "source": "Control Operativo",
            "message": "Motor autónomo ACTIVADO (ML Adaptativo + Bracket SL/TP + Circuit Breaker)." if active else "Motor autónomo PAUSADO."
        })
        patch: Dict[str, Any] = {
            "active": active,
            "last_heartbeat": now.isoformat(),
            "last_activity_text": "Escaneando activos nativos (ML Adaptativo + Bracket SL/TP)" if active else "Motor en pausa manual",
            "error_logs": logs[:50]
        }
        if active:
            patch["circuit_breaker_tripped"] = False
            patch["circuit_breaker_reason"] = ""
        return await self.state.update_state(patch)

    async def toggle_watchlist_symbol(self, symbol: str, broker_id: str = "alpaca") -> Dict[str, Any]:
        bot_state = await self.state.get_state()
        wl = bot_state.get("watchlist", [])
        sym_up = symbol.strip().upper()
        exists = [w for w in wl if w.get("symbol") == sym_up and w.get("broker_id") == broker_id]
        if exists:
            wl = [w for w in wl if not (w.get("symbol") == sym_up and w.get("broker_id") == broker_id)]
        else:
            wl.append({"symbol": sym_up, "broker_id": broker_id})
        return await self.state.update_state({"watchlist": wl})

    async def run_autonomous_cycle(self):
        bot_state = await self.state.get_state()
        now = datetime.now(timezone.utc)
        if not bot_state.get("active"):
            await self.state.update_state({"last_heartbeat": now.isoformat()})
            return

        accounts = await self.accounts.list_accounts()
        if not accounts:
            await self.state.update_state({"active": False, "last_heartbeat": now.isoformat()})
            return

        for acc in accounts:
            live_bal = await self.broker.sync_live_account_balance(acc)
            if live_bal:
                await self.accounts.update_balances(
                    account_id=acc["id"],
                    equity=live_bal["equity"],
                    free_balance=live_bal["free_balance"],
                    in_use=live_bal["in_use"],
                    latency_ms=live_bal["latency_ms"]
                )
        accounts = await self.accounts.list_accounts()

        cb = AssetClassRiskAllocator.check_daily_circuit_breaker(
            accounts=accounts,
            max_daily_loss_pct=bot_state.get("max_daily_loss_pct", settings.MAX_DAILY_LOSS_PCT)
        )
        if cb["tripped"]:
            logs = bot_state.get("error_logs", [])
            logs.insert(0, {
                "timestamp": now.strftime("%Y-%m-%d %H:%M:%S UTC"),
                "level": "WARN",
                "source": "CIRCUIT BREAKER",
                "message": cb["reason"]
            })
            await self.state.update_state({
                "active": False,
                "circuit_breaker_tripped": True,
                "circuit_breaker_reason": cb["reason"],
                "last_heartbeat": now.isoformat(),
                "last_activity_text": f"🛑 PAUSADO POR CIRCUIT BREAKER ({cb['current_pct']}% hoy)",
                "error_logs": logs[:50]
            })
            await self.outbox.enqueue("🛑 CIRCUIT BREAKER ACTIVADO", cb["reason"])
            return

        account = random.choice(accounts)
        broker_id = account.get("broker_id", "alpaca")

        valid_symbols = self.broker.get_valid_symbols_for_broker(broker_id)
        if not valid_symbols:
            return

        watchlist = bot_state.get("watchlist") or []
        broker_watchlist = [w["symbol"] for w in watchlist if w.get("symbol") in valid_symbols]
        symbol = random.choice(broker_watchlist) if broker_watchlist else random.choice(valid_symbols)

        features = [
            round(random.uniform(-1.2, 1.5), 4),
            round(random.uniform(-0.8, 1.4), 4),
            round(random.uniform(-1.0, 1.0), 4),
            round(random.uniform(0.1, 1.2), 4),
            round(random.uniform(-0.5, 0.9), 4)
        ]
        signal = self.ml.evaluate_signal(features)
        min_required_bal = 2.0 if broker_id == "deriv" else 12.0

        if signal["confidence_pct"] >= 66.0 and float(account.get("free_balance", 0.0)) >= min_required_bal:
            assets = self.broker.search_assets(broker_id=broker_id, query=symbol)
            price = assets[0]["price"] if assets else 100.0
            side = signal["direction"]

            alloc = AssetClassRiskAllocator.compute_allocation(
                account=account,
                symbol=symbol,
                confidence_pct=signal["confidence_pct"],
                custom_deriv_stake=bot_state.get("deriv_stake_usd"),
                custom_equity_risk_pct=bot_state.get("equity_risk_pct")
            )
            notional_usd = alloc["notional_usd"]
            qty = round(notional_usd / max(price, 1.0), 4)
            sl_pct = float(bot_state.get("sl_percent", settings.DEFAULT_SL_PERCENT))
            tp_pct = float(bot_state.get("tp_percent", settings.DEFAULT_TP_PERCENT))

            order_res = await self.broker.execute_market_order(
                account=account,
                symbol=symbol,
                side=side,
                qty=qty,
                notional_usd=notional_usd,
                ref_price=price,
                sl_percent=sl_pct,
                tp_percent=tp_pct
            )

            logs = bot_state.get("error_logs", [])
            if not order_res.get("executed"):
                err_msg = order_res.get("error", "Rechazo desconocido del broker")
                logs.insert(0, {
                    "timestamp": now.strftime("%Y-%m-%d %H:%M:%S UTC"),
                    "level": "WARN",
                    "source": f"{account.get('broker_name')} ({account.get('account_id')})",
                    "message": f"Orden {side} {symbol} (${notional_usd}) rechazada: {err_msg}"
                })
                await self.state.update_state({
                    "last_heartbeat": now.isoformat(),
                    "last_activity_text": f"Rechazo en {symbol}: {err_msg[:75]}",
                    "error_logs": logs[:50]
                })
                return

            order_id = order_res.get("order_id", "N/A")
            sl_px = order_res.get("sl_price")
            tp_px = order_res.get("tp_price")
            bracket_tag = (
                f"Bracket SL {sl_px} / TP {tp_px}"
                if (order_res.get("bracket_native") and sl_px and tp_px)
                else ("Contrato Deriv Definido" if broker_id == "deriv" else f"SL Ref {sl_px} / TP Ref {tp_px}")
            )

            await self.trades.record_trade({
                "symbol": symbol,
                "broker": account.get("broker_name"),
                "environment": account.get("environment"),
                "account_id": account.get("account_id"),
                "order_id": order_id,
                "type": side,
                "entry_price": price,
                "exit_price": price,
                "sl_price": sl_px,
                "tp_price": tp_px,
                "bracket_info": bracket_tag,
                "notional_usd": notional_usd,
                "risk_profile": alloc["label"],
                "confidence": f"{signal['confidence_pct']}%",
                "ml_features": features,
                "ml_model_version": self.ml.model_version,
                "pnl": 0.0,
                "status": order_res.get("status", "ACCEPTED").upper()
            })

            logs.insert(0, {
                "timestamp": now.strftime("%Y-%m-%d %H:%M:%S UTC"),
                "level": "SUCCESS",
                "source": f"{account.get('broker_name')} ({account.get('account_id')})",
                "message": f"Orden REAL: {side} {symbol} • {alloc['label']} • {bracket_tag} • ID: {order_id}"
            })
            await self.outbox.enqueue(
                f"Orden Ejecutada: {symbol} ({side})",
                f"Broker: {account.get('broker_name')} ({account.get('environment')})\nAsignación: {alloc['label']}\nProtección: {bracket_tag}\nOrder ID: {order_id}"
            )
            await self.state.update_state({
                "last_heartbeat": now.isoformat(),
                "last_activity_text": f"Orden {side} {symbol} ({bracket_tag}) enviada a {account.get('broker_name')}",
                "error_logs": logs[:50]
            })
        else:
            await self.state.update_state({
                "last_heartbeat": now.isoformat(),
                "last_activity_text": f"Escaneando {symbol} en {account.get('broker_name')} • Confianza ML {signal['confidence_pct']}% (Umbral 66%)"
            })

    async def ask_copilot(self, user_prompt: str, active_symbol: str = "AAPL") -> Dict[str, Any]:
        dash = await self.get_full_dashboard_state()
        port = dash["portfolio"]
        bot = dash["bot"]
        ml_tel = dash["ml_telemetry"]
        context_summary = (
            f"Estado bot: {'ACTIVO' if bot.get('active') else 'PAUSADO'}. "
            f"Modelo ML: {ml_tel['model_version']} (Precisión {ml_tel['accuracy_pct']}%, {ml_tel['real_samples']} muestras). "
            f"Circuit Breaker: {'DISPARADO (' + bot.get('circuit_breaker_reason', '') + ')' if bot.get('circuit_breaker_tripped') else 'ARMADO (-' + str(bot.get('max_daily_loss_pct', 4.0)) + '%)'}. "
            f"Bracket SL/TP: SL {bot.get('sl_percent', 1.5)}% / TP {bot.get('tp_percent', 3.0)}%. "
            f"Cuentas: {port['connected_count']}. Equity: ${port['total_equity']:,.2f}. PnL hoy: {port['daily_pnl_pct']}%."
        )
        await self.store.append_chat("user", user_prompt)
        reply = await self.remy.ask_gemini(user_prompt, context_summary)
        if not reply:
            if port["connected_count"] == 0:
                reply = (
                    "Tienes **$0.00** porque no hay cuentas vinculadas. Ve a **Cuentas API** para conectar tu broker "
                    "(Deriv WS v3, Alpaca, Binance, Bybit, OKX, OANDA, FXCM, IG, Tradier o IBKR)."
                )
            else:
                reply = (
                    f"Telemetría v10.8: Equity **${port['total_equity']:,.2f}** (PnL diario **{port['daily_pnl_pct']}%**). "
                    f"Red Neuronal: **{ml_tel['model_version']}** con precisión **{ml_tel['accuracy_pct']}%** "
                    f"({ml_tel['real_samples']} operaciones reales entrenadas). Circuit Breaker en **-{bot.get('max_daily_loss_pct', 4.0)}%**."
                )
        await self.store.append_chat("remy", reply)
        return {"reply": reply, "timestamp": datetime.now(timezone.utc).isoformat()}
