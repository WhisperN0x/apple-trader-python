import logging
import uuid
from typing import Any, Dict, List, Optional
from apscheduler.schedulers.asyncio import AsyncIOScheduler
from backend.core.database import db_manager
from backend.core.domain import (
    AccountCreateRequest,
    AccountUpdateRequest,
    BotSettingsPayload,
    WatchlistItemRequest,
    utc_now_iso,
)
from backend.core.security import decrypt_credentials, encrypt_credentials, mask_secret
from backend.services.broker_connectors import BROKER_CATALOG, BrokerConnectorService
from backend.services.ml_engine import ml_neural_engine
from backend.services.ml_gemini_service import gemini_audit_service
from backend.services.notification_service import NotificationService
from backend.services.rank_terror_engine import RankAndTerrorEngine
from backend.services.risk_manager import RiskAndAllocationManager
from backend.services.smc_analyzer import SMCQuantitativeAnalyzer

logger = logging.getLogger("apple_trader.orchestrator")


class TradingOrchestrator:
    """Orquestador Piloto Automático Total sincronizado con `apple_trader_v6_7`."""

    def __init__(self) -> None:
        self.scheduler = AsyncIOScheduler()
        self.scheduler_started = False

    async def initialize(self) -> None:
        await db_manager.connect()
        settings_doc = await self.get_bot_settings()
        trades = await self.list_trades(limit=300)
        ml_neural_engine.retrain_from_trades(trades)

        if not self.scheduler_started:
            self.scheduler.add_job(
                self.run_autonomous_cycle,
                "interval",
                minutes=max(1, int(settings_doc.get("scan_interval_minutes", 5))),
                id="autonomous_scanner",
                replace_existing=True,
            )
            self.scheduler.start()
            self.scheduler_started = True

    async def shutdown(self) -> None:
        if self.scheduler_started:
            self.scheduler.shutdown(wait=False)
            self.scheduler_started = False
        await db_manager.disconnect()

    async def list_accounts(self, refresh_balances: bool = False) -> List[Dict[str, Any]]:
        if db_manager.connected and db_manager.db is not None:
            docs = await db_manager.db["broker_accounts"].find({}, {"_id": 0}).to_list(length=300)
        else:
            docs = list(db_manager.memory_store["broker_accounts"])

        sanitized: List[Dict[str, Any]] = []
        for doc in docs:
            item = dict(doc)
            if refresh_balances:
                creds = decrypt_credentials(item.get("encrypted_credentials", ""))
                ok, info = await BrokerConnectorService.verify_and_fetch_balance(
                    item.get("broker", "ALPACA"),
                    item.get("environment", "DEMO"),
                    creds,
                )
                if ok:
                    item["balance"] = info["balance"]
                    item["equity"] = info["equity"]
                    item["currency"] = info.get("currency", "USD")
                    item["connection_status"] = "CONECTADA"
                    item["last_sync"] = utc_now_iso()
                    if db_manager.connected and db_manager.db is not None:
                        await db_manager.db["broker_accounts"].update_one(
                            {"account_id": item["account_id"]},
                            {
                                "$set": {
                                    "balance": item["balance"],
                                    "equity": item["equity"],
                                    "currency": item["currency"],
                                    "connection_status": item["connection_status"],
                                    "last_sync": item["last_sync"],
                                }
                            },
                        )
            item.pop("encrypted_credentials", None)
            sanitized.append(item)
        return sanitized

    async def create_account(self, payload: AccountCreateRequest) -> Dict[str, Any]:
        ok, info = await BrokerConnectorService.verify_and_fetch_balance(
            payload.broker,
            payload.environment,
            payload.credentials,
        )
        if not ok:
            raise ValueError(info.get("error", "No se pudo verificar la conexión con el bróker."))

        first_secret_hint = next(iter(payload.credentials.values()), "")
        account_doc = {
            "account_id": f"acc-{uuid.uuid4().hex[:10]}",
            "alias": payload.alias.strip(),
            "broker": payload.broker.upper(),
            "environment": payload.environment.upper(),
            "asset_classes": payload.asset_classes or BROKER_CATALOG[payload.broker.upper()]["asset_classes"],
            "encrypted_credentials": encrypt_credentials(payload.credentials),
            "masked_key": mask_secret(first_secret_hint),
            "active": payload.active,
            "balance": float(info.get("balance", 0.0)),
            "equity": float(info.get("equity", 0.0)),
            "currency": info.get("currency", "USD"),
            "connection_status": "CONECTADA",
            "source_collection": "broker_accounts",
            "last_sync": utc_now_iso(),
            "created_at": utc_now_iso(),
        }

        if db_manager.connected and db_manager.db is not None:
            await db_manager.db["broker_accounts"].insert_one(dict(account_doc))
        else:
            db_manager.memory_store["broker_accounts"].append(dict(account_doc))

        account_doc.pop("encrypted_credentials", None)
        return account_doc

    async def update_account(self, account_id: str, payload: AccountUpdateRequest) -> Dict[str, Any]:
        updates: Dict[str, Any] = {}
        if payload.alias is not None:
            updates["alias"] = payload.alias.strip()
        if payload.active is not None:
            updates["active"] = payload.active
        if payload.environment is not None:
            updates["environment"] = payload.environment.upper()
        if payload.credentials:
            updates["encrypted_credentials"] = encrypt_credentials(payload.credentials)
            updates["masked_key"] = mask_secret(next(iter(payload.credentials.values()), ""))

        if db_manager.connected and db_manager.db is not None:
            await db_manager.db["broker_accounts"].update_one({"account_id": account_id}, {"$set": updates})
            doc = await db_manager.db["broker_accounts"].find_one({"account_id": account_id}, {"_id": 0})
            if not doc:
                raise ValueError("Cuenta no encontrada en MongoDB Atlas.")
            doc.pop("encrypted_credentials", None)
            return doc

        for acc in db_manager.memory_store["broker_accounts"]:
            if acc["account_id"] == account_id:
                acc.update(updates)
                clean = dict(acc)
                clean.pop("encrypted_credentials", None)
                return clean
        raise ValueError("Cuenta no encontrada.")

    async def delete_account(self, account_id: str) -> None:
        if db_manager.connected and db_manager.db is not None:
            await db_manager.db["broker_accounts"].delete_one({"account_id": account_id})
            await db_manager.db["accounts"].delete_one({"account_id": account_id})
        else:
            db_manager.memory_store["broker_accounts"] = [
                a for a in db_manager.memory_store["broker_accounts"] if a["account_id"] != account_id
            ]

    async def verify_single_account(self, account_id: str) -> Dict[str, Any]:
        if db_manager.connected and db_manager.db is not None:
            doc = await db_manager.db["broker_accounts"].find_one({"account_id": account_id}, {"_id": 0})
        else:
            doc = next(
                (a for a in db_manager.memory_store["broker_accounts"] if a["account_id"] == account_id),
                None,
            )
        if not doc:
            raise ValueError("Cuenta no encontrada.")

        creds = decrypt_credentials(doc.get("encrypted_credentials", ""))
        ok, info = await BrokerConnectorService.verify_and_fetch_balance(
            doc.get("broker", "ALPACA"),
            doc.get("environment", "DEMO"),
            creds,
        )
        if not ok:
            raise ValueError(info.get("error", "No se pudo verificar la cuenta. Rota las llaves si cambiaste API_SECRET_KEY."))

        updates = {
            "balance": info["balance"],
            "equity": info["equity"],
            "currency": info.get("currency", "USD"),
            "connection_status": "CONECTADA",
            "last_sync": utc_now_iso(),
        }
        if db_manager.connected and db_manager.db is not None:
            await db_manager.db["broker_accounts"].update_one({"account_id": account_id}, {"$set": updates})
        else:
            doc.update(updates)

        result = dict(doc)
        result.update(updates)
        result.pop("encrypted_credentials", None)
        return result

    async def get_bot_settings(self) -> Dict[str, Any]:
        defaults = BotSettingsPayload().model_dump()
        if db_manager.connected and db_manager.db is not None:
            doc = await db_manager.db["bot_settings"].find_one({"settings_id": "global"}, {"_id": 0})
            if doc:
                defaults.update(doc)
        elif db_manager.memory_store["bot_settings"]:
            defaults.update(db_manager.memory_store["bot_settings"][0])
        return defaults

    async def save_bot_settings(self, payload: BotSettingsPayload) -> Dict[str, Any]:
        doc = payload.model_dump()
        doc["settings_id"] = "global"
        doc["updated_at"] = utc_now_iso()
        if db_manager.connected and db_manager.db is not None:
            await db_manager.db["bot_settings"].update_one(
                {"settings_id": "global"},
                {"$set": doc},
                upsert=True,
            )
        else:
            db_manager.memory_store["bot_settings"] = [doc]

        if self.scheduler_started:
            self.scheduler.reschedule_job(
                "autonomous_scanner",
                trigger="interval",
                minutes=max(1, int(payload.scan_interval_minutes)),
            )
        return doc

    async def list_watchlist(self) -> List[Dict[str, Any]]:
        if db_manager.connected and db_manager.db is not None:
            return await db_manager.db["watchlist"].find({}, {"_id": 0}).to_list(length=200)
        return list(db_manager.memory_store["watchlist"])

    async def add_watchlist_item(self, payload: WatchlistItemRequest) -> Dict[str, Any]:
        item = {
            "symbol": payload.symbol.upper().strip(),
            "asset_class": payload.asset_class.upper(),
            "timeframe": payload.timeframe,
            "broker": payload.broker.upper(),
            "enabled": payload.enabled,
            "created_at": utc_now_iso(),
        }
        if db_manager.connected and db_manager.db is not None:
            await db_manager.db["watchlist"].update_one(
                {"symbol": item["symbol"], "timeframe": item["timeframe"]},
                {"$set": item},
                upsert=True,
            )
        else:
            db_manager.memory_store["watchlist"] = [
                w
                for w in db_manager.memory_store["watchlist"]
                if not (w["symbol"] == item["symbol"] and w["timeframe"] == item["timeframe"])
            ]
            db_manager.memory_store["watchlist"].append(item)
        return item

    async def remove_watchlist_item(self, symbol: str, timeframe: str) -> None:
        sym = symbol.upper().strip()
        if db_manager.connected and db_manager.db is not None:
            await db_manager.db["watchlist"].delete_one({"symbol": sym, "timeframe": timeframe})
        else:
            db_manager.memory_store["watchlist"] = [
                w
                for w in db_manager.memory_store["watchlist"]
                if not (w["symbol"] == sym and w["timeframe"] == timeframe)
            ]

    async def list_trades(self, limit: int = 120) -> List[Dict[str, Any]]:
        if db_manager.connected and db_manager.db is not None:
            raw_trades = (
                await db_manager.db["trades"]
                .find({}, {"_id": 0})
                .sort("opened_at", -1)
                .to_list(length=limit)
            )
        else:
            raw_trades = list(db_manager.memory_store["trades"][:limit])

        enriched: List[Dict[str, Any]] = []
        for idx, t in enumerate(raw_trades):
            item = dict(t)
            item.setdefault("trade_id", f"trd-legacy-{idx + 1}")
            item.setdefault("account_alias", item.get("account_name") or item.get("broker") or "Cuenta Activa")
            item.setdefault("environment", "DEMO")
            item.setdefault("symbol", item.get("asset") or "ACTIVO")
            item.setdefault("timeframe", "15m")
            item.setdefault("side", "BUY")
            item.setdefault("entry_price", float(item.get("price") or item.get("open_price") or 0.0))
            item.setdefault("stop_loss", float(item.get("sl") or 0.0))
            item.setdefault("take_profit", float(item.get("tp") or 0.0))
            item.setdefault("status", str(item.get("status") or "OPEN").upper())
            item.setdefault("pnl_usd", float(item.get("pnl") or 0.0))
            item["global_rank"] = RankAndTerrorEngine.score_operation_global_rank(item)
            enriched.append(item)
        return enriched

    async def get_owned_symbols_only(self) -> List[Dict[str, str]]:
        """Devuelve únicamente los activos reales vinculados a tus cuentas, trades y watchlist (cero por defecto)."""
        symbols_map: Dict[str, Dict[str, str]] = {}
        trades = await self.list_trades(limit=200)
        for t in trades:
            sym = str(t.get("symbol") or "").upper().strip()
            if sym and sym != "ACTIVO":
                symbols_map[sym] = {
                    "symbol": sym,
                    "timeframe": t.get("timeframe", "15m"),
                    "source": "Operación",
                }

        watchlist = await self.list_watchlist()
        for w in watchlist:
            sym = str(w.get("symbol") or "").upper().strip()
            if sym:
                symbols_map[sym] = {
                    "symbol": sym,
                    "timeframe": w.get("timeframe", "15m"),
                    "source": "Watchlist",
                }
        return list(symbols_map.values())

    async def get_live_chart_snapshot(self, symbol: str, timeframe: str = "15m") -> Dict[str, Any]:
        clean_sym = symbol.upper().strip()
        candles = await BrokerConnectorService.fetch_market_ohlcv(
            broker="ALPACA",
            symbol=clean_sym,
            timeframe=timeframe,
            bars=65,
        )
        smc_report = SMCQuantitativeAnalyzer.analyze_candles(clean_sym, timeframe, candles)
        bot_cfg = await self.get_bot_settings()
        ml_report = ml_neural_engine.predict_probability(
            smc_report["features"],
            model_type=bot_cfg.get("ml_model_type", "ENSEMBLE_LSTM_RF"),
        )
        trades = await self.list_trades(limit=100)
        matching_trade = next(
            (t for t in trades if str(t.get("symbol", "")).upper() == clean_sym and t.get("status") == "OPEN"),
            None,
        )
        if not matching_trade:
            matching_trade = next(
                (t for t in trades if str(t.get("symbol", "")).upper() == clean_sym),
                None,
            )

        market_open = (
            True
            if BrokerConnectorService.is_crypto_symbol(clean_sym)
            else BrokerConnectorService.is_us_equity_market_open()
        )
        return {
            "symbol": clean_sym,
            "timeframe": timeframe,
            "market_open": market_open,
            "market_status_note": (
                "Mercado 24/7 Activo"
                if BrokerConnectorService.is_crypto_symbol(clean_sym)
                else ("Sesión Regular Abierta" if market_open else "Mercado Cerrado (Fin de semana / Fuera de horario NYSE)")
            ),
            "candles": candles,
            "smc": smc_report,
            "ml": ml_report,
            "active_trade": matching_trade,
        }

    async def close_trade(self, trade_id: str, exit_price: Optional[float] = None) -> Dict[str, Any]:
        trades = await self.list_trades(limit=300)
        trade = next((t for t in trades if t.get("trade_id") == trade_id), None)
        if not trade:
            raise ValueError("Operación no encontrada.")
        if trade.get("status") != "OPEN":
            return trade

        candles = await BrokerConnectorService.fetch_market_ohlcv(
            broker=trade.get("broker", "ALPACA"),
            symbol=trade.get("symbol", ""),
            timeframe=trade.get("timeframe", "15m"),
            bars=20,
        )
        close_px = float(exit_price) if exit_price else float(candles[-1]["close"])
        entry_px = float(trade["entry_price"])
        units = float(trade.get("units") or 1.0)
        raw_pnl = (close_px - entry_px) * units if trade["side"] == "BUY" else (entry_px - close_px) * units
        pnl_usd = round(raw_pnl, 2)
        status_final = "WIN" if pnl_usd >= 0 else "LOSS"

        updates = {
            "status": status_final,
            "exit_price": round(close_px, 5),
            "pnl_usd": pnl_usd,
            "closed_at": utc_now_iso(),
        }
        if db_manager.connected and db_manager.db is not None:
            await db_manager.db["trades"].update_one({"trade_id": trade_id}, {"$set": updates})
        else:
            trade.update(updates)

        updated_trades = await self.list_trades(limit=300)
        ml_neural_engine.retrain_from_trades(updated_trades)
        trade.update(updates)
        trade["global_rank"] = RankAndTerrorEngine.score_operation_global_rank(trade)
        return trade

    async def monitor_and_evaluate_open_trades(self, auto_close: bool = True) -> List[Dict[str, Any]]:
        """Evalúa tus operaciones abiertas y explica exactamente qué ocurre con cada una."""
        trades = await self.list_trades(limit=200)
        open_trades = [t for t in trades if t.get("status") == "OPEN"]
        diagnostics: List[Dict[str, Any]] = []

        for t in open_trades:
            sym = str(t.get("symbol") or "").upper()
            is_crypto = BrokerConnectorService.is_crypto_symbol(sym)
            market_open = True if is_crypto else BrokerConnectorService.is_us_equity_market_open()

            candles = await BrokerConnectorService.fetch_market_ohlcv(
                broker=t.get("broker", "ALPACA"),
                symbol=sym,
                timeframe=t.get("timeframe", "15m"),
                bars=20,
            )
            current_px = float(candles[-1]["close"]) if candles else float(t.get("entry_price") or 0.0)
            entry_px = float(t.get("entry_price") or current_px)
            sl = float(t.get("stop_loss") or 0.0)
            tp = float(t.get("take_profit") or 0.0)
            units = float(t.get("units") or 1.0)
            floating_pnl = round(
                (current_px - entry_px) * units if t.get("side") == "BUY" else (entry_px - current_px) * units,
                2,
            )

            reason = "Operación en curso monitoreada por Piloto Automático."
            if not market_open:
                reason = "Mercado NYSE/NASDAQ cerrado (fin de semana o fuera de horario). El bróker no mueve precio hasta la apertura."
            elif sl <= 0 and tp <= 0:
                reason = "Operación abierta sin niveles SL/TP registrados en MongoDB; el bot la mantiene en observación."
            else:
                hit_sl = (t.get("side") == "BUY" and sl > 0 and current_px <= sl) or (
                    t.get("side") == "SELL" and sl > 0 and current_px >= sl
                )
                hit_tp = (t.get("side") == "BUY" and tp > 0 and current_px >= tp) or (
                    t.get("side") == "SELL" and tp > 0 and current_px <= tp
                )
                if auto_close and (hit_sl or hit_tp):
                    await self.close_trade(t["trade_id"], exit_price=current_px)
                    reason = "Nivel alcanzado: operación cerrada automáticamente."
                else:
                    reason = f"Precio actual ({current_px}) dentro del rango entre SL ({sl}) y TP ({tp}). Esperando recorrido."

            diagnostics.append({
                "trade_id": t["trade_id"],
                "symbol": sym,
                "account_alias": t.get("account_alias"),
                "environment": t.get("environment"),
                "side": t.get("side"),
                "entry_price": entry_px,
                "current_price": current_px,
                "stop_loss": sl,
                "take_profit": tp,
                "floating_pnl_usd": floating_pnl,
                "market_open": market_open,
                "diagnosis": reason,
                "global_rank": t.get("global_rank"),
            })
        return diagnostics

    async def run_autonomous_cycle(self) -> Dict[str, Any]:
        bot_cfg = await self.get_bot_settings()
        open_diag = await self.monitor_and_evaluate_open_trades(
            auto_close=bool(bot_cfg.get("auto_close_on_sl_tp", True))
        )

        if not bot_cfg.get("autonomous_enabled", True):
            return {"status": "PAUSED", "executed": 0, "open_trades_diagnostics": open_diag}

        if db_manager.connected and db_manager.db is not None:
            raw_accounts = await db_manager.db["broker_accounts"].find({}, {"_id": 0}).to_list(length=200)
        else:
            raw_accounts = list(db_manager.memory_store["broker_accounts"])

        active_accounts = [a for a in raw_accounts if a.get("active", True)]
        if not active_accounts:
            return {"status": "NO_ACTIVE_ACCOUNTS", "executed": 0, "open_trades_diagnostics": open_diag}

        watchlist = [w for w in await self.list_watchlist() if w.get("enabled", True)]
        if not watchlist:
            return {
                "status": "WATCHLIST_EMPTY",
                "executed": 0,
                "note": "La colección watchlist en MongoDB tiene 0 documentos. Agrega tus activos en Configuraciones para abrir nuevas señales.",
                "open_trades_diagnostics": open_diag,
            }

        trades_history = await self.list_trades(limit=300)
        total_equity = sum(float(a.get("equity") or a.get("balance") or 0.0) for a in active_accounts)
        cb = RiskAndAllocationManager.check_daily_circuit_breaker(
            trades=trades_history,
            total_equity=total_equity,
            max_daily_loss_pct=float(bot_cfg.get("max_daily_loss_pct", 3.0)),
            max_open_trades=int(bot_cfg.get("max_open_trades", 5)),
        )
        if not cb["allowed"]:
            return {"status": "CIRCUIT_BREAKER", "reason": cb["reason"], "executed": 0, "open_trades_diagnostics": open_diag}

        min_conf = float(bot_cfg.get("min_confidence_pct", 72.0))
        risk_pct = float(bot_cfg.get("max_risk_per_trade_pct", 1.0))
        executed_total = 0

        for item in watchlist:
            sym = item["symbol"].upper().strip()
            tf = item.get("timeframe", "15m")
            candles = await BrokerConnectorService.fetch_market_ohlcv("ALPACA", sym, tf, bars=80)
            smc = SMCQuantitativeAnalyzer.analyze_candles(sym, tf, candles)
            ml = ml_neural_engine.predict_probability(
                smc["features"],
                model_type=bot_cfg.get("ml_model_type", "ENSEMBLE_LSTM_RF"),
            )
            if float(ml["probability_pct"]) < min_conf:
                continue

            if bot_cfg.get("require_gemini_audit", True):
                approved, _, _ = await gemini_audit_service.audit_trade_signal(
                    symbol=sym,
                    timeframe=tf,
                    side=smc["suggested_side"],
                    smc_report=smc,
                    ml_report=ml,
                    risk_preview={"risk_usd": total_equity * (risk_pct / 100.0), "rr_ratio": smc["rr_ratio"]},
                )
                if not approved:
                    continue

            for acc in active_accounts:
                calc = RiskAndAllocationManager.calculate_position_for_account(
                    account=acc,
                    entry_price=smc["current_price"],
                    stop_loss=smc["suggested_sl"],
                    take_profit=smc["suggested_tp"],
                    risk_pct=risk_pct,
                )
                if not calc["valid"]:
                    continue

                creds = decrypt_credentials(acc.get("encrypted_credentials", ""))
                res_broker = await BrokerConnectorService.submit_broker_order(
                    account=acc,
                    credentials=creds,
                    symbol=sym,
                    side=smc["suggested_side"],
                    qty=calc["units"],
                )
                if not res_broker.get("executed"):
                    continue

                trade_doc = {
                    "trade_id": f"trd-{uuid.uuid4().hex[:10]}",
                    "account_id": acc.get("account_id"),
                    "account_alias": acc.get("alias"),
                    "broker": acc.get("broker"),
                    "environment": acc.get("environment"),
                    "symbol": sym,
                    "timeframe": tf,
                    "side": smc["suggested_side"],
                    "entry_price": smc["current_price"],
                    "stop_loss": smc["suggested_sl"],
                    "take_profit": smc["suggested_tp"],
                    "units": calc["units"],
                    "risk_usd": calc["risk_usd"],
                    "risk_pct": calc["effective_risk_pct"],
                    "rr_ratio": calc["rr_ratio"],
                    "ml_probability_pct": ml["probability_pct"],
                    "smc_structure": smc["smc_structure"],
                    "features": smc["features"],
                    "status": "OPEN",
                    "pnl_usd": 0.0,
                    "broker_order_id": res_broker.get("broker_order_id"),
                    "opened_at": utc_now_iso(),
                    "closed_at": None,
                }
                trade_doc["global_rank"] = RankAndTerrorEngine.score_operation_global_rank(trade_doc)
                trade_doc["notifications"] = await NotificationService.dispatch_trade_alert(trade_doc)

                if db_manager.connected and db_manager.db is not None:
                    await db_manager.db["trades"].insert_one(dict(trade_doc))
                else:
                    db_manager.memory_store["trades"].insert(0, dict(trade_doc))
                executed_total += 1

        return {
            "status": "COMPLETED",
            "executed": executed_total,
            "open_trades_diagnostics": open_diag,
        }


orchestrator = TradingOrchestrator()
