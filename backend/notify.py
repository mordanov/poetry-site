"""Telegram notifications for the site owner's private channel.

Fire-and-forget: a failure is logged and never reaches the request that triggered it.
Settings are read from env on every call (tests change env with monkeypatch).
"""
import asyncio
import logging
import os

import httpx

log = logging.getLogger("notify")

LIMIT = 1000
_pending: set[asyncio.Task] = set()  # keeps tasks alive until they finish


def poem_url(uuid: str) -> str | None:
    site = os.getenv("SITE_URL", "").rstrip("/")
    return f"{site}/poems/{uuid}" if site else None


def compose(text: str, url: str | None, limit: int = LIMIT) -> str:
    """Cut the text so that text + link fit in `limit`; the link line is never cut."""
    tail = f"\n\n{url}" if url else ""
    room = limit - len(tail)
    if len(text) > room:
        text = text[: room - 1] + "…"
    return text + tail


async def send(text: str, photo_path: str | None = None) -> None:
    token = os.getenv("TELEGRAM_BOT_TOKEN", "")
    chat_id = os.getenv("TELEGRAM_CHAT_ID", "")
    if not token or not chat_id:
        return
    api = f"https://api.telegram.org/bot{token}"
    try:
        async with httpx.AsyncClient(timeout=10) as client:
            if photo_path:
                with open(photo_path, "rb") as f:
                    resp = await client.post(
                        f"{api}/sendPhoto",
                        data={"chat_id": chat_id, "caption": text},
                        files={"photo": f.read()},
                    )
            else:
                resp = await client.post(f"{api}/sendMessage", json={"chat_id": chat_id, "text": text})
        if resp.status_code != 200:
            log.warning("Telegram answered %s", resp.status_code)
    except Exception as e:  # never fail the caller; the URL holds the token, so log only the type
        log.warning("Telegram send failed: %s", type(e).__name__)


def fire(text: str, photo_path: str | None = None) -> None:
    task = asyncio.get_running_loop().create_task(send(text, photo_path))
    _pending.add(task)
    task.add_done_callback(_pending.discard)
