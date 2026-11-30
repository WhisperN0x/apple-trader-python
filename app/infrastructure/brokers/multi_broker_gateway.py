import math
import random
from dataclasses import replace
from datetime import datetime, timedelta, timezone
from typing import List
import httpx

from app.domain.models import Candle, TradingAccount
from app.domain.ports import BrokerGatewayPort
from app.infrastructure.security.fernet_cipher import FernetCredentialCipher

BASE_ASSET_PRICES = {
    "AAPL": 229.50,
    "NVDA": 138.20,
    "TSLA": 342.10,
    "MSFT": 428.40,
    "BTC/USD": 96450.00,
    "ETH/USD": 3620.00,
    "SOL/USD": 238.50,
    "EUR_USD": 1.0585,
    "GBP_USD": 1.2710,
    "XAU_USD": 2655.00,
}


class MultiBrokerGateway(BrokerGatewayPort):
    def __init__(self, cipher: FernetCredentialCipher):
        self._cipher = cipher

    async def refresh_account_snapshot(self, account: TradingAccount) -> TradingAccount:
        api_key = self._cipher.decrypt(account.api_key_enc)
        api_secret = self._cipher.decrypt(account.api_secret_enc)

        if account.broker == "ALPACA" and api_key and api_secret:
            base_url = "https://paper-api.alpaca.markets" if account.mode.value == "PAPER" else "https://api.alpaca.markets"
            try:
                async with httpx.AsyncClient(timeout=8.0) as client:
                    resp = await client.get(
                        f"{base_url}/v2/account",
                        headers={"APCA-API-KEY-ID": api_key, "APCA-API-SECRET-KEY": api_secret},
                    )
                    if resp.status_code == 200:
                        data = resp.json()
                        equity = round(float(data.get("equity", account.balance)), 2)
                        cash = round(float(data.get("cash", equity)), 2)
                        last_eq = float(data.get("last_equity", equity))
                        return replace(account, balance=cash, equity=equity, daily_pnl=round(equity - last_eq, 2))
            except Exception:
                pass

        return account

    async def get_candles(self, symbol: str, limit: int = 55) -> List[Candle]:
        clean_sym = symbol.upper().strip()
        if clean_sym in ("BTC/USD", "ETH/USD", "SOL/USD"):
            pair = clean_sym.replace("/USD", "USDT")
            try:
                async with httpx.AsyncClient(timeout=6.0) as client:
                    resp = await client.get(
                        "https://api.binance.com/api/v3/klines",
                        params={"symbol": pair, "interval": "5m", "limit": limit},
                    )
                    if resp.status_code == 200:
                        rows = resp.json()
                        candles = [
                            Candle(
                                timestamp=int(r[0] // 1000),
                                open=round(float(r[1]), 4),
                                high=round(float(r[2]), 4),
                                low=round(float(r[3]), 4),
                                close=round(float(r[4]), 4),
                            )
                            for r in rows
                        ]
                        if candles:
                            return candles
            except Exception:
                pass

        base = BASE_ASSET_PRICES.get(clean_sym, 150.0)
        now = datetime.now(timezone.utc)
        bucket = int(now.timestamp() // 15)
        rng = random.Random(f"{clean_sym}-{bucket // 4}")
        price = base * (1.0 + math.sin(bucket / 25.0) * 0.004)
        vol_scale = base * (0.0018 if base < 10 else 0.0022)

        candles: List[Candle] = []
        for i in range(limit):
            ts = int((now - timedelta(minutes=5 * (limit - i))).timestamp())
            drift = math.sin((bucket + i) / 7.0) * vol_scale * 0.55
            shock = rng.uniform(-vol_scale, vol_scale)
            open_p = price
            close_p = max(0.0001, open_p + drift + shock)
            high_p = max(open_p, close_p) + abs(rng.uniform(0.1, 0.7)) * vol_scale
            low_p = max(0.0001, min(open_p, close_p) - abs(rng.uniform(0.1, 0.7)) * vol_scale)
            digits = 5 if base < 10 else 2
            candles.append(
                Candle(
                    timestamp=ts,
                    open=round(open_p, digits),
                    high=round(high_p, digits),
                    low=round(low_p, digits),
                    close=round(close_p, digits),
                )
            )
            price = close_p
        return candles

    async def place_order(
        self,
        account: TradingAccount,
        symbol: str,
        side: str,
        amount_usd: float,
        entry_price: float,
        stop_loss: float,
        take_profit: float,
    ) -> str:
        return f"ORD-{int(datetime.now(timezone.utc).timestamp())}-{random.randint(100, 999)}"
