from dataclasses import replace
from datetime import datetime, timezone
import random
import uuid
from typing import Any, Dict, List, Optional

from app.domain.functional_core import (
    aggregate_portfolio_metrics,
    compute_protection_levels,
    compute_realized_pnl,
    is_account_within_daily_drawdown,
    is_signal_actionable,
)
from app.domain.models import AccountMode, BotState, RiskParameters, TradeExecution, TradeSide, TradingAccount
from app.domain.ports import (
    AccountRepositoryPort,
    BotStateRepositoryPort,
    BrokerGatewayPort,
    CopilotAdvisorPort,
    NeuralInferencePort,
    OutboxNotificationPort,
    TradeRepositoryPort,
)


class ExecuteAutonomousTradingCycleUseCase:
    def __init__(
        self,
        account_repo: AccountRepositoryPort,
        trade_repo: TradeRepositoryPort,
        state_repo: BotStateRepositoryPort,
        broker_gateway: BrokerGatewayPort,
        neural_engine: NeuralInferencePort,
        outbox: OutboxNotificationPort,
    ):
        self._accounts = account_repo
        self._trades = trade_repo
        self._state = state_repo
        self._broker = broker_gateway
        self._neural = neural_engine
        self._outbox = outbox

    async def execute(self) -> BotState:
        current_state = await self._state.get_state()
        if not current_state.is_running:
            return current_state

        all_accounts = await self._accounts.list_accounts()
        active_accounts = [acc for acc in all_accounts if acc.is_active]

        if not active_accounts:
            paused = replace(
                current_state,
                is_running=False,
                pause_reason="Pausado automáticamente: activa al menos una cuenta en la pestaña Cuentas.",
            )
            return await self._state.save_state(paused)

        symbol = current_state.selected_symbol or "AAPL"
        candles = await self._broker.get_candles(symbol, limit=55)
        signal = self._neural.analyze_market(symbol, candles, current_state.risk)
        now_iso = datetime.now(timezone.utc).isoformat()

        if not is_signal_actionable(signal, current_state.risk):
            waiting_state = replace(
                current_state,
                last_scan_at=now_iso,
                last_signal_summary=(
                    f"{symbol}: {signal.pattern} ({round(signal.hybrid_confidence * 100, 1)}%). "
                    f"Umbral mínimo: {round(current_state.risk.min_ml_confidence * 100, 0)}%."
                ),
            )
            return await self._state.save_state(waiting_state)

        executed_count = 0
        last_broker_note = ""

        for account in active_accounts:
            if not is_account_within_daily_drawdown(account, current_state.risk):
                await self._accounts.save_account(account.with_active_state(False))
                continue

            receipt = await self._broker.place_order(
                account=account,
                symbol=symbol,
                side=signal.side.value,
                amount_usd=current_state.risk.risk_per_trade_usd,
                entry_price=signal.last_price,
                stop_loss=signal.stop_loss,
                take_profit=signal.take_profit,
            )
            last_broker_note = receipt.broker_message

            # Solo registramos operación ejecutada si el bróker la aceptó realmente (o si es cuenta SIMULATOR)
            if not receipt.submitted_to_broker:
                await self._outbox.enqueue_event(
                    topic="BROKER_REJECTED",
                    title=f"⚠️ {account.broker} rechazó orden {symbol}",
                    message=receipt.broker_message,
                    payload={"symbol": symbol, "account": account.name},
                )
                continue

            executed_count += 1
            if account.broker == "SIMULATOR":
                won = random.random() < signal.hybrid_confidence
                pnl_usd = compute_realized_pnl(won, current_state.risk)
                updated_account = account.with_updated_balance(pnl_usd)
            else:
                pnl_usd = 0.0
                updated_account = await self._broker.refresh_account_snapshot(account)

            await self._accounts.save_account(updated_account)

            execution = TradeExecution(
                id=str(uuid.uuid4()),
                order_id=receipt.order_id,
                account_id=account.id,
                account_name=account.name,
                broker=account.broker,
                mode=account.mode.value,
                symbol=symbol,
                side=signal.side.value,
                amount_usd=current_state.risk.risk_per_trade_usd,
                entry_price=receipt.filled_avg_price or signal.last_price,
                stop_loss=signal.stop_loss,
                take_profit=signal.take_profit,
                pnl_usd=pnl_usd,
                pattern=signal.pattern,
                neural_confidence=signal.hybrid_confidence,
                status=receipt.status,
                broker_sync_note=receipt.broker_message,
            )
            await self._trades.record_trade(execution)
            await self._outbox.enqueue_event(
                topic="TRADE_EXECUTED",
                title=f"✅ {symbol} • {signal.side.value} ({account.broker})",
                message=f"Orden {receipt.order_id} • {receipt.broker_message}",
                payload={"symbol": symbol, "order_id": receipt.order_id},
            )

        summary = (
            f"Orden REAL enviada a {symbol} ({signal.side.value}) • {last_broker_note}"
            if executed_count > 0
            else f"{symbol} ({signal.side.value}): {last_broker_note}"
        )
        updated_state = replace(current_state, last_scan_at=now_iso, last_signal_summary=summary)
        return await self._state.save_state(updated_state)


