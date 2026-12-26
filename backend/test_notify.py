"""Tests for Telegram notifications (the Bot API is always mocked)"""
import httpx
import pytest

import notify


@pytest.fixture
def telegram(monkeypatch):
    """Telegram configured; httpx.AsyncClient.post records its calls."""
    monkeypatch.setenv("TELEGRAM_BOT_TOKEN", "tok")
    monkeypatch.setenv("TELEGRAM_CHAT_ID", "-100")
    monkeypatch.setenv("SITE_URL", "https://s.ru")
    calls = []

    async def fake_post(self, url, **kwargs):
        calls.append((url, kwargs))
        return httpx.Response(200, request=httpx.Request("POST", url))

    monkeypatch.setattr(httpx.AsyncClient, "post", fake_post)
    return calls


def test_compose_short_text_unchanged():
    assert notify.compose("hi", "http://x/poems/1") == "hi\n\nhttp://x/poems/1"


def test_compose_cuts_text_keeps_link():
    url = "http://x/poems/" + "a" * 25
    out = notify.compose("я" * 5000, url)
    assert len(out) <= 1000
    assert out.endswith("\n\n" + url)
    assert out[: -len(url) - 2].endswith("…")


def test_compose_without_url_cuts_to_limit():
    out = notify.compose("я" * 5000, None)
    assert len(out) == 1000
    assert out.endswith("…")


def test_poem_url_strips_trailing_slash(monkeypatch):
    monkeypatch.setenv("SITE_URL", "https://s.ru/")
    assert notify.poem_url("abc") == "https://s.ru/poems/abc"


def test_poem_url_none_without_site_url(monkeypatch):
    monkeypatch.delenv("SITE_URL", raising=False)
    assert notify.poem_url("abc") is None


async def test_send_off_without_token(monkeypatch):
    monkeypatch.setenv("TELEGRAM_BOT_TOKEN", "")
    monkeypatch.setenv("TELEGRAM_CHAT_ID", "-100")

    async def boom(self, url, **kwargs):
        raise AssertionError("no HTTP call expected")

    monkeypatch.setattr(httpx.AsyncClient, "post", boom)
    await notify.send("x")


async def test_send_off_without_chat_id(monkeypatch):
    monkeypatch.setenv("TELEGRAM_BOT_TOKEN", "tok")
    monkeypatch.setenv("TELEGRAM_CHAT_ID", "")

    async def boom(self, url, **kwargs):
        raise AssertionError("no HTTP call expected")

    monkeypatch.setattr(httpx.AsyncClient, "post", boom)
    await notify.send("x")


async def test_send_posts_plain_text(telegram):
    await notify.send("<b>a_b*</b>")
    (url, kwargs), = telegram
    assert url == "https://api.telegram.org/bottok/sendMessage"
    assert kwargs["json"] == {"chat_id": "-100", "text": "<b>a_b*</b>"}


async def test_send_photo_uses_send_photo(telegram, tmp_path):
    photo = tmp_path / "p.jpg"
    photo.write_bytes(b"\xff\xd8\xff")
    await notify.send("caption", photo_path=str(photo))
    (url, kwargs), = telegram
    assert url.endswith("/sendPhoto")
    assert kwargs["data"]["caption"] == "caption"
    assert "parse_mode" not in kwargs["data"]
    assert "photo" in kwargs["files"]


async def test_send_swallows_errors(monkeypatch, caplog):
    monkeypatch.setenv("TELEGRAM_BOT_TOKEN", "secret-token")
    monkeypatch.setenv("TELEGRAM_CHAT_ID", "-100")

    async def timeout(self, url, **kwargs):
        raise httpx.ConnectTimeout(f"boom {url}")

    monkeypatch.setattr(httpx.AsyncClient, "post", timeout)
    await notify.send("x")
    assert "secret-token" not in caplog.text


async def test_send_swallows_non_200(telegram, monkeypatch):
    async def refused(self, url, **kwargs):
        return httpx.Response(401, request=httpx.Request("POST", url))

    monkeypatch.setattr(httpx.AsyncClient, "post", refused)
    await notify.send("x")


async def test_fire_runs_send_in_background(telegram):
    import asyncio
    notify.fire("hello")
    await asyncio.gather(*list(notify._pending))
    assert len(telegram) == 1
