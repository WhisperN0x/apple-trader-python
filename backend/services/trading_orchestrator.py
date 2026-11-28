import logging
import uuid
from typing import Any, Dict, List, Optional
from apscheduler.schedulers.asyncio import AsyncIOScheduler
from backend.core.database import db_manager
from backend.core.domain import (
    AccountCreateRequest,
    AccountUpdateRequest,
    BotSettingsPayload,
    MarketAnalyzeRequest,
    TradeOrderRequest,
    WatchlistItemRequest,
    utc_now_iso,
)
from backend.core.security import decrypt_credentials, encrypt_credentials, mask_secret
from backend.services.broker_connectors import BROKER_CATALOG, BrokerConnectorService
from backend.services.ml_engine import ml_neural_engine
from backend.services.ml_gemini_service import gemini_audit_service
from backend.services.notification_service import NotificationService
from backend.services.risk_manager import RiskAndAllocationManager
from backend.services.smc_analyzer import SMCQuantitativeAnalyzer

logger = logging.getLogger("apple_trader.orchestrator")


class TradingOrchestrator:
    """Orquestador central sincronizado con MongoDB Atlas y APScheduler."""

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

    # -------------------- CUENTAS EN MONGODB ATLAS --------------------

    async def list_accounts(self, refresh_balances: bool = False) -> List[Dict[str, Any]]:
        if db_manager.connected and db_manager.db is not None:
            docs = await db_manager.db["broker_accounts"].find({}, {"_id": 0}).to_list(length=200)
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
                else:
                    item["connection_status"] = "ERROR_AUTH"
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
            if db_manager.connected and db_manager.db is not None:
                await db_manager.db["broker_accounts"].update_one(
                    {"account_id": account_id},
                    {"$set": {"connection_status": "ERROR_AUTH", "last_sync": utc_now_iso()}},
                )
            raise ValueError(info.get("error", "Falló la verificación."))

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

    # -------------------- CONFIGURACIÓN Y WATCHLIST --------------------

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

    # -------------------- ANÁLISIS, EJECUCIÓN E HISTORIAL --------------------

    async def analyze_market(self, payload: MarketAnalyzeRequest) -> Dict[str, Any]:
        accounts = await self.list_accounts(refresh_balances=False)
        target_broker = "ALPACA"
        if payload.account_id != "ALL_ACTIVE":
            acc = next((a for a in accounts if a["account_id"] == payload.account_id), None)
            if acc:
                target_broker = acc.get("broker", "ALPACA")
        elif accounts:
            target_broker = accounts[0].get("broker", "ALPACA")

        candles = await BrokerConnectorService.fetch_market_ohlcv(
            broker=target_broker,
            symbol=payload.symbol,
            timeframe=payload.timeframe,
        )
        smc_report = SMCQuantitativeAnalyzer.analyze_candles(
            symbol=payload.symbol.upper().strip(),
            timeframe=payload.timeframe,
            candles=candles,
        )
        bot_cfg = await self.get_bot_settings()
        ml_report = ml_neural_engine.predict_probability(
            features=smc_report["features"],
            model_type=bot_cfg.get("ml_model_type", "ENSEMBLE_LSTM_RF"),
        )
        approved, verdict_text, engine_used = await gemini_audit_service.audit_trade_signal(
            symbol=payload.symbol.upper().strip(),
            timeframe=payload.timeframe,
            side=smc_report["suggested_side"],
            smc_report=smc_report,
            ml_report=ml_report,
            risk_preview={"risk_usd": 0, "rr_ratio": smc_report["rr_ratio"]},
        )
        return {
            "smc": smc_report,
            "ml": ml_report,
            "gemini": {
                "approved": approved,
                "verdict": verdict_text,
                "engine": engine_used,
            },
        }

    async def execute_trade(self, payload: TradeOrderRequest) -> Dict[str, Any]:
        if db_manager.connected and db_manager.db is not None:
            raw_accounts = await db_manager.db["broker_accounts"].find({}, {"_id": 0}).to_list(length=200)
        else:
            raw_accounts = list(db_manager.memory_store["broker_accounts"])

        if not raw_accounts:
            raise ValueError("No tienes cuentas registradas en MongoDB Atlas. Vincula primero una cuenta en la pestaña 'Mis Cuentas'.")

        if payload.execution_mode == "MULTI_ACTIVE" or payload.account_id == "ALL_ACTIVE":
            target_accounts = [a for a in raw_accounts if a.get("active", True)]
        else:
            target_accounts = [a for a in raw_accounts if a.get("account_id") == payload.account_id]

        if not target_accounts:
            raise ValueError("La cuenta seleccionada no existe o está pausada.")

        bot_cfg = await self.get_bot_settings()
        trades_history = await self.list_trades(limit=300)
        total_equity = sum(float(a.get("equity") or a.get("balance") or 0.0) for a in target_accounts)

        cb = RiskAndAllocationManager.check_daily_circuit_breaker(
            trades=trades_history,
            total_equity=total_equity,
            max_daily_loss_pct=float(bot_cfg.get("max_daily_loss_pct", 4.0)),
            max_open_trades=int(bot_cfg.get("max_open_trades", 5)),
        )
        if not cb["allowed"]:
            raise ValueError(cb["reason"])

        candles = await BrokerConnectorService.fetch_market_ohlcv(
            broker=target_accounts[0].get("broker", "ALPACA"),
            symbol=payload.symbol,
            timeframe=payload.timeframe,
        )
        smc_report = SMCQuantitativeAnalyzer.analyze_candles(
            symbol=payload.symbol.upper().strip(),
            timeframe=payload.timeframe,
            candles=candles,
        )
        entry_price = float(payload.limit_price) if (payload.order_type == "LIMIT" and payload.limit_price) else smc_report["current_price"]

        if payload.side == "BUY" and payload.stop_loss >= entry_price:
            raise ValueError(f"Para COMPRA (BUY), el Stop Loss ({payload.stop_loss}) debe ser menor al precio de entrada ({entry_price}).")
        if payload.side == "SELL" and payload.stop_loss <= entry_price:
            raise ValueError(f"Para VENTA (SELL), el Stop Loss ({payload.stop_loss}) debe ser mayor al precio de entrada ({entry_price}).")

        ml_report = ml_neural_engine.predict_probability(
            features=smc_report["features"],
            model_type=bot_cfg.get("ml_model_type", "ENSEMBLE_LSTM_RF"),
        )

        if payload.require_gemini_approval:
            approved, verdict_text, _ = await gemini_audit_service.audit_trade_signal(
                symbol=payload.symbol.upper().strip(),
                timeframe=payload.timeframe,
                side=payload.side,
                smc_report=smc_report,
                ml_report=ml_report,
                risk_preview={"risk_usd": payload.risk_value, "rr_ratio": smc_report["rr_ratio"]},
            )
            if not approved:
                raise ValueError(f"Auditoría Gemini bloqueó la ejecución: {verdict_text}")

        executed_records: List[Dict[str, Any]] = []
        errors: List[str] = []

        for acc in target_accounts:
            calc = RiskAndAllocationManager.calculate_position_for_account(
                account=acc,
                entry_price=entry_price,
                stop_loss=payload.stop_loss,
                take_profit=payload.take_profit,
                risk_mode=payload.risk_mode,
                risk_value=payload.risk_value,
                max_risk_pct_limit=float(bot_cfg.get("max_risk_per_trade_pct", 1.5)),
            )
            if not calc["valid"]:
                errors.append(calc["reason"])
                continue

            creds = decrypt_credentials(acc.get("encrypted_credentials", ""))
            broker_res = await BrokerConnectorService.submit_broker_order(
                account=acc,
                credentials=creds,
                symbol=payload.symbol.upper().strip(),
                side=payload.side,
                qty=calc["units"],
                order_type=payload.order_type,
                limit_price=payload.limit_price,
                stop_loss=payload.stop_loss,
                take_profit=payload.take_profit,
            )
            if not broker_res.get("executed"):
                errors.append(f"{acc.get('alias')}: {broker_res.get('error')}")
                continue

            trade_doc = {
                "trade_id": f"trd-{uuid.uuid4().hex[:10]}",
                "account_id": acc.get("account_id"),
                "account_alias": acc.get("alias"),
                "broker": acc.get("broker"),
                "environment": acc.get("environment"),
                "asset_class": payload.asset_class.upper(),
                "symbol": payload.symbol.upper().strip(),
                "timeframe": payload.timeframe,
                "side": payload.side,
                "order_type": payload.order_type,
                "entry_price": round(entry_price, 5),
                "stop_loss": round(payload.stop_loss, 5),
                "take_profit": round(payload.take_profit, 5) if payload.take_profit else None,
                "units": calc["units"],
                "risk_usd": calc["risk_usd"],
                "risk_pct": calc["effective_risk_pct"],
                "rr_ratio": calc["rr_ratio"],
                "ml_probability_pct": ml_report["probability_pct"],
                "smc_structure": smc_report["smc_structure"],
                "features": smc_report["features"],
                "status": "OPEN",
                "pnl_usd": 0.0,
                "broker_order_id": broker_res.get("broker_order_id"),
                "opened_at": utc_now_iso(),
                "closed_at": None,
            }
            delivery = await NotificationService.dispatch_trade_alert(trade_doc)
            trade_doc["notifications"] = delivery

            if db_manager.connected and db_manager.db is not None:
                await db_manager.db["trades"].insert_one(dict(trade_doc))
            else:
                db_manager.memory_store["trades"].insert(0, dict(trade_doc))

            executed_records.append(trade_doc)

        if not executed_records and errors:
            raise ValueError(" | ".join(errors))

        return {
            "executed_count": len(executed_records),
            "trades": executed_records,
            "warnings": errors,
        }

    async def list_trades(self, limit: int = 100) -> List[Dict[str, Any]]:
        if db_manager.connected and db_manager.db is not None:
            return (
                await db_manager.db["trades"]
                .find({}, {"_id": 0})
                .sort("opened_at", -1)
                .to_list(length=limit)
            )
        return list(db_manager.memory_store["trades"][:limit])

    async def close_trade(self, trade_id: str, exit_price: Optional[float] = None) -> Dict[str, Any]:
        trades = await self.list_trades(limit=300)
        trade = next((t for t in trades if t.get("trade_id") == trade_id), None)
        if not trade:
            raise ValueError("Operación no encontrada.")
        if trade.get("status") != "OPEN":
            return trade

        candles = await BrokerConnectorService.fetch_market_ohlcv(
            broker=trade.get("broker", "ALPACA"),
            symbol=trade.get("symbol", "AAPL"),
            timeframe=trade.get("timeframe", "15m"),
            bars=20,
        )
        close_px = float(exit_price) if exit_price else float(candles[-1]["close"])
        entry_px = float(trade["entry_price"])
        units = float(trade["units"])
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
        return trade

    async def run_autonomous_cycle(self) -> Dict[str, Any]:
        bot_cfg = await self.get_bot_settings()
        if not bot_cfg.get("autonomous_enabled"):
            return {"status": "PAUSED", "executed": 0}

        watchlist = [w for w in await self.list_watchlist() if w.get("enabled", True)]
        if not watchlist:
            return {"status": "NO_WATCHLIST", "executed": 0}

        min_conf = float(bot_cfg.get("min_confidence_pct", 72.0))
        executed_total = 0

        for item in watchlist:
            try:
                analysis = await self.analyze_market(
                    MarketAnalyzeRequest(
                        account_id="ALL_ACTIVE",
                        asset_class=item.get("asset_class", "ACCIONES"),
                        symbol=item["symbol"],
                        timeframe=item.get("timeframe", "15m"),
                    )
                )
                prob = float(analysis["ml"]["probability_pct"])
                if prob < min_conf:
                    continue
                if bot_cfg.get("require_gemini_audit", True) and not analysis["gemini"]["approved"]:
                    continue

                smc = analysis["smc"]
                res = await self.execute_trade(
                    TradeOrderRequest(
                        execution_mode="MULTI_ACTIVE",
                        account_id="ALL_ACTIVE",
                        asset_class=item.get("asset_class", "ACCIONES"),
                        symbol=item["symbol"],
                        timeframe=item.get("timeframe", "15m"),
                        side=smc["suggested_side"],
                        order_type="MARKET",
                        risk_mode="PERCENT",
                        risk_value=float(bot_cfg.get("max_risk_per_trade_pct", 1.0)),
                        stop_loss=float(smc["suggested_sl"]),
                        take_profit=float(smc["suggested_tp"]),
                        require_gemini_approval=False,
                    )
                )
                executed_total += res.get("executed_count", 0)
            except Exception as exc:
                logger.info("Ciclo autónomo omitió %s: %s", item.get("symbol"), exc)

        return {"status": "COMPLETED", "executed": executed_total}


orchestrator = TradingOrchestrator()
