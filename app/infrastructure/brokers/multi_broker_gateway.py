import math
import random
from dataclasses import replace
from datetime import datetime, timedelta, timezone
from typing import Any, Dict, List
import httpx

from app.domain.models import BrokerOrderReceipt, Candle, TradingAccount
from app.domain.ports import BrokerGatewayPort
from app.infrastructure.security.fernet_cipher import FernetCredentialCipher

BASE_ASSET_PRICES = {
    "AAPL": 230.00,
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

CRYPTO_SYMBOLS = {"BTC/USD", "ETH/USD", "SOL/USD", "DOGE/USD", "AVAX/USD"}


class MultiBrokerGateway(BrokerGatewayPort):
    def __init__(self, cipher: FernetCredentialCipher):
        self._cipher = cipher

    @staticmethod
    def _alpaca_base_url(mode: str) -> str:
        return "https://paper-api.alpaca.markets" if mode == "PAPER" else "https://api.alpaca.markets"

    async def refresh_account_snapshot(self, account: TradingAccount) -> TradingAccount:
        api_key = self._cipher.decrypt(account.api_key_enc)
        api_secret = self._cipher.decrypt(account.api_secret_enc)

        if account.broker == "ALPACA" and api_key and api_secret:
            base_url = self._alpaca_base_url(account.mode.value)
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

    async def fetch_broker_recent_orders(self, account: TradingAccount, limit: int = 15) -> List[Dict[str, Any]]:
        api_key = self._cipher.decrypt(account.api_key_enc)
        api_secret = self._cipher.decrypt(account.api_secret_enc)
        if account.broker != "ALPACA" or not api_key or not api_secret:
            return []

        base_url = self._alpaca_base_url(account.mode.value)
        try:
            async with httpx.AsyncClient(timeout=8.0) as client:
                resp = await client.get(
                    f"{base_url}/v2/orders",
                    params={"status": "all", "limit": limit, "direction": "desc"},
                    headers={"APCA-API-KEY-ID": api_key, "APCA-API-SECRET-KEY": api_secret},
                )
                if resp.status_code == 200:
                    orders = resp.json()
                    return [
                        {
                            "id": o.get("id", ""),
                            "symbol": o.get("symbol", ""),
                            "side": str(o.get("side", "")).upper(),
                            "status": o.get("status", ""),
                            "notional": o.get("notional") or o.get("qty") or "0",
                            "filled_avg_price": o.get("filled_avg_price") or "Pendiente",
                            "submitted_at": o.get("submitted_at", ""),
                        }
                        for o in orders
                    ]
        except Exception:
            pass
        return []

    async def get_candles(self, symbol: str, limit: int = 55) -> List[Candle]:
        clean_sym = symbol.upper().strip()
        if clean_sym in CRYPTO_SYMBOLS:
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
    ) -> BrokerOrderReceipt:
        clean_sym = symbol.upper().strip()
        clean_side = side.lower().strip()

        # ====================================================================
        # EJECUCIÓN REAL HACIA ALPACA REST API (/v2/orders)
        # ====================================================================
        if account.broker == "ALPACA":
            api_key = self._cipher.decrypt(account.api_key_enc)
            api_secret = self._cipher.decrypt(account.api_secret_enc)
            if not api_key or not api_secret:
                return BrokerOrderReceipt(
                    order_id="NO-KEY",
                    status="REJECTED",
                    submitted_to_broker=False,
                    broker_message="Faltan API Key o API Secret en la cuenta Alpaca.",
                )

            base_url = self._alpaca_base_url(account.mode.value)
            headers = {
                "APCA-API-KEY-ID": api_key,
                "APCA-API-SECRET-KEY": api_secret,
                "Content-Type": "application/json",
            }
            is_crypto = clean_sym in CRYPTO_SYMBOLS

            try:
                async with httpx.AsyncClient(timeout=12.0) as client:
                    # 1) Si es orden SELL en acciones de Alpaca, verificar si hay posición abierta;
                    #    las ventas en corto fraccionarias por 'notional' son rechazadas por Alpaca.
                    if clean_side == "sell" and not is_crypto:
                        pos_resp = await client.get(f"{base_url}/v2/positions/{clean_sym}", headers=headers)
                        if pos_resp.status_code != 200:
                            return BrokerOrderReceipt(
                                order_id="SKIP-SHORT",
                                status="SKIPPED",
                                submitted_to_broker=False,
                                broker_message=(
                                    f"Alpaca no permite venta corta fraccionaria en {clean_sym} sin posición previa. "
                                    "Usa BUY o opera Cripto (BTC/USD, ETH/USD) 24/7."
                                ),
                            )
                        # Cerrar posición existente en Alpaca
                        close_resp = await client.delete(f"{base_url}/v2/positions/{clean_sym}", headers=headers)
                        data = close_resp.json() if close_resp.content else {}
                        if close_resp.status_code in (200, 201, 204):
                            return BrokerOrderReceipt(
                                order_id=str(data.get("id", f"CLOSE-{clean_sym}")),
                                status=str(data.get("status", "ACCEPTED")).upper(),
                                submitted_to_broker=True,
                                broker_message=f"Posición {clean_sym} cerrada en Alpaca ({data.get('status', 'accepted')}).",
                            )

                    # 2) Construcción del payload oficial Alpaca /v2/orders
                    #    Cripto usa time_in_force='gtc' (opera 24/7); Acciones usan 'day' con notional >= $1.00
                    notional_val = round(max(1.0, float(amount_usd)), 2)
                    order_payload: Dict[str, Any] = {
                        "symbol": clean_sym,
                        "notional": str(notional_val),
                        "side": clean_side,
                        "type": "market",
                        "time_in_force": "gtc" if is_crypto else "day",
                    }

                    resp = await client.post(f"{base_url}/v2/orders", json=order_payload, headers=headers)
                    data = resp.json() if resp.content else {}

                    if resp.status_code in (200, 201):
                        real_id = str(data.get("id", ""))
                        real_status = str(data.get("status", "accepted")).upper()
                        avg_p = float(data.get("filled_avg_price") or entry_price)
                        return BrokerOrderReceipt(
                            order_id=real_id,
                            status=real_status,
                            submitted_to_broker=True,
                            broker_message=f"Alpaca OK • ID: {real_id[:8]}... ({real_status})",
                            filled_avg_price=avg_p,
                        )

                    # Capturar motivo exacto de Alpaca (ej. mercado cerrado, buying power, etc.)
                    err_msg = data.get("message") or f"HTTP {resp.status_code}"
                    return BrokerOrderReceipt(
                        order_id="ALPACA-ERR",
                        status="REJECTED",
                        submitted_to_broker=False,
                        broker_message=f"Alpaca rechazó la orden: {err_msg}",
                    )
            except Exception as exc:
                return BrokerOrderReceipt(
                    order_id="NET-ERR",
                    status="ERROR",
                    submitted_to_broker=False,
                    broker_message=f"Error de red conectando a Alpaca: {str(exc)}",
                )

        # ====================================================================
        # CUENTA SIMULATOR LOCAL
        # ====================================================================
        sim_id = f"SIM-{int(datetime.now(timezone.utc).timestamp())}-{random.randint(100, 999)}"
        return BrokerOrderReceipt(
            order_id=sim_id,
            status="FILLED",
            submitted_to_broker=True,
            broker_message=f"Simulador ejecutado ({sim_id})",
            filled_avg_price=entry_price,
        )
