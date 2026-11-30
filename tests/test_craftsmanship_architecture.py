import asyncio
import inspect
from app.application.use_cases import ControlBotUseCase, ExecuteAutonomousTradingCycleUseCase, ManageAccountsUseCase
from app.domain import functional_core
from app.domain.models import Candle, NeuralSignal, RiskParameters, TradeSide
from app.domain.ports import BrokerGatewayPort, NeuralInferencePort
from app.infrastructure.notifications.outbox_dispatcher import TransactionalOutboxDispatcher
from app.infrastructure.persistence.mongo_repositories import (
    MongoAccountRepository,
    MongoBotStateRepository,
    MongoConnectionManager,
    MongoTradeRepository,
)


class StubBrokerGateway(BrokerGatewayPort):
    async def get_candles(self, symbol: str, limit: int = 55):
        return [Candle(timestamp=i * 300, open=100.0, high=101.0, low=99.0, close=100.5) for i in range(limit)]

    async def refresh_account_snapshot(self, account):
        return account

    async def place_order(self, account, symbol, side, amount_usd, entry_price, stop_loss, take_profit) -> str:
        return "ORD-TEST-16E"


class StubNeuralEngine(NeuralInferencePort):
    def analyze_market(self, symbol: str, candles, risk: RiskParameters) -> NeuralSignal:
        return NeuralSignal(
            symbol=symbol,
            last_price=100.5,
            rsi=29.0,
            pattern="PATRON_N_OB_ALCISTA",
            side=TradeSide.BUY,
            hybrid_confidence=0.85,
            trend_label="Alcista",
            stop_loss=99.2,
            take_profit=103.1,
        )


def test_functional_core_is_pure():
    for name, fn in inspect.getmembers(functional_core, inspect.isfunction):
        assert not inspect.iscoroutinefunction(fn), f"{name} debe ser una función pura síncrona"


def test_end_to_end_use_case_execution():
    async def run_flow():
        conn = MongoConnectionManager("", "test_16e_db")
        acc_repo = MongoAccountRepository(conn)
        trade_repo = MongoTradeRepository(conn)
        state_repo = MongoBotStateRepository(conn)
        outbox = TransactionalOutboxDispatcher(conn)
        broker = StubBrokerGateway()
        neural = StubNeuralEngine()

        manage_uc = ManageAccountsUseCase(acc_repo, state_repo, outbox, encrypt_fn=lambda x: x, auto_start_default=False)
        cycle_uc = ExecuteAutonomousTradingCycleUseCase(acc_repo, trade_repo, state_repo, broker, neural, outbox)
        bot_uc = ControlBotUseCase(acc_repo, state_repo, cycle_uc)

        acc = await manage_uc.create_account("iPhone 16e Demo", "SIMULATOR", "PAPER", "", "", 1000.0, "AAPL")
        assert acc.is_active is False

        new_state = await bot_uc.set_running(True, "AAPL", acc.id)
        assert new_state.is_running is True

        trades = await trade_repo.list_trades()
        assert len(trades) == 1
        assert trades[0].order_id == "ORD-TEST-16E"

    asyncio.run(run_flow())
