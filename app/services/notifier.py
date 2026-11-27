import httpx
from app.config.settings import (
    DISCORD_WEBHOOK_URL,
    NOTION_API_KEY,
    NOTION_DATABASE_ID,
    TELEGRAM_BOT_TOKEN,
    TELEGRAM_CHAT_ID,
)


async def send_telegram_alert(text: str):
    if not TELEGRAM_BOT_TOKEN or not TELEGRAM_CHAT_ID:
        return
    url = f"https://api.telegram.org/bot{TELEGRAM_BOT_TOKEN}/sendMessage"
    try:
        async with httpx.AsyncClient(timeout=6.0) as client:
            await client.post(url, json={"chat_id": TELEGRAM_CHAT_ID, "text": text})
    except Exception:
        pass


async def send_discord_alert(title: str, description: str, color: int = 3066993):
    if not DISCORD_WEBHOOK_URL:
        return
    payload = {
        "embeds": [
            {
                "title": title,
                "description": description,
                "color": color,
            }
        ]
    }
    try:
        async with httpx.AsyncClient(timeout=6.0) as client:
            await client.post(DISCORD_WEBHOOK_URL, json=payload)
    except Exception:
        pass


async def log_trade_to_notion(broker_name: str, symbol: str, side: str, amount_usd: float, pnl_usd: float, bogota_iso: str):
    if not NOTION_API_KEY or not NOTION_DATABASE_ID:
        return
    url = "https://api.notion.com/v1/pages"
    headers = {
        "Authorization": f"Bearer {NOTION_API_KEY}",
        "Content-Type": "application/json",
        "Notion-Version": "2022-06-28",
    }
    payload = {
        "parent": {"database_id": NOTION_DATABASE_ID},
        "properties": {
            "Name": {"title": [{"text": {"content": f"{symbol} · {side} ({broker_name})"}}]},
            "Monto_USD": {"number": round(float(amount_usd), 2)},
            "PnL_USD": {"number": round(float(pnl_usd), 2)},
            "Fecha_Bogota": {"rich_text": [{"text": {"content": bogota_iso}}]},
        },
    }
    try:
        async with httpx.AsyncClient(timeout=8.0) as client:
            await client.post(url, headers=headers, json=payload)
    except Exception:
        pass


async def broadcast_event(title: str, message: str):
    await send_telegram_alert(f"{title}\n{message}")
    await send_discord_alert(title, message)
