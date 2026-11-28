import os
import httpx

class NotifierService:
    @staticmethod
    async def send_telegram(text: str):
        token = os.getenv("TELEGRAM_BOT_TOKEN", "").strip()
        chat_id = os.getenv("TELEGRAM_CHAT_ID", "").strip()
        if not token or not chat_id:
            return
        url = f"https://api.telegram.org/bot{token}/sendMessage"
        try:
            async with httpx.AsyncClient(timeout=8.0) as client:
                await client.post(url, json={"chat_id": chat_id, "text": text, "parse_mode": "Markdown"})
        except Exception:
            pass

    @staticmethod
    async def send_discord(text: str):
        webhook = os.getenv("DISCORD_WEBHOOK_URL", "").strip()
        if not webhook:
            return
        try:
            async with httpx.AsyncClient(timeout=8.0) as client:
                await client.post(webhook, json={"content": text})
        except Exception:
            pass

    @classmethod
    async def broadcast(cls, text: str):
        await cls.send_telegram(text)
        await cls.send_discord(text)
