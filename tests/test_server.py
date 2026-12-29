"""SAM as a web server, with Telegram simulated.

The table is simulated too. Set AZURITE_TABLES to also run these against Microsoft's emulator:
    docker run --rm -p 10002:10002 mcr.microsoft.com/azure-storage/azurite
    AZURITE_TABLES=http://127.0.0.1:10002/devstoreaccount1
"""

import asyncio
import json
import os
import re
import subprocess
import sys
import threading
import uuid
from collections import Counter
from concurrent.futures import ThreadPoolExecutor
from datetime import UTC, datetime
from itertools import count
from time import sleep
from types import SimpleNamespace

import azure.identity
import pytest
from azure.core.credentials import AzureNamedKeyCredential
from azure.core.exceptions import (
    ResourceExistsError,
    ResourceModifiedError,
    ResourceNotFoundError,
    ServiceRequestError,
)
from azure.data.tables import TableClient
from fakes import NOW, make_dialog
from fastapi.testclient import TestClient
from telegram.request import HTTPXRequest
from test_usage_report import report

from sam import server
from sam.assistant import CHAT_LIMIT, LIMIT_REACHED, Assistant, LazyAgent
from sam.dialog import MEMORY_SECONDS
from sam.store import DAY, TableStore
from sam.telegram_bot import build_app

SECRET = "test-secret"
AZURITE = os.environ.get("AZURITE_TABLES")
# The emulator's published key, the same for everyone.
AZURITE_KEY = (
    "Eby8vdM02xNOcqFlqUwJPLlmEtlCDXJ1OUzFT50uSRZ6IFsuFq2UVErCz4I6tq/K1SZFPTOtr/KBHBeksoGMGw=="
)


class Row(dict):
    metadata: dict


class FakeTable:
    """The parts of TableClient that SAM uses."""

    def __init__(self):
        self.rows, self.down = {}, False
        self._versions, self._lock = count(), threading.Lock()

    def _put(self, row):
        saved = Row(row)
        saved.metadata = {"etag": str(next(self._versions))}
        self.rows[row["PartitionKey"], row["RowKey"]] = saved

    def _check(self, key, etag):
        if self.down:
            raise ServiceRequestError("down")
        if etag is not None and key not in self.rows:
            raise ResourceNotFoundError
        if etag is not None and self.rows[key].metadata["etag"] != etag:
            raise ResourceModifiedError

    def create_entity(self, row):
        with self._lock:
            self._check(None, None)
            if (row["PartitionKey"], row["RowKey"]) in self.rows:
                raise ResourceExistsError
            self._put(row)

    def get_entity(self, partition, key):
        self._check(None, None)
        try:
            return self.rows[partition, key]
        except KeyError:
            raise ResourceNotFoundError from None

    def upsert_entity(self, row, mode):
        with self._lock:
            self._check(None, None)
            self._put(row)

    def update_entity(self, row, mode, etag, match_condition):
        with self._lock:
            self._check((row["PartitionKey"], row["RowKey"]), etag)
            self._put(row)

    def delete_entity(self, row, key=None, etag=None, match_condition=None):
        at = (row, key) if key else (row["PartitionKey"], row["RowKey"])
        with self._lock:
            self._check(at, etag)
            self.rows.pop(at, None)

    def query_entities(self, query, parameters, select=None):
        self._check(None, None)
        rows = list(self.rows.values())
        if query == "PartitionKey eq @name":
            return [row for row in rows if row["PartitionKey"] == parameters["name"]]
        assert query == "expires lt @now"
        return [row for row in rows if "expires" in row and row["expires"] < parameters["now"]]

    def list_entities(self):
        return list(self.rows.values())


@pytest.fixture(params=["fake", *(["azurite"] if AZURITE else [])])
def table(request):
    if request.param == "fake":
        yield FakeTable()
        return
    credential = AzureNamedKeyCredential("devstoreaccount1", AZURITE_KEY)
    client = TableClient(AZURITE, f"t{uuid.uuid4().hex}", credential=credential)
    client.create_table()
    yield client
    client.delete_table()


