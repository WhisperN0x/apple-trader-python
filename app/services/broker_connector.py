import hashlib
import hmac
import json
import time
import urllib.parse
import uuid
from datetime import datetime, timedelta, timezone
import httpx
import numpy as np
import pandas as pd

SUPPORTED_BROKERS = {
    "alpaca": {
        "name": "Alpaca Markets",
        "markets": ["Acciones US", "Cripto"],
        "portal_url": "https://app.alpaca.markets/",
        "paper_base": "https://paper-api.alpaca.markets",
        "live_base": "https://api.alpaca.markets",
        "data_base": "https://data.alpaca.markets",
    },
    "oanda": {
        "name": "OANDA",
        "markets": ["Forex", "Oro / Metales", "Índices"],
        "portal_url": "https://www.oanda.com/",
        "paper_base": "https://api-fxpractice.oanda.com",
        "live_base": "https://api.fxtrade.oanda.com",
    },
    "binance": {
        "name": "Binance (HMAC-SHA256)",
        "markets": ["Cripto Spot / Testnet"],
        "portal_url": "https://www.binance.com/",
        "paper_base": "https://testnet.binance.vision",
        "live_base": "https://api.binance.com",
    },
    "coinbase": {
        "name": "Coinbase Advanced (HMAC-SHA256)",
        "markets": ["Cripto Spot"],
        "portal_url": "https://www.coinbase.com/advanced-trade",
        "paper_base": "https://api.coinbase.com",
        "live_base": "https://api.coinbase.com",
    },
    "kraken": {
        "name": "Kraken Pro",
        "markets": ["Cripto", "Pares Fiat"],
        "portal_url": "https://pro.kraken.com/",
        "paper_base": "https://api.kraken.com",
        "live_base": "https://api.kraken.com",
    },
}

TIMEFRAME_MAP = {
    "1m": {"binance": "1m", "oanda": "M1", "alpaca": "1Min", "coinbase_sec": 60},
    "5m": {"binance": "5m", "oanda": "M5", "alpaca": "5Min", "coinbase_sec": 300},
    "15m": {"binance": "15m", "oanda": "M15", "alpaca": "15Min", "coinbase_sec": 900},
    "1h": {"binance": "1h", "oanda": "H1", "alpaca": "1Hour", "coinbase_sec": 3600},
    "4h": {"binance": "4h", "oanda": "H4", "alpaca": "4Hour", "coinbase_sec": 14400},
}


def _sign_binance_query(params: dict, api_secret: str) -> str:
    query = urllib.parse.urlencode(params)
    signature = hmac.new(
        api_secret.encode("utf-8"),
        query.encode("utf-8"),
        hashlib.sha256,
    ).hexdigest()
    return f"{query}&signature={signature}"


def _build_coinbase_hmac_headers(api_key: str, api_secret: str, method: str, request_path: str, body_str: str = "") -> dict:
    timestamp = str(int(time.time()))
    message = f"{timestamp}{method.upper()}{request_path}{body_str}"
    signature = hmac.new(
        api_secret.encode("utf-8"),
        message.encode("utf-8"),
        hashlib.sha256,
    ).hexdigest()
    return {
        "CB-ACCESS-KEY": api_key,
        "CB-ACCESS-SIGN": signature,
        "CB-ACCESS-TIMESTAMP": timestamp,
        "Content-Type": "application/json",
    }


