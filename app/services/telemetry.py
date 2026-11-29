import os
from datetime import datetime, timezone
import httpx


async def send_telegram_alert(message: str):
    token = os.getenv("TELEGRAM_BOT_TOKEN", "")
    chat_id = os.getenv("TELEGRAM_CHAT_ID", "")
    if not token or not chat_id:
        return
    url = f"https://api.telegram.org/bot{token}/sendMessage"
    try:
        async with httpx.AsyncClient(timeout=5.0) as client:
            await client.post(url, json={"chat_id": chat_id, "text": message, "parse_mode": "Markdown"})
    except Exception:
        pass


async def send_discord_alert(message: str):
    webhook = os.getenv("DISCORD_WEBHOOK_URL", "")
    if not webhook:
        return
    try:
        async with httpx.AsyncClient(timeout=5.0) as client:
            await client.post(webhook, json={"content": message})
    except Exception:
        pass


async def log_to_notion(title: str, symbol: str, result: str, pnl_usd: float, notes: str):
    api_key = os.getenv("NOTION_API_KEY", "")
    db_id = os.getenv("NOTION_DATABASE_ID", "")
    if not api_key or not db_id:
        return
    headers = {
        "Authorization": f"Bearer {api_key}",
        "Content-Type": "application/json",
        "Notion-Version": "2022-06-28",
    }
    payload = {
        "parent": {"database_id": db_id},
        "properties": {
            "Name": {"title": [{"text": {"content": title}}]},
            "Symbol": {"rich_text": [{"text": {"content": symbol}}]},
            "Result": {"rich_text": [{"text": {"content": result}}]},
            "PnL": {"number": round(pnl_usd, 2)},
            "Notes": {"rich_text": [{"text": {"content": notes[:1800]}}]},
            "Date": {"date": {"start": datetime.now(timezone.utc).isoformat()}},
        },
    }
    try:
        async with httpx.AsyncClient(timeout=6.0) as client:
            await client.post("https://api.notion.com/v1/pages", headers=headers, json=payload)
    except Exception:
        pass


async def broadcast_event(title: str, body: str, symbol: str = "SYSTEM", result: str = "INFO", pnl_usd: float = 0.0):
    formatted = f"*{title}*\n{body}"
    await send_telegram_alert(formatted)
    await send_discord_alert(f"**{title}** — {body}")
    if result in ("WIN", "LOSS", "LOCK", "AUTO_OPEN"):
        await log_to_notion(title, symbol, result, pnl_usd, body)
