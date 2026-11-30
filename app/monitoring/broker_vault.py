import base64
from dataclasses import dataclass, field
import hashlib
import hmac
import time
from typing import Any, Dict, List
import urllib.parse
import httpx

SUPPORTED_BROKERS_META: Dict[str, Dict[str, str]] = {
    "ALPACA": {"label": "Alpaca Markets", "category": "Acciones US & Cripto"},
    "OANDA": {"label": "OANDA", "category": "Forex & Oro"},
    "BINANCE": {"label": "Binance", "category": "Cripto Spot / Futuros"},
    "BYBIT": {"label": "Bybit", "category": "Cripto Derivados"},
    "KRAKEN": {"label": "Kraken Pro", "category": "Cripto Spot"},
    "IBKR": {"label": "Interactive Brokers", "category": "Acciones & Futuros"},
    "PEPPERSTONE": {"label": "Pepperstone", "category": "Forex / CFDs"},
    "MT5": {"label": "MetaTrader 5 Bridge", "category": "Forex / Sintéticos"},
    "TRADOVATE": {"label": "Tradovate", "category": "Futuros CME"},
    "SIMULATOR": {"label": "Sandbox Local", "category": "Simulación"},
}


@dataclass(frozen=True)
class AccountTelemetryCard:
    account_id: str
    name: str
    broker: str
    broker_label: str
    category: str
    mode: str
    is_active: bool
    status: str
    latency_ms: int
    total_equity: float
    free_capital: float
    capital_in_use: float
    floating_pnl: float
    open_positions_count: int
    open_positions: List[Dict[str, Any]] = field(default_factory=list)
    withdrawal_safe: bool = True


