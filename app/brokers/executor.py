from datetime import datetime, timezone
from typing import Any, Dict, List, Optional
import httpx
import numpy as np
import pandas as pd
from app.config.crypto_vault import decrypt_secret
from app.config.settings import DEFAULT_ACCOUNT_EQUITY_USD


async def fetch_account_equity(account: Dict[str, Any]) -> Dict[str, Any]:
    broker_id = (account.get("broker_id") or "").lower()
    env = (account.get("environment") or "PAPER").upper()
    api_key = decrypt_secret(account.get("api_key", ""))
    api_secret = decrypt_secret(account.get("api_secret", ""))
    account_id = account.get("account_id", "")

    if broker_id == "alpaca" and api_key and api_secret:
        try:
            base_url = "https://paper-api.alpaca.markets" if env == "PAPER" else "https://api.alpaca.markets"
            headers = {"APCA-API-KEY-ID": api_key, "APCA-API-SECRET-KEY": api_secret}
            async with httpx.AsyncClient(timeout=6.0) as client:
                resp = await client.get(f"{base_url}/v2/account", headers=headers)
                if resp.status_code == 200:
                    data = resp.json()
                    equity = float(data.get("equity") or data.get("cash") or DEFAULT_ACCOUNT_EQUITY_USD)
                    return {"equity_usd": round(equity, 2), "source": f"ALPACA_{env}_LIVE_EQUITY"}
        except Exception:
            pass

    if broker_id == "oanda" and api_key and account_id:
        try:
            base_url = "https://api-fxpractice.oanda.com" if env == "PAPER" else "https://api-fxtrade.oanda.com"
            headers = {"Authorization": f"Bearer {api_key}"}
            async with httpx.AsyncClient(timeout=6.0) as client:
                resp = await client.get(f"{base_url}/v3/accounts/{account_id}/summary", headers=headers)
                if resp.status_code == 200:
                    acc_data = resp.json().get("account", {})
                    equity = float(acc_data.get("NAV") or acc_data.get("balance") or DEFAULT_ACCOUNT_EQUITY_USD)
                    return {"equity_usd": round(equity, 2), "source": f"OANDA_{env}_LIVE_NAV"}
        except Exception:
            pass

    fallback_eq = float(account.get("custom_equity_usd") or DEFAULT_ACCOUNT_EQUITY_USD)
    return {"equity_usd": round(fallback_eq, 2), "source": "CONFIGURED_BASELINE_EQUITY"}


async def fetch_open_positions(account: Dict[str, Any]) -> List[Dict[str, Any]]:
    """Consulta posiciones abiertas reales en Alpaca u OANDA para evitar duplicados y reconciliar PnL."""
    broker_id = (account.get("broker_id") or "").lower()
    env = (account.get("environment") or "PAPER").upper()
    api_key = decrypt_secret(account.get("api_key", ""))
    api_secret = decrypt_secret(account.get("api_secret", ""))
    account_id = account.get("account_id", "")

    if broker_id == "alpaca" and api_key and api_secret:
        try:
            base_url = "https://paper-api.alpaca.markets" if env == "PAPER" else "https://api.alpaca.markets"
            headers = {"APCA-API-KEY-ID": api_key, "APCA-API-SECRET-KEY": api_secret}
            async with httpx.AsyncClient(timeout=6.0) as client:
                resp = await client.get(f"{base_url}/v2/positions", headers=headers)
                if resp.status_code == 200 and isinstance(resp.json(), list):
                    return [
                        {
                            "symbol": str(p.get("symbol", "")),
                            "side": str(p.get("side", "long")).upper(),
                            "qty": float(p.get("qty", 0)),
                            "unrealized_pl": round(float(p.get("unrealized_pl", 0.0)), 2),
                            "market_value": round(float(p.get("market_value", 0.0)), 2),
                        }
                        for p in resp.json()
                    ]
        except Exception:
            pass

    if broker_id == "oanda" and api_key and account_id:
        try:
            base_url = "https://api-fxpractice.oanda.com" if env == "PAPER" else "https://api-fxtrade.oanda.com"
            headers = {"Authorization": f"Bearer {api_key}"}
            async with httpx.AsyncClient(timeout=6.0) as client:
                resp = await client.get(f"{base_url}/v3/accounts/{account_id}/openPositions", headers=headers)
                if resp.status_code == 200:
                    positions = resp.json().get("positions", [])
                    return [
                        {
                            "symbol": str(p.get("instrument", "")),
                            "unrealized_pl": round(float(p.get("unrealizedPL", 0.0)), 2),
                        }
                        for p in positions
                    ]
        except Exception:
            pass
    return []


