import math
import random
from abc import ABC, abstractmethod
from typing import Dict, List


class BaseBrokerAdapter(ABC):
    @abstractmethod
    def get_price_series(self, symbol: str, points: int = 36) -> List[float]:
        pass


class MarketSimulationAdapter(BaseBrokerAdapter):
    """Genera series de precios realistas por activo y calcula precios actuales."""

    BASE_PRICES: Dict[str, float] = {
        "BTC/USD": 91450.0,
        "ETH/USD": 3280.0,
        "SOL/USD": 188.5,
        "AAPL": 234.8,
        "NVDA": 142.6,
        "XAU/USD": 2745.0,
        "EUR/USD": 1.0845,
    }

    def _seed_for_symbol(self, symbol: str) -> int:
        return sum((idx + 1) * ord(ch) for idx, ch in enumerate(symbol.upper()))

    def get_price_series(self, symbol: str, points: int = 36) -> List[float]:
        clean = symbol.strip().upper() or "BTC/USD"
        base = self.BASE_PRICES.get(clean, 100.0 + (self._seed_for_symbol(clean) % 400))
        rng = random.Random(self._seed_for_symbol(clean))
        volatility = base * (0.008 if "USD" in clean and len(clean) <= 7 and "/" in clean else 0.006)
        series: List[float] = []
        current = base
        for i in range(points):
            wave = math.sin(i * 0.35) * volatility * 0.5
            step = rng.uniform(-volatility, volatility) + wave
            current = max(0.0001, round(current + step, 4 if base < 10 else 2))
            series.append(current)
        return series
