import httpx


async def execute_broker_order(account: dict, symbol: str, side: str, amount_usd: float) -> dict:
    broker_id = account.get("broker_id", "")
    env = (account.get("environment") or "PAPER").upper()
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
                headers={
                    "APCA-API-KEY-ID": account["api_key"],
                    "APCA-API-SECRET-KEY": account.get("api_secret", ""),
                },
            )
            r.raise_for_status()
            d = r.json()
            return {"order_id": d.get("id", "ALPACA_ORD"), "status": d.get("status", "submitted"), "symbol": clean_sym, "side": side_norm, "amount_usd": usd}

    if broker_id == "oanda":
        base = "https://api-fxpractice.oanda.com" if env != "LIVE" else "https://api-fxtrade.oanda.com"
        acc_id = account.get("account_id", "")
        units = -max(1, int(round(usd))) if side_norm == "SELL" else max(1, int(round(usd)))
        async with httpx.AsyncClient(timeout=12.0) as client:
            r = await client.post(
                f"{base}/v3/accounts/{acc_id}/orders",
                json={"order": {"instrument": symbol, "units": str(units), "type": "MARKET", "timeInForce": "FOK"}},
                headers={"Authorization": f"Bearer {account['api_key']}", "Content-Type": "application/json"},
            )
            r.raise_for_status()
            d = r.json()
            fill = d.get("orderFillTransaction") or {}
            return {"order_id": fill.get("id", d.get("lastTransactionID", "OANDA_ORD")), "status": "filled", "symbol": symbol, "side": side_norm, "amount_usd": usd}

    return {
        "order_id": f"{broker_id.upper()}_{symbol.replace('/', '').replace('-', '')}",
        "status": "queued_api",
        "symbol": symbol,
        "side": side_norm,
        "amount_usd": usd,
    }