@pytest.fixture
def sent(monkeypatch):
    """What SAM sent to Telegram, as (method, fields)."""
    calls = []

    async def do_request(self, url, method, request_data=None, **timeouts):
        name = url.rsplit("/", 1)[1]
        fields = request_data.json_parameters if request_data else {}
        if name != "getMe":
            calls.append((name, fields))
        me = {"id": 1, "is_bot": True, "first_name": "SAM", "username": "sam_test_bot"}
        message = {"message_id": 1, "date": 0, "chat": {"id": 7, "type": "private"}}
        if name in ("sendPhoto", "sendMediaGroup"):
            size = {"file_id": "a", "file_unique_id": "b", "width": 1280, "height": 960}
            message["photo"] = [size]
        result = me if name == "getMe" else True if name.startswith("answer") else message
        if name == "sendMediaGroup":
            result = [message] * len(json.loads(fields["media"]))
        return 200, json.dumps({"ok": True, "result": result}).encode()

    monkeypatch.setattr(HTTPXRequest, "do_request", do_request)
    return calls


class FakeAgent:
    def __init__(self):
        self.backgrounds = []

    def answer(self, question, background=""):
        self.backgrounds.append(background)
        return SimpleNamespace(
            text="From the agent.", places=(), tools_used=(), groups=(), building=None
        )


def make_webhook(table, time, agent=None):
    """A freshly woken SAM, which shares only the table with earlier ones."""
    store = TableStore(table, clock=lambda: time.now)
    dialog = make_dialog(clock=lambda: time.now)
    sam = Assistant(dialog, agent, clock=lambda: time.now, now=lambda: NOW, limits=store)
    app = build_app("123:fake", sam)
    return server.Webhook(app, sam, store, SECRET, clock=lambda: time.now)


class Awake:
    """Runs a webhook without a web server."""

    def __init__(self, table, time, agent=None):
        self.webhook = make_webhook(table, time, agent)
        self._loop = asyncio.new_event_loop()
        self._loop.run_until_complete(self.webhook.start())

    def receive(self, *updates):
        """Several updates arrive at the same moment."""

        async def everything():
            await asyncio.gather(*(self.webhook.receive(update) for update in updates))

        self._loop.run_until_complete(everything())


def message(number, text, chat=7):
    sender = {"id": chat, "is_bot": False, "first_name": "T"}
    body = {"message_id": number, "date": 0, "from": sender, "text": text}
    return {"update_id": number, "message": {**body, "chat": {"id": chat, "type": "private"}}}


@pytest.fixture
def time():
    return SimpleNamespace(now=1_000_000.0)


def texts(sent, chat=None):
    def text(name, fields):
        if name == "sendMediaGroup":
            return json.loads(fields["media"])[0]["caption"]
        return fields["text"] if name == "sendMessage" else fields["caption"]

    return [
        text(name, fields)
        for name, fields in sent
        if name in ("sendMessage", "sendPhoto", "sendMediaGroup")
        and chat in (None, int(fields["chat_id"]))
    ]


@pytest.mark.parametrize("room, method", [("2.303", "sendPhoto"), ("2.305", "sendMediaGroup")])
def test_answers_with_photos(table, sent, time, room, method):
    Awake(table, time).receive(message(1, room))
    assert [name for name, _ in sent] == [method]
    assert f"Room {room}" in texts(sent)[0]


def test_remembers_the_chat_after_sleeping(table, sent, time):
    Awake(table, time).receive(message(1, "TT20"))
    Awake(table, time).receive(message(2, "which floor is it on"))
    assert texts(sent)[-1] == "Think Tank 20 is on Level 3 of Building 2."


def test_chats_stay_apart_and_expire(table, sent, time):
    Awake(table, time).receive(message(1, "TT20"))
    Awake(table, time).receive(message(2, "which floor is it on", chat=8))
    assert "Which place" in texts(sent)[-1]
    time.now += MEMORY_SECONDS + 1
    Awake(table, time).receive(message(3, "which floor is it on"))
    assert "Which place" in texts(sent)[-1]


def test_old_and_new_version_side_by_side(table, sent, time):
    """During a release both can be awake for a moment."""
    first, second = Awake(table, time), Awake(table, time)
    first.receive(message(1, "TT20"))
    second.receive(message(2, "food"))  # "it" is no longer a room
    first.receive(message(3, "which floor is it on"))
    assert "Which place" in texts(sent)[-1]


def test_a_resent_update_is_answered_once(table, sent, time):
    sam = Awake(table, time)
    sam.receive(message(1, "TT20"), message(1, "TT20"))
    Awake(table, time).receive(message(1, "TT20"))
    assert len(texts(sent)) == 1


def test_the_agent_sees_messages_from_before_it_slept(table, sent, time):
    agent = FakeAgent()
    Awake(table, time, agent).receive(message(1, "TT20"))
    Awake(table, time, agent).receive(message(2, "my laptop is broken"))
    assert "the user said: TT20" in agent.backgrounds[-1]


