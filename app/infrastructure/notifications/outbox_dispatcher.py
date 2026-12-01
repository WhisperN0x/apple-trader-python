from typing import Any, Dict, List
import httpx


class TransactionalOutboxDispatcher:
    def __init__(self, conn_manager, tg_token: str = "", tg_chat: str = "", discord_url: str = ""):
        self.conn = conn_manager
        self.tg_token = tg_token
        self.tg_chat = tg_chat
        self.discord_url = discord_url
        self._queue: List[Dict[str, Any]] = []

    async def enqueue(self, title: str, message: str):
        self._queue.append({"title": title, "message": message})

    async def flush_pending_events(self):
        if not self._queue:
            return
        batch = list(self._queue)
        self._queue.clear()
        async with httpx.AsyncClient(timeout=4.0) as client:
            for item in batch:
                text = f"🍏 *{item['title']}*\n{item['message']}"
                if self.tg_token and self.tg_chat:
                    try:
                        await client.post(
                            f"https://api.telegram.org/bot{self.tg_token}/sendMessage",
                            json={"chat_id": self.tg_chat, "text": text, "parse_mode": "Markdown"}
                        )
                    except Exception:
                        pass
                if self.discord_url:
                    try:
                        await client.post(self.discord_url, json={"content": text})
                    except Exception:
                        pass