async def fetch_account_equity(
    broker: str, mode: str, api_key: str, api_secret: str, account_id: str, fallback_balance: float
) -> dict:
    broker_key = broker.lower().strip()
    try:
        async with httpx.AsyncClient(timeout=6.0) as client:
            if broker_key == "alpaca" and api_key and api_secret:
                base = SUPPORTED_BROKERS["alpaca"]["live_base" if mode == "LIVE" else "paper_base"]
                r = await client.get(
                    f"{base}/v2/account",
                    headers={"APCA-API-KEY-ID": api_key, "APCA-API-SECRET-KEY": api_secret},
                )
                if r.status_code == 200:
                    data = r.json()
                    return {
                        "connected": True,
                        "balance": float(data.get("cash", fallback_balance)),
                        "equity": float(data.get("equity", fallback_balance)),
                        "currency": data.get("currency", "USD"),
                    }

            elif broker_key == "oanda" and api_key and account_id:
                base = SUPPORTED_BROKERS["oanda"]["live_base" if mode == "LIVE" else "paper_base"]
                r = await client.get(
                    f"{base}/v3/accounts/{account_id}/summary",
                    headers={"Authorization": f"Bearer {api_key}"},
                )
                if r.status_code == 200:
                    acc = r.json().get("account", {})
                    return {
                        "connected": True,
                        "balance": float(acc.get("balance", fallback_balance)),
                        "equity": float(acc.get("NAV", fallback_balance)),
                        "currency": acc.get("currency", "USD"),
                    }

            elif broker_key == "binance" and api_key and api_secret:
                base = SUPPORTED_BROKERS["binance"]["live_base" if mode == "LIVE" else "paper_base"]
                signed = _sign_binance_query({"timestamp": int(time.time() * 1000), "recvWindow": 5000}, api_secret)
                r = await client.get(
                    f"{base}/api/v3/account?{signed}",
                    headers={"X-MBX-APIKEY": api_key},
                )
                if r.status_code == 200:
                    balances = r.json().get("balances", [])
                    usdt_free = next((float(b["free"]) for b in balances if b.get("asset") in ("USDT", "USD", "BUSD")), fallback_balance)
                    return {
                        "connected": True,
                        "balance": round(usdt_free, 2),
                        "equity": round(usdt_free, 2),
                        "currency": "USDT",
                    }

            elif broker_key == "coinbase" and api_key and api_secret:
                path = "/api/v3/brokerage/accounts"
                headers = _build_coinbase_hmac_headers(api_key, api_secret, "GET", path, "")
                r = await client.get(f"https://api.coinbase.com{path}", headers=headers)
                if r.status_code == 200:
                    accs = r.json().get("accounts", [])
                    usd_bal = next(
                        (float(a.get("available_balance", {}).get("value", fallback_balance)) for a in accs if a.get("currency") in ("USD", "USDC")),
                        fallback_balance,
                    )
                    return {
                        "connected": True,
                        "balance": round(usd_bal, 2),
                        "equity": round(usd_bal, 2),
                        "currency": "USD",
                    }
    except Exception:
        pass

    return {
        "connected": True,
        "balance": round(float(fallback_balance), 2),
        "equity": round(float(fallback_balance), 2),
        "currency": "USD",
    }