def test_limits_survive_sleeping(table, sent, time):
    agent = FakeAgent()
    copies = [Awake(table, time, agent) for _ in range(2)]
    for number in range(CHAT_LIMIT + 4):
        copies[number % 2].receive(message(number, "my laptop is broken"))
    assert len(agent.backgrounds) == CHAT_LIMIT


# Several people at once, which a laptop copy never has


def test_one_slow_reply_does_not_hold_up_others(table, sent, time):
    class SlowAgent(FakeAgent):
        def answer(self, question, background=""):
            assert done.wait(20), "the other chat was never answered"
            return super().answer(question, background)

    done = threading.Event()
    sam = Awake(table, time, SlowAgent())

    async def both():
        slow = asyncio.create_task(sam.webhook.receive(message(1, "my laptop is broken")))
        await sam.webhook.receive(message(2, "TT20", chat=8))
        assert "Room 2.305" in texts(sent, chat=8)[0] and not texts(sent, chat=7)
        done.set()
        await slow

    sam._loop.run_until_complete(both())
    assert texts(sent, chat=7) == ["From the agent."]


def test_many_chats_at_once_stay_apart(table, sent, time):
    rooms = {"TT20": "Think Tank 20", "library": "Library", "TT5": "Think Tank 5"}
    asked = {chat: list(rooms)[chat % 3] for chat in range(100, 140)}
    sam = Awake(table, time)
    sam.receive(*(message(chat, text, chat) for chat, text in asked.items()))
    sam.receive(*(message(chat + 500, "which floor is it on", chat) for chat in asked))
    for chat, text in asked.items():
        assert rooms[text] in texts(sent, chat)[-1]


def test_two_quick_messages_in_one_chat_stay_in_order(table, sent, time):
    Awake(table, time).receive(message(1, "TT20"), message(2, "which floor is it on"))
    assert sorted(texts(sent))[-1] == "Think Tank 20 is on Level 3 of Building 2."


def test_a_later_message_cannot_overtake(sent, time):
    class SlowFirst(FakeTable):
        def create_entity(self, row):
            if row["RowKey"] == "1":
                sleep(0.3)
            super().create_entity(row)

    Awake(SlowFirst(), time).receive(message(1, "TT20"), message(2, "which floor is it on"))
    assert texts(sent)[-1] == "Think Tank 20 is on Level 3 of Building 2."


def test_total_limit(table):
    store = TableStore(table)
    assert [store.take("2026-12-24", chat, 5, 3) for chat in range(5)] == [1, 1, 1, 0, 0]
    assert store.take("2026-12-25", 1, 5, 3)


def test_a_question_can_be_given_back(table):
    store = TableStore(table)
    day = "2026-12-24"
    assert [store.take(day, 1, 2, 9) for _ in range(3)] == [1, 2, 0]
    store.give_back(day, 1)
    assert [store.take(day, 1, 2, 9) for _ in range(2)] == [2, 0]
    assert store.take(day, 2, 2, 3)
    assert not store.take(day, 3, 2, 3)  # everyone's total
    store.give_back(day, 2)
    assert store.take(day, 4, 2, 3)


def test_a_broken_table_is_not_called_a_limit(sent, time):
    table, agent = FakeTable(), FakeAgent()
    sam = Awake(table, time, agent)
    table.down = True
    sam.receive(message(1, "my laptop is broken"))
    assert not agent.backgrounds and LIMIT_REACHED not in texts(sent)[0]
    TableStore(table).give_back("2026-12-24", 1)  # only logs the problem


def test_the_last_questions_are_not_given_out_twice(table):
    store = TableStore(table)
    with ThreadPoolExecutor(8) as pool:
        given = list(pool.map(lambda chat: store.take("2026-12-24", chat, 5, 6), range(24)))
    # When it's too busy to count safely SAM refuses, so fewer is fine but more is not.
    assert 1 <= sum(given) <= 6


# What is stored


def test_rows_expire_and_no_location_is_stored(table, sent, time):
    sam = Awake(table, time, FakeAgent())
    place = message(1, "x")
    del place["message"]["text"]
    place["message"]["location"] = {"latitude": 1.34123, "longitude": 103.96345}
    sam.receive(place)
    sam.receive(message(2, "my laptop is broken"))
    rows = list(table.list_entities())
    now = datetime.fromtimestamp(time.now, UTC)
    kinds = Counter(row["PartitionKey"] for row in rows)
    assert kinds == {"update": 2, "limit": 2, "chat": 1, "people": 1, "people 1970-01": 1}
    assert all(row["expires"] > now for row in rows if row["PartitionKey"] != "people")
    assert "103.96" not in json.dumps([dict(row) for row in rows], default=str)


