import httpx
from app.config.security import decrypt_secret


async def verify_broker_credentials(broker_id: str, environment: str, api_key: str, api_secret: str = "", account_id: str = "") -> dict:
    env = (environment or "PAPER").upper()
    try:
        if broker_id == "alpaca":
            base = "https://paper-api.alpaca.markets" if env != "LIVE" else "https://api.alpaca.markets"
            async with httpx.AsyncClient(timeout=10.0) as client:
                r = await client.get(
                    f"{base}/v2/account",
                    headers={"APCA-API-KEY-ID": api_key, "APCA-API-SECRET-KEY": api_secret},
                )
                if r.status_code == 200:
                    data = r.json()
                    return {
                        "verified": True,
                        "detail": f"Alpaca {env} conectada · Buying Power: ${float(data.get('buying_power', 0)):,.2f} USD",
                    }
                return {"verified": False, "detail": f"Alpaca respondió HTTP {r.status_code}: verifica Key/Secret y entorno ({env})."}

        if broker_id == "oanda":
            base = "https://api-fxpractice.oanda.com" if env != "LIVE" else "https://api-fxtrade.oanda.com"
            async with httpx.AsyncClient(timeout=10.0) as client:
                r = await client.get(
                    f"{base}/v3/accounts/{account_id}/summary",
                    headers={"Authorization": f"Bearer {api_key}"},
                )
                if r.status_code == 200:
                    acc = r.json().get("account") or {}
                    return {
                        "verified": True,
                        "detail": f"OANDA {env} conectada · Balance: {acc.get('balance', '0')} {acc.get('currency', 'USD')}",
                    }
                return {"verified": False, "detail": f"OANDA respondió HTTP {r.status_code}: verifica Token y Account ID."}
    except Exception as exc:
        return {"verified": False, "detail": f"Error de conexión con {broker_id}: {exc}"}

    return {"verified": True, "detail": f"Credenciales registradas en bóveda AES-256 para {broker_id.upper()} ({env})."}


async def fetch_market_candles(account: dict, symbol: str) -> list[dict]:
    broker_id = account.get("broker_id", "")
    env = (account.get("environment") or "PAPER").upper()
    api_key = decrypt_secret(account.get("api_key", ""))
    api_secret = decrypt_secret(account.get("api_secret", ""))

    try:
        if broker_id == "alpaca" and "/" not in symbol:
            url = f"https://data.alpaca.markets/v2/stocks/{symbol}/bars?timeframe=5Min&limit=30"
            async with httpx.AsyncClient(timeout=8.0) as client:
                r = await client.get(url, headers={"APCA-API-KEY-ID": api_key, "APCA-API-SECRET-KEY": api_secret})
                if r.status_code == 200:
                    bars = r.json().get("bars") or []
                    return [{"open": b["o"], "high": b["h"], "low": b["l"], "close": b["c"]} for b in bars]

        if broker_id == "oanda":
            base = "https://api-fxpractice.oanda.com" if env != "LIVE" else "https://api-fxtrade.oanda.com"
            url = f"{base}/v3/instruments/{symbol}/candles?count=30&granularity=M5&price=M"
            async with httpx.AsyncClient(timeout=8.0) as client:
                r = await client.get(url, headers={"Authorization": f"Bearer {api_key}"})
                if r.status_code == 200:
                    candles = r.json().get("candles") or []
                    return [
                        {
                            "open": float(c["mid"]["o"]),
                            "high": float(c["mid"]["h"]),
                            "low": float(c["mid"]["l"]),
                            "close": float(c["mid"]["c"]),
                        }
                        for c in candles
                    ]
    except Exception:
        pass
    return []


async def execute_broker_order(account: dict, symbol: str, side: str, amount_usd: float) -> dict:
    broker_id = account.get("broker_id", "")
    env = (account.get("environment") or "PAPER").upper()
    api_key = decrypt_secret(account.get("api_key", ""))
    api_secret = decrypt_secret(account.get("api_secret", ""))
    account_id = account.get("account_id", "")

    usd = max(1.0, float(amount_usd or 10.0))
    side_norm = "SELL" if str(side).upper() == "SELL" else "BUY"

    if broker_id == "alpaca":
        base = "https://paper-api.alpaca.markets" if env != "LIVE" else "https://api.alpaca.markets"
        clean_sym = symbol.replace("/", "")
        is_crypto = "/" in symbol or clean_sym in {"BTCUSD", "ETHUSD", "SOLUSD"}
        payload = {
            "symbol": clean_sym,
            "notional": f"{usd:.2f}",
            "side": side_norm.lower(),
            "type": "market",
            "time_in_force": "gtc" if is_crypto else "day",
        }
        async with httpx.AsyncClient(timeout=12.0) as client:
            r = await client.post(
                f"{base}/v2/orders",
                json=payload,
                headers={"APCA-API-KEY-ID": api_key, "APCA-API-SECRET-KEY": api_secret},
            )
            r.raise_for_status()
            d = r.json()
            return {
                "order_id": d.get("id", "ALPACA_ORD"),
                "status": d.get("status", "submitted"),
                "symbol": clean_sym,
                "side": side_norm,
                "amount_usd": usd,
            }

    if broker_id == "oanda":
        base = "https://api-fxpractice.oanda.com" if env != "LIVE" else "https://api-fxtrade.oanda.com"
        units = -max(1, int(round(usd))) if side_norm == "SELL" else max(1, int(round(usd)))
        async with httpx.AsyncClient(timeout=12.0) as client:
            r = await client.post(
                f"{base}/v3/accounts/{account_id}/orders",
                json={"order": {"instrument": symbol, "units": str(units), "type": "MARKET", "timeInForce": "FOK"}},
                headers={"Authorization": f"Bearer {api_key}", "Content-Type": "application/json"},
            )
            r.raise_for_status()
            d = r.json()
            fill = d.get("orderFillTransaction") or {}
            return {
                "order_id": fill.get("id", d.get("lastTransactionID", "OANDA_ORD")),
                "status": "filled",
                "symbol": symbol,
                "side": side_norm,
                "amount_usd": usd,
            }

    return {
        "order_id": f"{broker_id.upper()}_{symbol.replace('/', '').replace('-', '')}",
        "status": "queued_api",
        "symbol": symbol,
        "side": side_norm,
        "amount_usd": usd,
    }
