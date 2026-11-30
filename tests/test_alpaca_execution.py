import asyncio
from app.application.use_cases import ControlBotUseCase, ExecuteAutonomousTradingCycleUseCase, ManageAccountsUseCase
from app.domain.models import BrokerOrderReceipt, Candle, NeuralSignal, RiskParameters, TradeSide
from app.domain.ports import BrokerGatewayPort, NeuralInferencePort
from app.infrastructure.notifications.outbox_dispatcher import TransactionalOutboxDispatcher
from app.infrastructure.persistence.mongo_repositories import (
    MongoAccountRepository,
    MongoBotStateRepository,
    MongoConnectionManager,
    MongoTradeRepository,
)


class StubAlpacaGateway(BrokerGatewayPort):
    async def get_candles(self, symbol: str, limit: int = 55):
        return [Candle(timestamp=i * 300, open=100.0, high=101.0, low=99.0, close=100.5) for i in range(limit)]

    async def refresh_account_snapshot(self, account):
        return account

    async def fetch_broker_recent_orders(self, account, limit: int = 15):
        return []

    async def place_order(self, account, symbol, side, amount_usd, entry_price, stop_loss, take_profit) -> BrokerOrderReceipt:
        return BrokerOrderReceipt(
            order_id="alpaca-uuid-999",
            status="ACCEPTED",
            submitted_to_broker=True,
            broker_message="Alpaca OK • ID: alpaca-uuid-999",
            filled_avg_price=entry_price,
        )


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


def test_bot_prioritizes_real_broker_over_simulator():
    async def run_flow():
        conn = MongoConnectionManager("", "test_alpaca_db")
        acc_repo = MongoAccountRepository(conn)
        trade_repo = MongoTradeRepository(conn)
        state_repo = MongoBotStateRepository(conn)
        outbox = TransactionalOutboxDispatcher(conn)
        broker = StubAlpacaGateway()
        neural = StubNeuralEngine()

        manage_uc = ManageAccountsUseCase(acc_repo, state_repo, outbox, encrypt_fn=lambda x: x, auto_start_default=False)
        cycle_uc = ExecuteAutonomousTradingCycleUseCase(acc_repo, trade_repo, state_repo, broker, neural, outbox)
        bot_uc = ControlBotUseCase(acc_repo, state_repo, cycle_uc)

        await manage_uc.create_account("Simulador", "SIMULATOR", "PAPER", "", "", 1000.0, "AAPL")
        alpaca_acc = await manage_uc.create_account("Alpaca Fabian", "ALPACA", "PAPER", "PK_TEST", "SEC_TEST", 100000.0, "BTC/USD")

        await bot_uc.set_running(True, "BTC/USD")
        trades = await trade_repo.list_trades()
        assert len(trades) == 1
        assert trades[0].account_id == alpaca_acc.id
        assert trades[0].order_id == "alpaca-uuid-999"

    asyncio.run(run_flow())