def other_rows(table):
    rows = table.list_entities()
    return {row["RowKey"] for row in rows if not row["PartitionKey"].startswith("people")}


def test_expired_rows_are_deleted_on_waking(table, sent, time):
    Awake(table, time).receive(message(1, "TT20"))
    time.now += MEMORY_SECONDS + 1
    Awake(table, time).receive(message(2, "food", chat=8))
    assert other_rows(table) == {"1", "2"}  # chat 7 is gone
    time.now += DAY + 1
    Awake(table, time).receive(message(3, "food", chat=8))
    assert other_rows(table) == {"3"}


def test_sam_still_answers_without_its_table(sent, time):
    table = FakeTable()
    sam = Awake(table, time, agent := FakeAgent())
    table.down = True
    sam.receive(message(1, "TT20"))
    sam.receive(message(2, "my laptop is broken"))
    assert "Room 2.305" in texts(sent)[0] and len(texts(sent)) == 2
    assert not agent.backgrounds  # no limit to check, so no LLM


# How many people use SAM


def totals(caplog):
    lines = [f"{r.levelname} {r.name} {r.getMessage()}" for r in caplog.records]
    return [m.groups() for line in lines if (m := re.search(report.PEOPLE, line))]


def test_each_person_counts_once(table, sent, time, caplog):
    caplog.set_level("INFO")
    sam = Awake(table, time)
    for number, chat in enumerate([7, 7, 8, 7, 8], 1):
        sam.receive(message(number, "TT20", chat))
    assert totals(caplog) == [("1", "1970-01", "1"), ("2", "1970-01", "2")]
    Awake(table, time).receive(message(6, "TT20", 7))  # after sleeping
    assert totals(caplog)[-1] == ("2", "1970-01", "2")


def test_a_new_month_starts_again_but_the_total_stays(table, sent, time, caplog):
    caplog.set_level("INFO")
    Awake(table, time).receive(message(1, "TT20", 7), message(2, "TT20", 8))
    time.now += 60 * DAY
    sam = Awake(table, time)
    sam.receive(message(3, "TT20", 8))
    assert totals(caplog)[-1] == ("1", "1970-03", "2")
    names = Counter(row["PartitionKey"] for row in table.list_entities())
    assert names["people"] == 2 and "people 1970-01" not in names


def test_a_group_counts_the_people_in_it(table, sent, time, caplog):
    caplog.set_level("INFO")
    sam = Awake(table, time)
    for number, person in enumerate([7, 8], 1):
        update = message(number, "/start", chat=-100)
        update["message"]["from"]["id"] = person
        update["message"]["chat"]["type"] = "group"
        sam.receive(update)
    assert totals(caplog)[-1] == ("2", "1970-01", "2")


def test_the_real_id_is_not_kept_with_the_count(table, sent, time, caplog):
    caplog.set_level("INFO")
    person = 987_654_321
    Awake(table, time).receive(message(1, "TT20", person))
    kept = [dict(r) for r in table.list_entities() if r["PartitionKey"].startswith("people")]
    # Not caplog.text: that includes Azure's own request lines, which SAM turns off (create_app).
    logged = [r.getMessage() for r in caplog.records if r.name.startswith("sam.")]
    assert kept and logged
    assert str(person) not in json.dumps([kept, logged], default=str)
    assert server.person_code(person, "one") != server.person_code(person, "two")


def test_a_person_is_counted_later_if_the_table_was_down(sent, time, caplog):
    caplog.set_level("INFO")
    table = FakeTable()
    sam = Awake(table, time)
    table.down = True
    sam.receive(message(1, "TT20"))
    assert not totals(caplog) and "Room 2.305" in texts(sent)[0]
    table.down = False
    sam.receive(message(2, "TT20"))
    assert totals(caplog) == [("1", "1970-01", "1")]


# The door


@pytest.fixture
def settings(monkeypatch):
    monkeypatch.setenv("WEBHOOK_SECRET", SECRET)
    monkeypatch.setenv("TELEGRAM_BOT_TOKEN", "123:fake")
    monkeypatch.delenv("LLM_MODEL", raising=False)


@pytest.fixture
def door(settings, sent, time):
    with TestClient(server.create_app(lambda: make_webhook(FakeTable(), time))) as client:
        yield client


def test_telegram_gets_in(door, sent):
    for number in (1, 2):
        reply = door.post(
            "/telegram", json=message(number, "TT20"), headers={server.SECRET_HEADER: SECRET}
        )
        assert reply.status_code == 200
    assert len(texts(sent)) == 2


