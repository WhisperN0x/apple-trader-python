from typing import Any, Dict
import httpx
from app.config.settings import (
    DISCORD_WEBHOOK_URL,
    NOTION_API_KEY,
    NOTION_DATABASE_ID,
    TELEGRAM_BOT_TOKEN,
    TELEGRAM_CHAT_ID,
)


async def send_telegram_alert(message: str, chat_id_override: str | None = None) -> bool:
    target_chat = (chat_id_override or TELEGRAM_CHAT_ID or "").strip()
    if not TELEGRAM_BOT_TOKEN or not target_chat:
        return False
    url = f"https://api.telegram.org/bot{TELEGRAM_BOT_TOKEN}/sendMessage"
    try:
        async with httpx.AsyncClient(timeout=8.0) as client:
            res = await client.post(
                url,
                json={"chat_id": target_chat, "text": message, "parse_mode": "HTML"},
            )
            return res.status_code == 200
    except Exception:
        return False


async def send_discord_alert(message: str) -> bool:
    if not DISCORD_WEBHOOK_URL:
        return False
    try:
        async with httpx.AsyncClient(timeout=8.0) as client:
            res = await client.post(DISCORD_WEBHOOK_URL, json={"content": message})
            return res.status_code in (200, 204)
    except Exception:
        return False


async def broadcast_alert(message: str) -> None:
    await send_telegram_alert(message)
    await send_discord_alert(message)


async def log_trade_to_notion(trade: Dict[str, Any]) -> bool:
    if not NOTION_API_KEY or not NOTION_DATABASE_ID:
        return False
    url = "https://api.notion.com/v1/pages"
    headers = {
        "Authorization": f"Bearer {NOTION_API_KEY}",
        "Notion-Version": "2022-06-28",
        "Content-Type": "application/json",
    }
    title = f"{trade.get('symbol', 'ASSET')} · {trade.get('side', 'BUY')} ({trade.get('result', 'OPEN')})"
    payload = {
        "parent": {"database_id": NOTION_DATABASE_ID},
        "properties": {
            "Name": {"title": [{"text": {"content": title}}]},
        },
    }
    try:
        async with httpx.AsyncClient(timeout=10.0) as client:
            res = await client.post(url, headers=headers, json=payload)
            return res.status_code in (200, 201)
    except Exception:
        return False
