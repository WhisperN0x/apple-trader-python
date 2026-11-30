import uuid
from datetime import datetime, timezone
from typing import Any, Dict, Optional
import httpx

from app.domain.ports import OutboxNotificationPort
from app.infrastructure.persistence.mongo_repositories import MongoConnectionManager


class TransactionalOutboxDispatcher(OutboxNotificationPort):
    def __init__(self, conn: MongoConnectionManager, tg_token: str = "", tg_chat: str = "", discord_url: str = ""):
        self._conn = conn
        self._tg_token = tg_token
        self._tg_chat = tg_chat
        self._discord_url = discord_url

    async def enqueue_event(self, topic: str, title: str, message: str, payload: Optional[Dict[str, Any]] = None) -> None:
        event = {
            "id": str(uuid.uuid4()),
            "topic": topic,
            "title": title,
            "message": message,
            "payload": payload or {},
            "status": "PENDING",
            "created_at": datetime.now(timezone.utc).isoformat(),
        }
        if self._conn.db is not None:
            await self._conn.db.outbox_events.insert_one(dict(event))
        else:
            self._conn.memory.outbox.append(event)

    async def flush_pending_events(self) -> int:
        if self._conn.db is not None:
            pending = []
            async for doc in self._conn.db.outbox_events.find({"status": "PENDING"}).limit(20):
                pending.append(doc)
        else:
            pending = [e for e in self._conn.memory.outbox if e.get("status") == "PENDING"][:20]

        sent_count = 0
        for ev in pending:
            title = ev.get("title", "Apple Trader")
            message = ev.get("message", "")

            if self._tg_token and self._tg_chat:
                try:
                    async with httpx.AsyncClient(timeout=6.0) as client:
                        await client.post(
                            f"https://api.telegram.org/bot{self._tg_token}/sendMessage",
                            json={"chat_id": self._tg_chat, "text": f"*{title}*\n{message}", "parse_mode": "Markdown"},
                        )
                except Exception:
                    pass

            if self._discord_url:
                try:
                    async with httpx.AsyncClient(timeout=6.0) as client:
                        await client.post(self._discord_url, json={"content": f"**{title}**\n{message}"})
                except Exception:
                    pass

            if self._conn.db is not None:
                await self._conn.db.outbox_events.update_one(
                    {"id": ev["id"]}, {"$set": {"status": "SENT", "sent_at": datetime.now(timezone.utc).isoformat()}}
                )
            else:
                ev["status"] = "SENT"
            sent_count += 1

        return sent_count