class ExecuteManualOrderUseCase:
    """Permite enviar una orden de prueba o manual directa al bróker y verificar su Order ID real."""
    def __init__(
        self,
        account_repo: AccountRepositoryPort,
        trade_repo: TradeRepositoryPort,
        state_repo: BotStateRepositoryPort,
        broker_gateway: BrokerGatewayPort,
        outbox: OutboxNotificationPort,
    ):
        self._accounts = account_repo
        self._trades = trade_repo
        self._state = state_repo
        self._broker = broker_gateway
        self._outbox = outbox

    async def execute(self, symbol: str, side: str, amount_usd: Optional[float] = None) -> Dict[str, Any]:
        state = await self._state.get_state()
        accounts = await self._accounts.list_accounts()
        if not accounts:
            raise ValueError("No hay cuentas registradas. Agrega tu cuenta Alpaca primero.")

        targets = [a for a in accounts if a.is_active] or [accounts[0]]
        clean_sym = symbol.upper().strip() or state.selected_symbol
        clean_side = TradeSide.SELL if side.upper().strip() == "SELL" else TradeSide.BUY
        notional = float(amount_usd) if amount_usd and amount_usd > 0 else state.risk.risk_per_trade_usd

        candles = await self._broker.get_candles(clean_sym, limit=10)
        last_price = candles[-1].close if candles else 100.0
        sl, tp = compute_protection_levels(last_price, clean_side, state.risk)

        results = []
        for acc in targets:
            receipt = await self._broker.place_order(
                account=acc,
                symbol=clean_sym,
                side=clean_side.value,
                amount_usd=notional,
                entry_price=last_price,
                stop_loss=sl,
                take_profit=tp,
            )
            results.append({
                "account": acc.name,
                "broker": acc.broker,
                "order_id": receipt.order_id,
                "submitted": receipt.submitted_to_broker,
                "status": receipt.status,
                "message": receipt.broker_message,
            })
            if receipt.submitted_to_broker:
                execution = TradeExecution(
                    id=str(uuid.uuid4()),
                    order_id=receipt.order_id,
                    account_id=acc.id,
                    account_name=acc.name,
                    broker=acc.broker,
                    mode=acc.mode.value,
                    symbol=clean_sym,
                    side=clean_side.value,
                    amount_usd=notional,
                    entry_price=receipt.filled_avg_price or last_price,
                    stop_loss=sl,
                    take_profit=tp,
                    pnl_usd=0.0,
                    pattern="ORDEN_DIRECTA_MANUAL",
                    neural_confidence=1.0,
                    status=receipt.status,
                    broker_sync_note=receipt.broker_message,
                )
                await self._trades.record_trade(execution)
                await self._outbox.enqueue_event(
                    topic="MANUAL_ORDER",
                    title=f"⚡ Orden Directa {clean_sym} {clean_side.value}",
                    message=f"{acc.name}: {receipt.broker_message}",
                )
        return {"results": results}