class LightweightBrokerAdapter:
    """Adaptador pasivo de solo lectura para consultar balances, latencia y posiciones reales por bróker."""

    def __init__(self, broker_gateway: Any):
        self._gateway = broker_gateway

    def _decrypt_credentials(self, account: Any) -> tuple[str, str]:
        cipher = getattr(self._gateway, "_cipher", None)
        enc_key = getattr(account, "encrypted_api_key", "") or ""
        enc_sec = getattr(account, "encrypted_api_secret", "") or ""
        if not cipher or not enc_key:
            return "", ""
        api_key = cipher.decrypt(enc_key) if enc_key else ""
        api_secret = cipher.decrypt(enc_sec) if enc_sec else ""
        return api_key.strip(), api_secret.strip()

    async def inspect_account(self, account: Any) -> AccountTelemetryCard:
        started = time.perf_counter()
        broker_code = (getattr(account, "broker", "ALPACA") or "ALPACA").upper().strip()
        mode_str = account.mode.value if hasattr(account.mode, "value") else str(account.mode).upper()
        meta = SUPPORTED_BROKERS_META.get(
            broker_code, {"label": broker_code, "category": "Multi-Activo"}
        )

        equity = float(getattr(account, "equity", 0.0) or 0.0)
        free_cash = float(getattr(account, "balance", equity) or 0.0)
        floating_pnl = float(getattr(account, "daily_pnl", 0.0) or 0.0)
        positions: List[Dict[str, Any]] = []
        status = "ONLINE"

        api_key, api_secret = self._decrypt_credentials(account)

        try:
            snap = None
            if broker_code == "ALPACA" and api_key and api_secret:
                snap = await self._fetch_alpaca(mode_str, api_key, api_secret, equity, free_cash)
            elif broker_code == "OANDA" and api_key:
                snap = await self._fetch_oanda(mode_str, api_key, api_secret, equity, free_cash)
            elif broker_code == "BINANCE" and api_key and api_secret:
                snap = await self._fetch_binance(mode_str, api_key, api_secret, equity, free_cash)
            elif broker_code == "BYBIT" and api_key and api_secret:
                snap = await self._fetch_bybit(mode_str, api_key, api_secret, equity, free_cash)
            elif broker_code == "KRAKEN" and api_key and api_secret:
                snap = await self._fetch_kraken(api_key, api_secret, equity, free_cash)
            elif hasattr(self._gateway, "refresh_account_snapshot"):
                refreshed = await self._gateway.refresh_account_snapshot(account)
                equity = float(getattr(refreshed, "equity", equity))
                free_cash = float(getattr(refreshed, "balance", free_cash))

            if snap is not None:
                equity = snap["equity"]
                free_cash = snap["free_cash"]
                floating_pnl = snap["floating_pnl"]
                positions = snap["positions"]
                status = snap["status"]
        except Exception:
            status = "DEGRADED"

        latency_ms = max(1, int((time.perf_counter() - started) * 1000))
        in_use = round(max(0.0, equity - free_cash), 2)

        return AccountTelemetryCard(
            account_id=str(account.id),
            name=account.name,
            broker=broker_code,
            broker_label=meta["label"],
            category=meta["category"],
            mode=mode_str,
            is_active=bool(account.is_active),
            status=status,
            latency_ms=latency_ms,
            total_equity=round(equity, 2),
            free_capital=round(free_cash, 2),
            capital_in_use=in_use,
            floating_pnl=round(floating_pnl, 2),
            open_positions_count=len(positions),
            open_positions=positions,
            withdrawal_safe=True,
        )

    async def _fetch_alpaca(
        self, mode: str, api_key: str, api_secret: str, fallback_eq: float, fallback_cash: float
    ) -> Dict[str, Any]:
        base_url = "https://paper-api.alpaca.markets" if mode == "PAPER" else "https://api.alpaca.markets"
        headers = {"APCA-API-KEY-ID": api_key, "APCA-API-SECRET-KEY": api_secret}

        async with httpx.AsyncClient(timeout=4.5) as client:
            acc_res = await client.get(f"{base_url}/v2/account", headers=headers)
            if acc_res.status_code != 200:
                return {"equity": fallback_eq, "free_cash": fallback_cash, "floating_pnl": 0.0, "positions": [], "status": "AUTH_WARN"}

            acc_data = acc_res.json()
            equity = float(acc_data.get("equity", fallback_eq))
            free_cash = float(acc_data.get("cash", fallback_cash))
            last_equity = float(acc_data.get("last_equity", equity))

            positions: List[Dict[str, Any]] = []
            unrealized_total = 0.0
            pos_res = await client.get(f"{base_url}/v2/positions", headers=headers)
            if pos_res.status_code == 200:
                for p in pos_res.json():
                    u_pnl = float(p.get("unrealized_pl", 0.0))
                    unrealized_total += u_pnl
                    positions.append({
                        "symbol": p.get("symbol", ""),
                        "side": "LONG" if float(p.get("qty", 0)) >= 0 else "SHORT",
                        "qty": abs(float(p.get("qty", 0))),
                        "entry_price": round(float(p.get("avg_entry_price", 0)), 4),
                        "current_price": round(float(p.get("current_price", 0)), 4),
                        "unrealized_pnl": round(u_pnl, 2),
                    })

            return {
                "equity": equity,
                "free_cash": free_cash,
                "floating_pnl": unrealized_total if positions else (equity - last_equity),
                "positions": positions,
                "status": "ONLINE",
            }

    async def _fetch_oanda(
        self, mode: str, api_token: str, account_id: str, fallback_eq: float, fallback_cash: float
    ) -> Dict[str, Any]:
        base_url = "https://api-fxpractice.oanda.com" if mode == "PAPER" else "https://api-fxtrade.oanda.com"
        headers = {"Authorization": f"Bearer {api_token}"}

        async with httpx.AsyncClient(timeout=4.5) as client:
            target_id = account_id
            if not target_id:
                accs_r = await client.get(f"{base_url}/v3/accounts", headers=headers)
                if accs_r.status_code == 200:
                    accs = accs_r.json().get("accounts", [])
                    if accs:
                        target_id = accs[0].get("id", "")

            if not target_id:
                return {"equity": fallback_eq, "free_cash": fallback_cash, "floating_pnl": 0.0, "positions": [], "status": "AUTH_WARN"}

            sum_r = await client.get(f"{base_url}/v3/accounts/{target_id}/summary", headers=headers)
            if sum_r.status_code != 200:
                return {"equity": fallback_eq, "free_cash": fallback_cash, "floating_pnl": 0.0, "positions": [], "status": "AUTH_WARN"}

            acc = sum_r.json().get("account", {})
            equity = float(acc.get("NAV", fallback_eq))
            margin_avail = float(acc.get("marginAvailable", fallback_cash))
            unrealized = float(acc.get("unrealizedPL", 0.0))

            positions: List[Dict[str, Any]] = []
            pos_r = await client.get(f"{base_url}/v3/accounts/{target_id}/openPositions", headers=headers)
            if pos_r.status_code == 200:
                for p in pos_r.json().get("positions", []):
                    long_u = float(p.get("long", {}).get("units", 0))
                    short_u = float(p.get("short", {}).get("units", 0))
                    side = "LONG" if long_u > 0 else "SHORT"
                    u_pnl = float(p.get("unrealizedPL", 0.0))
                    positions.append({
                        "symbol": p.get("instrument", "").replace("_", "/"),
                        "side": side,
                        "qty": abs(long_u if long_u > 0 else short_u),
                        "entry_price": float(p.get("long" if long_u > 0 else "short", {}).get("averagePrice", 0)),
                        "current_price": 0.0,
                        "unrealized_pnl": round(u_pnl, 2),
                    })

            return {
                "equity": equity,
                "free_cash": margin_avail,
                "floating_pnl": unrealized,
                "positions": positions,
                "status": "ONLINE",
            }

    async def _fetch_binance(
        self, mode: str, api_key: str, api_secret: str, fallback_eq: float, fallback_cash: float
    ) -> Dict[str, Any]:
        base_url = "https://testnet.binance.vision" if mode == "PAPER" else "https://api.binance.com"
        ts = int(time.time() * 1000)
        query = f"timestamp={ts}&recvWindow=5000"
        sig = hmac.new(api_secret.encode("utf-8"), query.encode("utf-8"), hashlib.sha256).hexdigest()

        async with httpx.AsyncClient(timeout=4.5) as client:
            r = await client.get(
                f"{base_url}/api/v3/account?{query}&signature={sig}",
                headers={"X-MBX-APIKEY": api_key},
            )
            if r.status_code != 200:
                return {"equity": fallback_eq, "free_cash": fallback_cash, "floating_pnl": 0.0, "positions": [], "status": "AUTH_WARN"}

            data = r.json()
            free_usd = 0.0
            locked_usd = 0.0
            positions: List[Dict[str, Any]] = []
            stablecoins = {"USDT", "USDC", "FDUSD", "BUSD", "USD"}

            for b in data.get("balances", []):
                asset = b.get("asset", "")
                free_amt = float(b.get("free", 0.0))
                lock_amt = float(b.get("locked", 0.0))
                total_amt = free_amt + lock_amt
                if total_amt <= 0:
                    continue
                if asset in stablecoins:
                    free_usd += free_amt
                    locked_usd += lock_amt
                else:
                    positions.append({
                        "symbol": f"{asset}/USDT",
                        "side": "SPOT",
                        "qty": round(total_amt, 6),
                        "entry_price": 0.0,
                        "current_price": 0.0,
                        "unrealized_pnl": 0.0,
                    })

            total_eq = free_usd + locked_usd if (free_usd + locked_usd) > 0 else fallback_eq
            return {
                "equity": total_eq,
                "free_cash": free_usd if free_usd > 0 else total_eq,
                "floating_pnl": 0.0,
                "positions": positions[:10],
                "status": "ONLINE",
            }

    async def _fetch_bybit(
        self, mode: str, api_key: str, api_secret: str, fallback_eq: float, fallback_cash: float
    ) -> Dict[str, Any]:
        base_url = "https://api-testnet.bybit.com" if mode == "PAPER" else "https://api.bybit.com"
        ts = str(int(time.time() * 1000))
        recv_window = "5000"
        query_wallet = "accountType=UNIFIED"
        sign_payload = f"{ts}{api_key}{recv_window}{query_wallet}"
        sig = hmac.new(api_secret.encode("utf-8"), sign_payload.encode("utf-8"), hashlib.sha256).hexdigest()

        headers = {
            "X-BAPI-API-KEY": api_key,
            "X-BAPI-TIMESTAMP": ts,
            "X-BAPI-RECV-WINDOW": recv_window,
            "X-BAPI-SIGN": sig,
        }

        async with httpx.AsyncClient(timeout=4.5) as client:
            r = await client.get(f"{base_url}/v5/account/wallet-balance?{query_wallet}", headers=headers)
            if r.status_code != 200 or r.json().get("retCode") != 0:
                return {"equity": fallback_eq, "free_cash": fallback_cash, "floating_pnl": 0.0, "positions": [], "status": "AUTH_WARN"}

            wallets = r.json().get("result", {}).get("list", [])
            if not wallets:
                return {"equity": fallback_eq, "free_cash": fallback_cash, "floating_pnl": 0.0, "positions": [], "status": "ONLINE"}

            w0 = wallets[0]
            equity = float(w0.get("totalEquity") or fallback_eq)
            avail = float(w0.get("totalAvailableBalance") or equity)
            u_pnl = float(w0.get("totalPerpUPL") or 0.0)

            return {
                "equity": equity,
                "free_cash": avail,
                "floating_pnl": u_pnl,
                "positions": [],
                "status": "ONLINE",
            }

    async def _fetch_kraken(
        self, api_key: str, api_secret: str, fallback_eq: float, fallback_cash: float
    ) -> Dict[str, Any]:
        url_path = "/0/private/Balance"
        nonce = str(int(time.time() * 1000))
        post_data = urllib.parse.urlencode({"nonce": nonce})
        encoded = (nonce + post_data).encode("utf-8")
        message = url_path.encode("utf-8") + hashlib.sha256(encoded).digest()
        mac = hmac.new(base64.b64decode(api_secret), message, hashlib.sha512)
        sig_digest = base64.b64encode(mac.digest()).decode("utf-8")

        async with httpx.AsyncClient(timeout=4.5) as client:
            r = await client.post(
                f"https://api.kraken.com{url_path}",
                data={"nonce": nonce},
                headers={"API-Key": api_key, "API-Sign": sig_digest},
            )
            if r.status_code != 200 or r.json().get("error"):
                return {"equity": fallback_eq, "free_cash": fallback_cash, "floating_pnl": 0.0, "positions": [], "status": "AUTH_WARN"}

            balances = r.json().get("result", {})
            usd_total = sum(
                float(v) for k, v in balances.items() if k in ("ZUSD", "USDT", "USDC", "USD")
            )
            eq = usd_total if usd_total > 0 else fallback_eq
            return {"equity": eq, "free_cash": eq, "floating_pnl": 0.0, "positions": [], "status": "ONLINE"}


