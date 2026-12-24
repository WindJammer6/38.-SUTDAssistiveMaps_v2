"""Telegram can be out of reach for a moment. SAM tries again, or the reply would be lost."""

import asyncio
import json

import httpcore
import pytest
from httpcore._backends.auto import AutoBackend
from telegram.error import NetworkError

from sam.telegram_bot import build_app

SENT = {"message_id": 1, "date": 0, "chat": {"id": 7, "type": "private"}, "text": "hi"}


@pytest.fixture
def connections(monkeypatch):
    """The first `failures` connections fail, and later ones reach a pretend Telegram."""
    state = {"failures": 0, "tried": 0}
    body = json.dumps({"ok": True, "result": SENT}).encode()
    head = f"HTTP/1.1 200 OK\r\nContent-Length: {len(body)}\r\n\r\n".encode()

    async def connect_tcp(self, host, port, **options):
        state["tried"] += 1
        if state["tried"] <= state["failures"]:
            raise httpcore.ConnectError
        return httpcore.AsyncMockStream([head, body])

    async def sleep(self, seconds):
        pass

    monkeypatch.setattr(AutoBackend, "connect_tcp", connect_tcp)
    monkeypatch.setattr(AutoBackend, "sleep", sleep)
    return state


def send_one():
    bot = build_app("123:fake", None).bot
    return asyncio.run(bot.send_message(7, "hi"))


def test_a_reply_survives_two_failed_connections(connections):
    connections["failures"] = 2
    assert send_one().text == "hi"
    assert connections["tried"] == 3


def test_it_gives_up_in_the_end(connections):
    connections["failures"] = 100
    with pytest.raises(NetworkError):
        send_one()
    assert connections["tried"] <= 5