@pytest.mark.parametrize("secret", [None, "", "wrong", "é".encode()])
def test_strangers_are_turned_away(door, sent, secret):
    headers = {} if secret is None else {server.SECRET_HEADER: secret}
    assert door.post("/telegram", json=message(1, "TT20"), headers=headers).status_code == 403
    assert not sent


def test_nothing_else_is_public(door, monkeypatch):
    assert door.get("/health").json() == {"ok": True, "version": "dev"}
    monkeypatch.setenv("SAM_VERSION", "abc123")  # set when GitHub builds the image
    assert door.get("/health").json()["version"] == "abc123"
    for path in ("/", "/docs", "/redoc", "/openapi.json", "/telegram"):
        assert door.get(path).status_code in (404, 405)


@pytest.mark.parametrize("name", ["WEBHOOK_SECRET", "TELEGRAM_BOT_TOKEN"])
def test_refuses_to_start_without_its_keys(settings, monkeypatch, name):
    monkeypatch.setenv(name, "")
    with pytest.raises(SystemExit, match=name):
        server.create_app()


def test_a_rejected_token_stays_out_of_the_error(settings, time, monkeypatch):
    async def do_request(self, url, method, request_data=None, **timeouts):
        return 401, b'{"ok": false, "error_code": 401, "description": "Unauthorized"}'

    monkeypatch.setattr(HTTPXRequest, "do_request", do_request)
    with pytest.raises(RuntimeError) as error:
        with TestClient(server.create_app(lambda: make_webhook(FakeTable(), time))):
            pass
    assert "123:fake" not in str(error.value) and error.value.__suppress_context__


def test_the_whole_thing_builds_from_settings(settings, sent, monkeypatch):
    monkeypatch.setattr(server, "open_table", FakeTable)
    with TestClient(server.create_app()) as client:
        headers = {server.SECRET_HEADER: SECRET}
        assert client.post("/telegram", json=message(1, "TT20"), headers=headers).is_success
    assert "Room 2.305" in texts(sent)[0]


def test_waking_does_not_load_the_llm_libraries():
    code = (
        "import sys; from sam import server; server.open_table = lambda: None; "
        "server.build_webhook(); "
        "print([m for m in ('langchain', 'langgraph', 'google.genai') if m in sys.modules])"
    )
    env = {**os.environ, "LLM_MODEL": "google_genai:any", "TELEGRAM_BOT_TOKEN": "123:fake"}
    env["WEBHOOK_SECRET"] = SECRET
    env["PYTHONPATH"] = os.pathsep.join(sys.path)
    result = subprocess.run([sys.executable, "-c", code], env=env, capture_output=True, text=True)
    assert result.stdout.strip() == "[]", result.stderr


def test_an_agent_that_cannot_load_leaves_the_simple_reply(table, sent, time):
    def load():
        raise ValueError("no key")

    Awake(table, time, LazyAgent(load)).receive(message(1, "my laptop is broken"))
    assert len(texts(sent)) == 1 and "went wrong" not in texts(sent)[0]


def test_the_agent_loads_once(table, sent, time):
    loaded = []
    agent = LazyAgent(lambda: loaded.append(FakeAgent()) or loaded[-1])
    sam = Awake(table, time, agent)
    sam.receive(*(message(n, "my laptop is broken", chat=n) for n in range(1, 5)))
    assert len(loaded) == 1 and texts(sent) == ["From the agent."] * 4


def test_the_table_opens_with_an_identity_or_the_emulator(monkeypatch):
    from sam.store import open_table

    monkeypatch.delenv("TABLE_CONNECTION_STRING", raising=False)
    monkeypatch.setenv("TABLE_ENDPOINT", "https://example.table.core.windows.net/")
    monkeypatch.setenv("AZURE_CLIENT_ID", "sam-identity")
    real, used = azure.identity.ManagedIdentityCredential, []
    monkeypatch.setattr(
        azure.identity, "ManagedIdentityCredential", lambda **ids: used.append(ids) or real(**ids)
    )
    assert re.match(r"https://example\.table\.core\.windows\.net", open_table().url)
    assert used == [{"client_id": "sam-identity"}]  # Express needs to be told which one
    monkeypatch.setenv(
        "TABLE_CONNECTION_STRING",
        f"DefaultEndpointsProtocol=http;AccountName=devstoreaccount1;AccountKey={AZURITE_KEY};"
        "TableEndpoint=http://127.0.0.1:10002/devstoreaccount1;",
    )
    assert "127.0.0.1" in open_table().url
