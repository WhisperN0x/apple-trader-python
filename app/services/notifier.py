from typing import Any, Dict, Optional
import httpx
from app.config.settings import (
    DISCORD_WEBHOOK_URL,
    NOTION_API_KEY,
    NOTION_DATABASE_ID,
    TELEGRAM_BOT_TOKEN,
    TELEGRAM_CHAT_ID,
)


async def send_telegram_alert(message: str, chat_id: Optional[str] = None) -> bool:
    target_chat = chat_id or TELEGRAM_CHAT_ID
    if not TELEGRAM_BOT_TOKEN or not target_chat:
        return False
    url = f"https://api.telegram.org/bot{TELEGRAM_BOT_TOKEN}/sendMessage"
    try:
        async with httpx.AsyncClient(timeout=10.0) as client:
            resp = await client.post(url, json={"chat_id": target_chat, "text": message})
            return resp.status_code == 200
    except Exception:
        return False


async def send_discord_alert(message: str) -> bool:
    if not DISCORD_WEBHOOK_URL:
        return False
    try:
        async with httpx.AsyncClient(timeout=10.0) as client:
            resp = await client.post(DISCORD_WEBHOOK_URL, json={"content": message})
            return resp.status_code in (200, 204)
    except Exception:
        return False


async def log_trade_to_notion(trade: Dict[str, Any]) -> bool:
    if not NOTION_API_KEY or not NOTION_DATABASE_ID:
        return False
    title = (
        f"{trade.get('side')} {trade.get('symbol')} | {trade.get('broker_name')} ({trade.get('environment', 'PAPER')}) "
        f"| Triage {trade.get('clinical_score', 0)}/100 | Distress {trade.get('psych_distress', 0)}/100"
    )
    payload = {
        "parent": {"database_id": NOTION_DATABASE_ID},
        "properties": {
            "Name": {"title": [{"text": {"content": title[:180]}}]},
        },
    }
    try:
        async with httpx.AsyncClient(timeout=10.0) as client:
            resp = await client.post(
                "https://api.notion.com/v1/pages",
                headers={
                    "Authorization": f"Bearer {NOTION_API_KEY}",
                    "Notion-Version": "2022-06-28",
                    "Content-Type": "application/json",
                },
                json=payload,
            )
            return resp.status_code in (200, 201)
    except Exception:
        return False
