"""Web front end: Telegram sends each message here, so SAM can stop when nobody is using it.

    python -m uvicorn --factory sam.server:create_app

Settings: the lines in .env, plus
    WEBHOOK_SECRET   proves that a request came from Telegram
    TABLE_ENDPOINT   the Azure table service (or TABLE_CONNECTION_STRING for the emulator)
"""

import asyncio
import hashlib
import hmac
import logging
import os
import time
from contextlib import asynccontextmanager
from datetime import datetime, timedelta, timezone
from weakref import WeakValueDictionary

from fastapi import FastAPI, HTTPException, Request
from telegram import Update
from telegram.error import InvalidToken

from sam.assistant import build_assistant
from sam.dialog import MEMORY_SECONDS
from sam.store import TableStore, open_table
from sam.telegram_bot import build_app

log = logging.getLogger("sam.server")

SECRET_HEADER = "x-telegram-bot-api-secret-token"
CLEAN_UP_SECONDS = 10 * 60
SINGAPORE = timezone(timedelta(hours=8))


def person_code(user_id: int, secret: str) -> str:
    """The same code each time for one person. Without the secret, nobody can work out who it is or
    check whether someone they know is on the list."""
    return hmac.new(secret.encode(), f"person {user_id}".encode(), hashlib.sha256).hexdigest()[:32]


class Webhook:
    def __init__(self, app, sam, store, secret: str, clock=time.time):
        self._app, self._sam, self._store = app, sam, store
        self._secret, self._clock = secret, clock
        self._counted: set[tuple[str, str]] = set()  # since SAM woke, to save asking the table
        self._locks: WeakValueDictionary[int | str, asyncio.Lock] = WeakValueDictionary()
        self._cleaned_at = float("-inf")

    async def start(self) -> None:
        try:
            await self._app.initialize()
        except InvalidToken:  # its message contains the token, so keep it out of the logs
            raise RuntimeError("Telegram rejected TELEGRAM_BOT_TOKEN") from None

    async def stop(self) -> None:
        await self._app.shutdown()

    async def receive(self, data: dict) -> None:
        update = Update.de_json(data, self._app.bot)
        chat = update.effective_chat
        # One message at a time per chat, so "which floor" waits for the room before it. A message
        # joins the queue before anything slow happens, or a later one could overtake it.
        queue = chat.id if chat else f"update {update.update_id}"
        async with self._locks.setdefault(queue, asyncio.Lock()):
            # The store waits on the network, so it runs in threads and other chats carry on.
            if not await asyncio.to_thread(self._store.is_new, update.update_id):
                log.info("Skipped a repeated update")
                return
            if chat:
                self._sam.restore(chat.id, await asyncio.to_thread(self._store.load, chat.id))
            await self._app.process_update(update)
            if chat:
                state = self._sam.snapshot(chat.id)
                await asyncio.to_thread(self._store.save, chat.id, state, MEMORY_SECONDS)
        if update.effective_user:
            await self._count(update.effective_user.id)
        await self._clean_up()

    async def _count(self, user_id: int) -> None:
        """Logs only the totals, which scripts/usage_report.py reads."""
        month = f"{datetime.fromtimestamp(self._clock(), SINGAPORE):%Y-%m}"
        person = person_code(user_id, self._secret), month
        if person in self._counted:
            return
        self._counted.add(person)
        if totals := await asyncio.to_thread(self._store.count_person, *person):
            log.info("People: %d in %s, %d ever", totals[0], month, totals[1])
        else:
            self._counted.discard(person)  # try again with their next message

    async def _clean_up(self) -> None:
        if time.monotonic() - self._cleaned_at < CLEAN_UP_SECONDS:
            return
        self._cleaned_at = time.monotonic()
        await asyncio.to_thread(self._store.delete_expired)


def build_webhook() -> Webhook:
    store = TableStore(open_table())
    # time.time, because saved ages must still mean the same after SAM has slept.
    sam = build_assistant(clock=time.time, limits=store, lazy=True)
    app = build_app(os.environ["TELEGRAM_BOT_TOKEN"], sam)
    return Webhook(app, sam, store, os.environ["WEBHOOK_SECRET"])


def create_app(build=build_webhook) -> FastAPI:
    logging.basicConfig(level=logging.INFO, format="%(levelname)s %(name)s %(message)s")
    logging.getLogger("httpx").setLevel(logging.WARNING)  # its INFO lines contain the token
    logging.getLogger("azure").setLevel(logging.WARNING)
    for name in ("TELEGRAM_BOT_TOKEN", "WEBHOOK_SECRET"):
        if not os.environ.get(name):  # an empty secret would let anyone in
            raise SystemExit(f"Set {name} first. See README.md.")
    secret = os.environ["WEBHOOK_SECRET"].encode()

    @asynccontextmanager
    async def lifespan(app: FastAPI):
        app.state.webhook = build()
        await app.state.webhook.start()
        log.info("SAM is ready")
        yield
        await app.state.webhook.stop()

    # Without the automatic documentation pages, which would describe SAM to strangers.
    app = FastAPI(lifespan=lifespan, docs_url=None, redoc_url=None, openapi_url=None)

    @app.get("/health")
    async def health() -> dict:
        return {"ok": True, "version": os.environ.get("SAM_VERSION", "dev")}

    @app.post("/telegram")
    async def telegram(request: Request) -> dict:
        given = request.headers.get(SECRET_HEADER, "")
        if not hmac.compare_digest(given.encode(), secret):
            raise HTTPException(403)
        await app.state.webhook.receive(await request.json())
        return {"ok": True}

    return app
