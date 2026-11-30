from abc import ABC, abstractmethod
from typing import Any, Dict, List, Optional
from app.domain.models import (
    BotState,
    BrokerOrderReceipt,
    Candle,
    NeuralSignal,
    RiskParameters,
    TradeExecution,
    TradingAccount,
)


class AccountRepositoryPort(ABC):
    @abstractmethod
    async def list_accounts(self) -> List[TradingAccount]:
        ...

    @abstractmethod
    async def get_account(self, account_id: str) -> Optional[TradingAccount]:
        ...

    @abstractmethod
    async def save_account(self, account: TradingAccount) -> TradingAccount:
        ...

    @abstractmethod
    async def delete_account(self, account_id: str) -> bool:
        ...


class TradeRepositoryPort(ABC):
    @abstractmethod
    async def list_trades(self, limit: int = 80) -> List[TradeExecution]:
        ...

    @abstractmethod
    async def record_trade(self, trade: TradeExecution) -> TradeExecution:
        ...


class BotStateRepositoryPort(ABC):
    @abstractmethod
    async def get_state(self) -> BotState:
        ...

    @abstractmethod
    async def save_state(self, state: BotState) -> BotState:
        ...


class BrokerGatewayPort(ABC):
    @abstractmethod
    async def get_candles(self, symbol: str, limit: int = 55) -> List[Candle]:
        ...

    @abstractmethod
    async def refresh_account_snapshot(self, account: TradingAccount) -> TradingAccount:
        ...

    @abstractmethod
    async def place_order(
        self,
        account: TradingAccount,
        symbol: str,
        side: str,
        amount_usd: float,
        entry_price: float,
        stop_loss: float,
        take_profit: float,
    ) -> BrokerOrderReceipt:
        ...

    @abstractmethod
    async def fetch_broker_recent_orders(self, account: TradingAccount, limit: int = 15) -> List[Dict[str, Any]]:
        ...


class NeuralInferencePort(ABC):
    @abstractmethod
    def analyze_market(self, symbol: str, candles: List[Candle], risk: RiskParameters) -> NeuralSignal:
        ...


class OutboxNotificationPort(ABC):
    @abstractmethod
    async def enqueue_event(self, topic: str, title: str, message: str, payload: Optional[Dict[str, Any]] = None) -> None:
        ...

    @abstractmethod
    async def flush_pending_events(self) -> int:
        ...


class CopilotAdvisorPort(ABC):
    @abstractmethod
    async def ask(
        self,
        user_message: str,
        accounts: List[TradingAccount],
        trades: List[TradeExecution],
        bot_state: BotState,
        signal: NeuralSignal,
        history: List[Dict[str, Any]],
    ) -> Dict[str, Any]:
        ...
