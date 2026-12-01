import httpx


class OutboxDispatcher:
    def __init__(self, telegram_token: str = "", telegram_chat_id: str = "", discord_webhook: str = ""):
        self.telegram_token = telegram_token
        self.telegram_chat_id = telegram_chat_id
        self.discord_webhook = discord_webhook

    async def enqueue(self, title: str, body: str):
        text = f"🍏 *{title}*\n{body}"
        async with httpx.AsyncClient(timeout=5.0) as client:
            if self.telegram_token and self.telegram_chat_id:
                try:
                    await client.post(
                        f"https://api.telegram.org/bot{self.telegram_token}/sendMessage",
                        json={"chat_id": self.telegram_chat_id, "text": text, "parse_mode": "Markdown"}
                    )
                except Exception:
                    pass
            if self.discord_webhook:
                try:
                    await client.post(
                        self.discord_webhook,
                        json={"content": f"🍏 **{title}**\n{body}"}
                    )
                except Exception:
                    pass