async def fetch_market_candles(broker_id: str, symbol: str, environment: str = "PAPER", limit: int = 80) -> pd.DataFrame:
    if broker_id == "coinbase":
        try:
            product_id = symbol.replace("/", "-")
            url = f"https://api.exchange.coinbase.com/products/{product_id}/candles?granularity=300"
            async with httpx.AsyncClient(timeout=8.0) as client:
                resp = await client.get(url)
                if resp.status_code == 200 and isinstance(resp.json(), list) and len(resp.json()) >= 20:
                    rows = resp.json()[:limit]
                    rows.reverse()
                    df = pd.DataFrame(rows, columns=["time", "low", "high", "open", "close", "volume"])
                    for col in ["low", "high", "open", "close", "volume"]:
                        df[col] = df[col].astype(float)
                    return df
        except Exception:
            pass
    base = (
        2650.0 if "XAU" in symbol
        else 68000.0 if ("BTC" in symbol or "XBT" in symbol)
        else 510.0 if symbol in ("QQQ", "SPY", "META")
        else 195.0
    )
    return _synthetic_series(symbol, limit=limit, base_price=base)


def _synthetic_series(symbol: str, limit: int = 80, base_price: float = 150.0) -> pd.DataFrame:
    minute_bucket = int(datetime.now(timezone.utc).timestamp() // 300)
    seed = (sum(ord(ch) for ch in symbol) + minute_bucket) % 100000
    rng = np.random.default_rng(seed)
    returns = rng.normal(loc=0.0005, scale=0.0065, size=limit)
    closes = base_price * np.cumprod(1.0 + returns)
    opens = np.concatenate([[closes[0]], closes[:-1]])
    spread = np.abs(rng.normal(loc=0.0035, scale=0.0015, size=limit)) * closes
    highs = np.maximum(opens, closes) + spread
    lows = np.minimum(opens, closes) - spread
    volumes = rng.integers(100, 5000, size=limit).astype(float)
    return pd.DataFrame({
        "open": opens,
        "high": highs,
        "low": lows,
        "close": closes,
        "volume": volumes,
    })


async def execute_broker_order(
    account: Dict[str, Any],
    symbol: str,
    side: str,
    amount_usd: float,
    rr_ratio: float = 2.0,
    stop_loss_price: Optional[float] = None,
    take_profit_price: Optional[float] = None,
) -> Dict[str, Any]:
    broker_id = (account.get("broker_id") or "").lower()
    env = (account.get("environment") or "PAPER").upper()
    api_key = decrypt_secret(account.get("api_key", ""))
    api_secret = decrypt_secret(account.get("api_secret", ""))
    clean_side = "BUY" if str(side).upper() in ("BUY", "LONG") else "SELL"

    if broker_id == "alpaca" and api_key and api_secret and env in ("PAPER", "LIVE"):
        try:
            base_url = "https://paper-api.alpaca.markets" if env == "PAPER" else "https://api.alpaca.markets"
            url = f"{base_url}/v2/orders"
            alpaca_symbol = symbol.replace("/", "")
            payload: Dict[str, Any] = {
                "symbol": alpaca_symbol,
                "notional": round(float(amount_usd), 2),
                "side": "buy" if clean_side == "BUY" else "sell",
                "type": "market",
                "time_in_force": "day" if "/" not in symbol else "gtc",
            }
            if stop_loss_price and take_profit_price and "/" not in symbol:
                payload["order_class"] = "bracket"
                payload["stop_loss"] = {"stop_price": round(float(stop_loss_price), 4)}
                payload["take_profit"] = {"limit_price": round(float(take_profit_price), 4)}
            headers = {
                "APCA-API-KEY-ID": api_key,
                "APCA-API-SECRET-KEY": api_secret,
            }
            async with httpx.AsyncClient(timeout=10.0) as client:
                res = await client.post(url, json=payload, headers=headers)
                if res.status_code in (200, 201):
                    data = res.json()
                    return {
                        "mode": f"ALPACA_{env}_API",
                        "broker_id": broker_id,
                        "environment": env,
                        "symbol": symbol,
                        "side": clean_side,
                        "amount_usd": float(amount_usd),
                        "rr_ratio": rr_ratio,
                        "stop_loss_price": stop_loss_price,
                        "take_profit_price": take_profit_price,
                        "order_id": data.get("id", "alpaca-order"),
                        "status": data.get("status", "SUBMITTED").upper(),
                        "timestamp": datetime.now(timezone.utc).isoformat(),
                    }
        except Exception as exc:
            return {
                "mode": "API_ERROR_FALLBACK",
                "broker_id": broker_id,
                "environment": env,
                "symbol": symbol,
                "side": clean_side,
                "amount_usd": float(amount_usd),
                "rr_ratio": rr_ratio,
                "stop_loss_price": stop_loss_price,
                "take_profit_price": take_profit_price,
                "order_id": None,
                "status": f"ERROR: {exc}",
                "timestamp": datetime.now(timezone.utc).isoformat(),
            }

    return {
        "mode": f"{broker_id.upper()}_{env}_SIMULATED",
        "broker_id": broker_id,
        "environment": env,
        "symbol": symbol,
        "side": clean_side,
        "amount_usd": float(amount_usd),
        "rr_ratio": rr_ratio,
        "stop_loss_price": stop_loss_price,
        "take_profit_price": take_profit_price,
        "order_id": f"ord-{int(datetime.now(timezone.utc).timestamp() * 1000)}",
        "status": "FILLED_PAPER" if env == "PAPER" else "FILLED_LIVE_SIM",
        "timestamp": datetime.now(timezone.utc).isoformat(),
    }