class GetDashboardOverviewUseCase:
    def __init__(
        self,
        account_repo: AccountRepositoryPort,
        trade_repo: TradeRepositoryPort,
        state_repo: BotStateRepositoryPort,
        broker_gateway: BrokerGatewayPort,
        neural_engine: NeuralInferencePort,
    ):
        self._accounts = account_repo
        self._trades = trade_repo
        self._state = state_repo
        self._broker = broker_gateway
        self._neural = neural_engine

    async def execute(self) -> Dict[str, Any]:
        raw_accounts = await self._accounts.list_accounts()
        refreshed_accounts = [await self._broker.refresh_account_snapshot(a) for a in raw_accounts]
        for acc in refreshed_accounts:
            await self._accounts.save_account(acc)

        trades = await self._trades.list_trades(limit=40)
        bot_state = await self._state.get_state()

        symbol = bot_state.selected_symbol or "AAPL"
        candles = await self._broker.get_candles(symbol, limit=50)
        signal = self._neural.analyze_market(symbol, candles, bot_state.risk)
        metrics = aggregate_portfolio_metrics(refreshed_accounts, trades)

        broker_orders = []
        for acc in refreshed_accounts:
            if acc.broker == "ALPACA":
                broker_orders.extend(await self._broker.fetch_broker_recent_orders(acc, limit=10))

        return {
            "is_running": bot_state.is_running,
            "pause_reason": bot_state.pause_reason,
            "selected_symbol": symbol,
            "last_signal_summary": bot_state.last_signal_summary,
            **metrics,
            "neural_confidence": signal.hybrid_confidence,
            "neural_pattern": signal.pattern,
            "neural_trend": signal.trend_label,
            "params": {
                "risk_per_trade_usd": bot_state.risk.risk_per_trade_usd,
                "sl_percent": bot_state.risk.sl_percent,
                "tp_percent": bot_state.risk.tp_percent,
                "min_ml_confidence": bot_state.risk.min_ml_confidence,
            },
            "accounts": [
                {
                    "id": a.id,
                    "name": a.name,
                    "broker": a.broker,
                    "mode": a.mode.value,
                    "is_active": a.is_active,
                    "balance": a.balance,
                    "equity": a.equity,
                    "daily_pnl": a.daily_pnl,
                    "default_symbol": a.default_symbol,
                }
                for a in refreshed_accounts
            ],
            "recent_trades": [
                {
                    "id": t.id,
                    "order_id": t.order_id,
                    "symbol": t.symbol,
                    "side": t.side,
                    "account_name": t.account_name,
                    "broker": t.broker,
                    "pnl_usd": t.pnl_usd,
                    "confidence": t.neural_confidence,
                    "status": t.status,
                    "broker_sync_note": t.broker_sync_note,
                }
                for t in trades[:15]
            ],
            "broker_live_orders": broker_orders[:10],
        }


class ManageAccountsUseCase:
    def __init__(
        self,
        account_repo: AccountRepositoryPort,
        state_repo: BotStateRepositoryPort,
        outbox: OutboxNotificationPort,
        encrypt_fn,
        auto_start_default: bool = False,
    ):
        self._accounts = account_repo
        self._state = state_repo
        self._outbox = outbox
        self._encrypt = encrypt_fn
        self._auto_start = auto_start_default

    async def create_account(
        self,
        name: str,
        broker: str,
        mode: str,
        api_key: str,
        api_secret: str,
        initial_balance: float,
        default_symbol: str,
    ) -> TradingAccount:
        clean_broker = broker.upper().strip() or "SIMULATOR"
        clean_mode = AccountMode.LIVE if mode.upper().strip() == "LIVE" else AccountMode.PAPER
        clean_symbol = default_symbol.upper().strip() or "AAPL"

        account = TradingAccount(
            id=str(uuid.uuid4()),
            name=name.strip() or f"{clean_broker} {clean_mode.value}",
            broker=clean_broker,
            mode=clean_mode,
            initial_balance=float(initial_balance),
            balance=float(initial_balance),
            equity=float(initial_balance),
            daily_pnl=0.0,
            default_symbol=clean_symbol,
            is_active=self._auto_start,
            api_key_enc=self._encrypt(api_key.strip()),
            api_secret_enc=self._encrypt(api_secret.strip()),
        )
        saved = await self._accounts.save_account(account)
        current_state = await self._state.get_state()
        await self._state.save_state(replace(current_state, selected_symbol=clean_symbol))
        await self._outbox.enqueue_event("ACCOUNT_CREATED", "Cuenta vinculada", f"{saved.name} ({saved.mode.value})")
        return saved

    async def toggle_account(self, account_id: str) -> Optional[TradingAccount]:
        acc = await self._accounts.get_account(account_id)
        if not acc:
            return None
        updated = acc.with_active_state(not acc.is_active)
        await self._accounts.save_account(updated)
        if updated.is_active:
            st = await self._state.get_state()
            await self._state.save_state(
                replace(st, is_running=True, pause_reason="", selected_symbol=updated.default_symbol)
            )
        return updated

    async def delete_account(self, account_id: str) -> bool:
        return await self._accounts.delete_account(account_id)