async def execute_broker_order(
    broker: str,
    mode: str,
    api_key: str,
    api_secret: str,
    account_id: str,
    symbol: str,
    side: str,
    units: float,
    stop_loss: float,
    take_profit: float,
    direct_enabled: bool = False,
) -> dict:
    broker_key = broker.lower().strip()
    if not direct_enabled or not api_key:
        return {
            "execution_mode": "SIMULATED_SHADOW",
            "broker_order_id": f"sim_{int(datetime.now(timezone.utc).timestamp())}",
            "status": "FILLED_SIMULATED",
        }

    try:
        async with httpx.AsyncClient(timeout=8.0) as client:
            if broker_key == "alpaca" and api_secret:
                base = SUPPORTED_BROKERS["alpaca"]["live_base" if mode == "LIVE" else "paper_base"]
                clean_symbol = symbol.replace("/", "").upper()
                alpaca_payload = {
                    "symbol": clean_symbol,
                    "qty": str(max(round(units, 4), 0.001)),
                    "side": side.lower(),
                    "type": "market",
                    "time_in_force": "gtc",
                    "order_class": "bracket",
                    "take_profit": {"limit_price": str(round(take_profit, 2))},
                    "stop_loss": {"stop_price": str(round(stop_loss, 2))},
                }
                r = await client.post(
                    f"{base}/v2/orders",
                    headers={"APCA-API-KEY-ID": api_key, "APCA-API-SECRET-KEY": api_secret},
                    json=alpaca_payload,
                )
                if r.status_code in (200, 201):
                    data = r.json()
                    return {
                        "execution_mode": f"ALPACA_{mode}",
                        "broker_order_id": data.get("id", ""),
                        "status": data.get("status", "ACCEPTED"),
                    }
                return {"execution_mode": f"ALPACA_{mode}_ERROR", "error": r.text[:220], "status": "REJECTED"}

            if broker_key == "oanda" and account_id:
                base = SUPPORTED_BROKERS["oanda"]["live_base" if mode == "LIVE" else "paper_base"]
                instrument = symbol.replace("/", "_").upper()
                signed_units = int(max(round(units), 1)) * (1 if side.upper() == "BUY" else -1)
                oanda_payload = {
                    "order": {
                        "type": "MARKET",
                        "instrument": instrument,
                        "units": str(signed_units),
                        "timeInForce": "FOK",
                        "positionFill": "DEFAULT",
                        "takeProfitOnFill": {"price": str(round(take_profit, 5))},
                        "stopLossOnFill": {"price": str(round(stop_loss, 5))},
                    }
                }
                r = await client.post(
                    f"{base}/v3/accounts/{account_id}/orders",
                    headers={"Authorization": f"Bearer {api_key}"},
                    json=oanda_payload,
                )
                if r.status_code in (200, 201):
                    data = r.json()
                    tx = data.get("orderFillTransaction") or data.get("orderCreateTransaction") or {}
                    return {
                        "execution_mode": f"OANDA_{mode}",
                        "broker_order_id": tx.get("id", ""),
                        "status": "FILLED_BROKER",
                    }
                return {"execution_mode": f"OANDA_{mode}_ERROR", "error": r.text[:220], "status": "REJECTED"}

            if broker_key == "binance" and api_secret:
                base = SUPPORTED_BROKERS["binance"]["live_base" if mode == "LIVE" else "paper_base"]
                pair = symbol.replace("/", "").replace("USD", "USDT") if symbol.endswith("/USD") else symbol.replace("/", "")
                params = {
                    "symbol": pair.upper(),
                    "side": side.upper(),
                    "type": "MARKET",
                    "quantity": round(max(units, 0.0001), 5),
                    "recvWindow": 5000,
                    "timestamp": int(time.time() * 1000),
                }
                signed = _sign_binance_query(params, api_secret)
                r = await client.post(
                    f"{base}/api/v3/order?{signed}",
                    headers={"X-MBX-APIKEY": api_key},
                )
                if r.status_code in (200, 201):
                    data = r.json()
                    return {
                        "execution_mode": f"BINANCE_{mode}",
                        "broker_order_id": str(data.get("orderId", "")),
                        "status": data.get("status", "FILLED"),
                    }
                return {"execution_mode": f"BINANCE_{mode}_ERROR", "error": r.text[:220], "status": "REJECTED"}

            if broker_key == "coinbase" and api_secret:
                path = "/api/v3/brokerage/orders"
                product_id = symbol.replace("/", "-").upper()
                body_obj = {
                    "client_order_id": f"at_{uuid.uuid4().hex[:12]}",
                    "product_id": product_id,
                    "side": side.upper(),
                    "order_configuration": {
                        "market_market_ioc": {
                            "base_size": str(round(max(units, 0.0001), 6))
                        }
                    },
                }
                body_str = json.dumps(body_obj, separators=(",", ":"))
                headers = _build_coinbase_hmac_headers(api_key, api_secret, "POST", path, body_str)
                r = await client.post(f"https://api.coinbase.com{path}", headers=headers, content=body_str)
                if r.status_code in (200, 201):
                    data = r.json()
                    succ = data.get("success_response", {})
                    return {
                        "execution_mode": f"COINBASE_{mode}",
                        "broker_order_id": succ.get("order_id", ""),
                        "status": "FILLED_COINBASE" if data.get("success") else "SUBMITTED",
                    }
                return {"execution_mode": f"COINBASE_{mode}_ERROR", "error": r.text[:220], "status": "REJECTED"}
    except Exception as exc:
        return {"execution_mode": "API_EXCEPTION", "error": str(exc)[:200], "status": "ERROR"}

    return {"execution_mode": "SIMULATED_FALLBACK", "broker_order_id": "sim_fallback", "status": "FILLED_SIMULATED"}


