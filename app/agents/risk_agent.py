def get_correlation_group(symbol: str) -> str:
    sym = symbol.upper()
    if any(k in sym for k in ("BTC", "ETH", "SOL", "BNB", "XRP", "ADA", "DOGE")):
        return "CRYPTO_BETA"
    if any(k in sym for k in ("EUR", "GBP", "AUD", "NZD", "CAD", "CHF", "JPY")):
        return "FOREX_MAJOR"
    if any(k in sym for k in ("XAU", "XAG", "GOLD", "SILVER")):
        return "METALS"
    if any(k in sym for k in ("AAPL", "NVDA", "TSLA", "MSFT", "AMZN", "META", "NAS100", "SPY", "QQQ")):
        return "US_EQUITIES"
    return f"OTHER_{sym}"


def check_correlation_and_exposure(
    symbol: str, open_trades: list[dict], bot_state: dict
) -> tuple[bool, str]:
    unique_open_symbols = {t["symbol"] for t in open_trades}
    if symbol in unique_open_symbols:
        return False, f"Ya existe una posición abierta en {symbol}."

    max_global = int(bot_state.get("max_concurrent_trades", 3))
    if len(unique_open_symbols) >= max_global:
        return False, f"Límite global de {max_global} activos simultáneos alcanzado."

    group = get_correlation_group(symbol)
    max_group = int(bot_state.get("max_per_correlation_group", 1))
    group_count = sum(1 for s in unique_open_symbols if get_correlation_group(s) == group)
    if group_count >= max_group:
        return False, f"Filtro anti-correlación ({group}): ya hay {group_count} activo(s) de este grupo abierto."

    return True, "OK"


def calculate_position_for_account(account: dict, signal: dict, size_multiplier: float = 1.0) -> dict:
    balance = float(account.get("balance", 0.0))
    risk_pct = float(account.get("risk_pct", 1.0))
    entry = float(signal["price"])
    sl = float(signal["stop_loss"])
    sl_distance = abs(entry - sl)

    if balance <= 0 or sl_distance <= 0:
        return {"allowed": False, "reason": "Saldo insuficiente o Stop Loss inválido", "units": 0.0, "risk_usd": 0.0}

    risk_usd = round(balance * (risk_pct / 100.0) * size_multiplier, 2)
    units = round(risk_usd / sl_distance, 4)

    return {
        "allowed": units > 0,
        "account_id": account["id"],
        "account_name": account["name"],
        "broker": account["broker"],
        "mode": account["mode"],
        "risk_usd": risk_usd,
        "units": units,
        "entry": entry,
        "stop_loss": sl,
        "take_profit": signal["take_profit"],
    }


def evaluate_global_risk_guards(bot_state: dict, active_accounts: list[dict]) -> dict:
    if not bot_state.get("is_running", False):
        return {"can_trade": False, "reason": "Bot en pausa (pulsa Operar para iniciar modo autónomo)."}

    if not active_accounts:
        return {"can_trade": False, "reason": "No hay cuentas encendidas (ON) para operar."}

    daily_pnl = float(bot_state.get("daily_pnl", 0.0))
    max_loss = float(bot_state.get("max_daily_loss", -3.50))
    trailing_floor = float(bot_state.get("trailing_floor", max_loss))

    if daily_pnl <= trailing_floor:
        return {
            "can_trade": False,
            "reason": f"Candado de protección activado (PnL ${daily_pnl:.2f} alcanzó piso ${trailing_floor:.2f}).",
        }

    return {"can_trade": True, "reason": "OK"}


def update_trailing_profit_lock(bot_state: dict, pnl_delta: float) -> dict:
    new_pnl = round(float(bot_state.get("daily_pnl", 0.0)) + pnl_delta, 2)
    peak = max(float(bot_state.get("peak_daily_pnl", 0.0)), new_pnl)
    base_floor = float(bot_state.get("max_daily_loss", -3.50))
    lock_ratio = float(bot_state.get("trailing_lock_ratio", 0.70))

    if peak >= 5.0:
        dynamic_floor = round(max(base_floor, peak * lock_ratio), 2)
    else:
        dynamic_floor = base_floor

    bot_state["daily_pnl"] = new_pnl
    bot_state["peak_daily_pnl"] = round(peak, 2)
    bot_state["trailing_floor"] = dynamic_floor
    return bot_state