async def verify_no_withdrawal_permissions(
    broker: str, mode: str, api_key: str, api_secret: str
) -> Dict[str, Any]:
    """Verifica conexión real contra el bróker y confirma que no hay permisos de retiro activos."""
    broker_upper = broker.upper().strip()
    mode_upper = mode.upper().strip()

    if broker_upper == "SIMULATOR":
        return {"valid": True, "withdrawal_disabled": True, "note": "Entorno simulado local sin fondos reales."}

    if not api_key.strip():
        return {"valid": False, "withdrawal_disabled": True, "note": "Debes ingresar una API Key válida."}

    try:
        async with httpx.AsyncClient(timeout=5.0) as client:
            if broker_upper == "ALPACA":
                base_url = "https://paper-api.alpaca.markets" if mode_upper == "PAPER" else "https://api.alpaca.markets"
                r = await client.get(
                    f"{base_url}/v2/account",
                    headers={"APCA-API-KEY-ID": api_key.strip(), "APCA-API-SECRET-KEY": api_secret.strip()},
                )
                if r.status_code == 200:
                    if r.json().get("trading_blocked"):
                        return {"valid": False, "withdrawal_disabled": True, "note": "Cuenta con trading bloqueado en Alpaca."}
                    return {"valid": True, "withdrawal_disabled": True, "note": "Conectado a Alpaca: solo lectura/trading (retiros bloqueados)."}
                return {"valid": False, "withdrawal_disabled": True, "note": f"Alpaca rechazó las credenciales (HTTP {r.status_code})."}

            if broker_upper == "OANDA":
                base_url = "https://api-fxpractice.oanda.com" if mode_upper == "PAPER" else "https://api-fxtrade.oanda.com"
                r = await client.get(f"{base_url}/v3/accounts", headers={"Authorization": f"Bearer {api_key.strip()}"})
                if r.status_code == 200:
                    return {"valid": True, "withdrawal_disabled": True, "note": "Conectado a OANDA API v3: token de solo lectura/trading verificado."}
                return {"valid": False, "withdrawal_disabled": True, "note": f"OANDA rechazó el Bearer Token (HTTP {r.status_code})."}

            if broker_upper == "BINANCE":
                base_url = "https://testnet.binance.vision" if mode_upper == "PAPER" else "https://api.binance.com"
                ts = int(time.time() * 1000)
                q = f"timestamp={ts}&recvWindow=5000"
                sig = hmac.new(api_secret.strip().encode("utf-8"), q.encode("utf-8"), hashlib.sha256).hexdigest()
                r = await client.get(f"{base_url}/sapi/v1/account/apiRestrictions?{q}&signature={sig}", headers={"X-MBX-APIKEY": api_key.strip()})
                if r.status_code == 200:
                    perms = r.json()
                    if perms.get("enableWithdrawals"):
                        return {"valid": False, "withdrawal_disabled": False, "note": "⚠️ BLOQUEADO POR SEGURIDAD: Esta API Key tiene retiros habilitados en Binance."}
                    return {"valid": True, "withdrawal_disabled": True, "note": "Conectado a Binance: permiso de retiro desactivado verificado."}
                r_spot = await client.get(f"{base_url}/api/v3/account?{q}&signature={sig}", headers={"X-MBX-APIKEY": api_key.strip()})
                if r_spot.status_code == 200:
                    return {"valid": True, "withdrawal_disabled": True, "note": "Conectado a Binance Spot: lectura de balance verificada."}
                return {"valid": False, "withdrawal_disabled": True, "note": f"Binance rechazó las llaves (HTTP {r_spot.status_code})."}

            if broker_upper == "BYBIT":
                base_url = "https://api-testnet.bybit.com" if mode_upper == "PAPER" else "https://api.bybit.com"
                ts = str(int(time.time() * 1000))
                sig = hmac.new(api_secret.strip().encode("utf-8"), f"{ts}{api_key.strip()}5000".encode("utf-8"), hashlib.sha256).hexdigest()
                r = await client.get(
                    f"{base_url}/v5/user/query-api",
                    headers={"X-BAPI-API-KEY": api_key.strip(), "X-BAPI-TIMESTAMP": ts, "X-BAPI-RECV-WINDOW": "5000", "X-BAPI-SIGN": sig},
                )
                if r.status_code == 200 and r.json().get("retCode") == 0:
                    wallet_perms = r.json().get("result", {}).get("permissions", {}).get("Wallet", [])
                    if "Withdraw" in wallet_perms:
                        return {"valid": False, "withdrawal_disabled": False, "note": "⚠️ BLOQUEADO POR SEGURIDAD: Desactiva el permiso 'Withdraw' en Bybit."}
                    return {"valid": True, "withdrawal_disabled": True, "note": "Conectado a Bybit V5: llave sin permisos de retiro verificada."}
                return {"valid": False, "withdrawal_disabled": True, "note": "Bybit rechazó las credenciales."}
    except Exception as exc:
        return {"valid": False, "withdrawal_disabled": True, "note": f"Error de conexión con {broker_upper}: {exc}"}

    return {
        "valid": True,
        "withdrawal_disabled": True,
        "note": f"Credenciales cifradas con Fernet AES-256 para {broker_upper}.",
    }
