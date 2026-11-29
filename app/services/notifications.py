import httpx
from app.core.config import settings


async def broadcast_trade_alert(title: str, message: str):
    if settings.TELEGRAM_BOT_TOKEN and settings.TELEGRAM_CHAT_ID:
        try:
            async with httpx.AsyncClient(timeout=6.0) as client:
                await client.post(
                    f"https://api.telegram.org/bot{settings.TELEGRAM_BOT_TOKEN}/sendMessage",
                    json={"chat_id": settings.TELEGRAM_CHAT_ID, "text": f"*{title}*\n{message}", "parse_mode": "Markdown"},
                )
        except Exception:
            pass

    if settings.DISCORD_WEBHOOK_URL:
        try:
            async with httpx.AsyncClient(timeout=6.0) as client:
                await client.post(settings.DISCORD_WEBHOOK_URL, json={"content": f"**{title}**\n{message}"})
        except Exception:
            pass