class ControlBotUseCase:
    def __init__(
        self,
        account_repo: AccountRepositoryPort,
        state_repo: BotStateRepositoryPort,
        cycle_use_case: ExecuteAutonomousTradingCycleUseCase,
    ):
        self._accounts = account_repo
        self._state = state_repo
        self._cycle = cycle_use_case

    async def set_running(self, is_running: bool, symbol: Optional[str] = None, account_id: Optional[str] = None) -> BotState:
        current = await self._state.get_state()
        if not is_running:
            paused = replace(current, is_running=False, pause_reason="Detenido manualmente desde iPhone 16e.")
            return await self._state.save_state(paused)

        accounts = await self._accounts.list_accounts()
        if not accounts:
            raise ValueError("Registra primero una cuenta en la pestaña Cuentas.")

        if not any(a.is_active for a in accounts):
            # Priorizar cuenta real/broker API (ej. ALPACA) frente a SIMULATOR si el usuario no eligió una explícitamente
            broker_accs = [a for a in accounts if a.broker != "SIMULATOR"]
            default_pick = broker_accs[0] if broker_accs else accounts[0]
            target = next((a for a in accounts if a.id == account_id), default_pick)
            await self._accounts.save_account(target.with_active_state(True))

        next_symbol = symbol.upper().strip() if symbol else current.selected_symbol
        running_state = replace(current, is_running=True, pause_reason="", selected_symbol=next_symbol)
        await self._state.save_state(running_state)
        return await self._cycle.execute()

    async def update_risk_parameters(
        self,
        risk_per_trade_usd: Optional[float] = None,
        sl_percent: Optional[float] = None,
        tp_percent: Optional[float] = None,
        min_ml_confidence: Optional[float] = None,
    ) -> BotState:
        current = await self._state.get_state()
        r = current.risk
        new_risk = RiskParameters(
            risk_per_trade_usd=risk_per_trade_usd if risk_per_trade_usd is not None else r.risk_per_trade_usd,
            sl_percent=sl_percent if sl_percent is not None else r.sl_percent,
            tp_percent=tp_percent if tp_percent is not None else r.tp_percent,
            min_ml_confidence=min_ml_confidence if min_ml_confidence is not None else r.min_ml_confidence,
            daily_target_usd=r.daily_target_usd,
            daily_stop_loss_usd=r.daily_stop_loss_usd,
        )
        return await self._state.save_state(replace(current, risk=new_risk))


class AskRemyCopilotUseCase:
    def __init__(
        self,
        account_repo: AccountRepositoryPort,
        trade_repo: TradeRepositoryPort,
        state_repo: BotStateRepositoryPort,
        broker_gateway: BrokerGatewayPort,
        neural_engine: NeuralInferencePort,
        advisor: CopilotAdvisorPort,
        chat_store,
    ):
        self._accounts = account_repo
        self._trades = trade_repo
        self._state = state_repo
        self._broker = broker_gateway
        self._neural = neural_engine
        self._advisor = advisor
        self._chat = chat_store

    async def execute(self, user_message: str) -> Dict[str, Any]:
        await self._chat.save_message("user", user_message)
        accounts = await self._accounts.list_accounts()
        trades = await self._trades.list_trades(limit=30)
        bot_state = await self._state.get_state()
        candles = await self._broker.get_candles(bot_state.selected_symbol, limit=50)
        signal = self._neural.analyze_market(bot_state.selected_symbol, candles, bot_state.risk)
        history = await self._chat.get_history(limit=10)

        reply_data = await self._advisor.ask(user_message, accounts, trades, bot_state, signal, history)
        await self._chat.save_message("assistant", reply_data["reply"], {"engine": reply_data["engine"]})
        return reply_data