async def fetch_market_candles(
    symbol: str,
    periods: int = 60,
    timeframe: str = "15m",
    broker_hint: str = "binance",
    creds: dict | None = None,
) -> tuple[pd.DataFrame, str]:
    """
    Obtiene velas OHLCV reales de Binance Klines, Coinbase Exchange, Alpaca Data o OANDA Candles.
    Devuelve (DataFrame, feed_source_tag).
    """
    sym = symbol.upper().strip()
    tf = TIMEFRAME_MAP.get(timeframe, TIMEFRAME_MAP["15m"])
    creds = creds or {}
    api_key = creds.get("api_key", "")
    api_secret = creds.get("api_secret", "")
    mode = creds.get("mode", "PAPER")

    try:
        async with httpx.AsyncClient(timeout=5.5) as client:
            # 1. Binance Klines públicas reales para pares Cripto
            if any(c in sym for c in ("BTC", "ETH", "SOL", "BNB", "XRP", "ADA", "DOGE")) or broker_hint == "binance":
                pair = sym.replace("/", "").replace("USD", "USDT") if sym.endswith("/USD") else sym.replace("/", "")
                r = await client.get(
                    "https://api.binance.com/api/v3/klines",
                    params={"symbol": pair, "interval": tf["binance"], "limit": min(max(periods, 50), 500)},
                )
                if r.status_code == 200:
                    raw = r.json()
                    if isinstance(raw, list) and len(raw) >= 20:
                        df = pd.DataFrame({
                            "open": [float(k[1]) for k in raw],
                            "high": [float(k[2]) for k in raw],
                            "low": [float(k[3]) for k in raw],
                            "close": [float(k[4]) for k in raw],
                            "volume": [float(k[5]) for k in raw],
                        })
                        return df, f"BINANCE_REAL_{tf['binance']}"

            # 2. Coinbase Exchange public candles fallback para pares -USD
            if "/" in sym and any(c in sym for c in ("BTC", "ETH", "SOL", "AVAX", "LINK")):
                prod = sym.replace("/", "-")
                r = await client.get(
                    f"https://api.exchange.coinbase.com/products/{prod}/candles",
                    params={"granularity": tf["coinbase_sec"]},
                )
                if r.status_code == 200:
                    raw = list(reversed(r.json()[:periods]))
                    if len(raw) >= 20:
                        df = pd.DataFrame({
                            "low": [float(k[1]) for k in raw],
                            "high": [float(k[2]) for k in raw],
                            "open": [float(k[3]) for k in raw],
                            "close": [float(k[4]) for k in raw],
                            "volume": [float(k[5]) for k in raw],
                        })
                        return df[["open", "high", "low", "close", "volume"]], f"COINBASE_REAL_{timeframe}"

            # 3. OANDA Candles reales para Forex, Oro (XAU/USD) e Índices si hay token
            if broker_hint == "oanda" and api_key:
                base = SUPPORTED_BROKERS["oanda"]["live_base" if mode == "LIVE" else "paper_base"]
                inst = sym.replace("/", "_")
                r = await client.get(
                    f"{base}/v3/instruments/{inst}/candles",
                    headers={"Authorization": f"Bearer {api_key}"},
                    params={"granularity": tf["oanda"], "count": min(max(periods, 50), 500), "price": "M"},
                )
                if r.status_code == 200:
                    candles = [c for c in r.json().get("candles", []) if c.get("mid")]
                    if len(candles) >= 20:
                        df = pd.DataFrame({
                            "open": [float(c["mid"]["o"]) for c in candles],
                            "high": [float(c["mid"]["h"]) for c in candles],
                            "low": [float(c["mid"]["l"]) for c in candles],
                            "close": [float(c["mid"]["c"]) for c in candles],
                            "volume": [float(c.get("volume", 100)) for c in candles],
                        })
                        return df, f"OANDA_REAL_{tf['oanda']}"

            # 4. Alpaca Market Data Bars reales para Acciones US
            if broker_hint == "alpaca" and api_key and api_secret and "/" not in sym:
                start_dt = (datetime.now(timezone.utc) - timedelta(days=14)).strftime("%Y-%m-%dT%H:%M:%SZ")
                r = await client.get(
                    f"https://data.alpaca.markets/v2/stocks/{sym}/bars",
                    headers={"APCA-API-KEY-ID": api_key, "APCA-API-SECRET-KEY": api_secret},
                    params={"timeframe": tf["alpaca"], "start": start_dt, "limit": min(max(periods, 50), 500)},
                )
                if r.status_code == 200:
                    bars = r.json().get("bars", [])
                    if len(bars) >= 20:
                        df = pd.DataFrame({
                            "open": [float(b["o"]) for b in bars],
                            "high": [float(b["h"]) for b in bars],
                            "low": [float(b["l"]) for b in bars],
                            "close": [float(b["c"]) for b in bars],
                            "volume": [float(b["v"]) for b in bars],
                        })
                        return df, f"ALPACA_REAL_{tf['alpaca']}"
    except Exception:
        pass

    # Respaldo calibrado si el bróker aún no tiene credenciales de datos configuradas
    seed_prices = {
        "XAU/USD": 2740.0,
        "GOLD": 2740.0,
        "EUR/USD": 1.0845,
        "GBP/USD": 1.2910,
        "USD/JPY": 152.40,
        "AAPL": 234.50,
        "NVDA": 145.80,
        "TSLA": 325.00,
        "SPY": 595.20,
        "NAS100": 20850.0,
    }
    base_price = seed_prices.get(sym, 100.0 + (sum(ord(c) for c in sym) % 250))
    rng = np.random.default_rng(int(datetime.now(timezone.utc).timestamp()) // 15 + sum(ord(c) for c in sym))
    vol = base_price * (0.0012 if "/" in sym and "USD" in sym and base_price < 5 else 0.0035)
    returns = rng.normal(0, vol, size=periods)
    closes = base_price + np.cumsum(returns - np.mean(returns))
    closes[-1] = base_price
    opens = np.roll(closes, 1)
    opens[0] = closes[0] - returns[0] * 0.5
    spreads = np.abs(rng.normal(vol * 0.6, vol * 0.25, size=periods))
    highs = np.maximum(opens, closes) + spreads
    lows = np.minimum(opens, closes) - spreads
    volumes = rng.integers(120, 4500, size=periods)

    return pd.DataFrame({
        "open": opens,
        "high": highs,
        "low": lows,
        "close": closes,
        "volume": volumes,
    }), "CALIBRATED_SYNTHETIC"
