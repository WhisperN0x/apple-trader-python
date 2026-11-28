import logging
from typing import Any, Dict
import httpx
from backend.core.config import settings

logger = logging.getLogger("apple_trader.notify")


class NotificationService:
    """Envía alertas estructuradas hacia Telegram, Discord y Notion (sin emojis)."""

    @staticmethod
    def status_summary() -> Dict[str, bool]:
        return {
            "telegram": bool(settings.telegram_bot_token and settings.telegram_chat_id),
            "discord": bool(settings.discord_webhook_url),
            "notion": bool(settings.notion_api_key and settings.notion_database_id),
        }

    @staticmethod
    async def dispatch_trade_alert(trade_record: Dict[str, Any]) -> Dict[str, str]:
        delivery = {"telegram": "NO_CONFIGURADO", "discord": "NO_CONFIGURADO", "notion": "NO_CONFIGURADO"}
        rank_info = trade_record.get("global_rank", {})
        text = (
            f"APPLE TRADER SWISS | {trade_record.get('status')}\n"
            f"Cuenta: {trade_record.get('account_alias')} ({trade_record.get('environment')})\n"
            f"Activo: {trade_record.get('symbol')} [{trade_record.get('timeframe')}] | {trade_record.get('side')}\n"
            f"Entrada: {trade_record.get('entry_price')} | SL: {trade_record.get('stop_loss')} | TP: {trade_record.get('take_profit')}\n"
            f"Rango Global: {rank_info.get('global_grade', 'A')} ({rank_info.get('global_score', 80)}/100) | ML: {trade_record.get('ml_probability_pct')}%"
        )

        if settings.telegram_bot_token and settings.telegram_chat_id:
            try:
                url = f"https://api.telegram.org/bot{settings.telegram_bot_token}/sendMessage"
                async with httpx.AsyncClient(timeout=8.0) as client:
                    resp = await client.post(
                        url,
                        json={"chat_id": settings.telegram_chat_id, "text": text},
                    )
                    delivery["telegram"] = "ENVIADO" if resp.status_code == 200 else f"ERROR_{resp.status_code}"
            except Exception as exc:
                logger.warning("Error Telegram: %s", exc)
                delivery["telegram"] = "ERROR_RED"

        if settings.discord_webhook_url:
            try:
                async with httpx.AsyncClient(timeout=8.0) as client:
                    resp = await client.post(settings.discord_webhook_url, json={"content": text})
                    delivery["discord"] = "ENVIADO" if resp.status_code in (200, 204) else f"ERROR_{resp.status_code}"
            except Exception as exc:
                logger.warning("Error Discord: %s", exc)
                delivery["discord"] = "ERROR_RED"

        if settings.notion_api_key and settings.notion_database_id:
            try:
                headers = {
                    "Authorization": f"Bearer {settings.notion_api_key}",
                    "Notion-Version": "2022-06-28",
                    "Content-Type": "application/json",
                }
                payload = {
                    "parent": {"database_id": settings.notion_database_id},
                    "properties": {
                        "Name": {
                            "title": [
                                {
                                    "text": {
                                        "content": f"{trade_record.get('symbol')} {trade_record.get('side')} ({trade_record.get('account_alias')})"
                                    }
                                }
                            ]
                        }
                    },
                }
                async with httpx.AsyncClient(timeout=8.0) as client:
                    resp = await client.post("https://api.notion.com/v1/pages", headers=headers, json=payload)
                    delivery["notion"] = "ENVIADO" if resp.status_code in (200, 201) else f"ERROR_{resp.status_code}"
            except Exception as exc:
                logger.warning("Error Notion: %s", exc)
                delivery["notion"] = "ERROR_RED"

        return delivery
