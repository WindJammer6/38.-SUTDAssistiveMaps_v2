"""What has to survive between messages: recent chat, daily limits, updates already handled and how
many people have used SAM.

On a laptop SAM keeps these in memory. On Azure SAM stops when nobody is using it, so they live in
one Azure table. Rows have an `expires` time, except the all-time list of people. The table doesn't
delete old rows by itself, so SAM does it while awake.
"""

import json
import logging
import os
import time
from collections import Counter
from datetime import UTC, datetime, timedelta

log = logging.getLogger("sam.store")

DAY = 24 * 60 * 60
TABLE = "sam"


class MemoryLimits:
    """Counts agent questions for one running copy of SAM."""

    def __init__(self):
        self._day = None
        self._used: Counter[int] = Counter()

    def take(self, day: str, chat_id: int, chat_limit: int, total_limit: int) -> int:
        """Counts one question. How many the chat has now used today, or 0 at a limit."""
        if day != self._day:
            self._day = day
            self._used.clear()
        if self._used[chat_id] >= chat_limit or self._used.total() >= total_limit:
            return 0
        self._used[chat_id] += 1
        return self._used[chat_id]

    def give_back(self, day: str, chat_id: int) -> None:
        if day == self._day and self._used[chat_id] > 0:
            self._used[chat_id] -= 1


class LimitReached(Exception):
    pass


def open_table():
    """TABLE_ENDPOINT on Azure, where SAM's own identity is the key, so there is no password.
    TABLE_CONNECTION_STRING for the emulator on a laptop."""
    from azure.data.tables import TableClient

    # Short, because someone is waiting for the reply.
    options = {"retry_total": 2, "connection_timeout": 3, "read_timeout": 5}
    if connection := os.environ.get("TABLE_CONNECTION_STRING"):
        return TableClient.from_connection_string(connection, TABLE, **options)
    from azure.identity import ManagedIdentityCredential

    endpoint = os.environ["TABLE_ENDPOINT"]
    credential = ManagedIdentityCredential(client_id=os.environ.get("AZURE_CLIENT_ID"))
    return TableClient(endpoint, TABLE, credential=credential, **options)


class TableStore:
    """If the table can't be reached, SAM forgets the chat and skips the LLM, but still answers."""

    def __init__(self, table, clock=time.time):
        self._table = table
        self._clock = clock

    def _expires(self, seconds: int) -> datetime:
        return datetime.fromtimestamp(self._clock(), UTC) + timedelta(seconds=seconds)

    def is_new(self, update_id: int) -> bool:
        """False if this update was seen before. Telegram resends one when a reply is slow."""
        from azure.core.exceptions import AzureError, ResourceExistsError

        row = {"PartitionKey": "update", "RowKey": str(update_id), "expires": self._expires(DAY)}
        try:
            self._table.create_entity(row)
        except ResourceExistsError:
            return False
        except AzureError as error:
            log.error("Couldn't check for a repeated update: %s", type(error).__name__)
        return True

    def load(self, chat_id: int) -> dict:
        from azure.core.exceptions import AzureError, ResourceNotFoundError

        try:
            # An expired row can still be here; the ages inside are checked as well.
            return json.loads(self._table.get_entity("chat", str(chat_id))["state"])
        except ResourceNotFoundError:
            return {}
        except AzureError as error:
            log.error("Couldn't load a chat: %s", type(error).__name__)
            return {}

    def save(self, chat_id: int, state: dict, seconds: int) -> None:
        from azure.core.exceptions import AzureError
        from azure.data.tables import UpdateMode

        row = {"PartitionKey": "chat", "RowKey": str(chat_id)}
        try:
            if state:
                row |= {"state": json.dumps(state), "expires": self._expires(seconds)}
                self._table.upsert_entity(row, mode=UpdateMode.REPLACE)
            else:
                self._table.delete_entity(row["PartitionKey"], row["RowKey"])
        except AzureError as error:
            log.error("Couldn't save a chat: %s", type(error).__name__)

    def take(self, day: str, chat_id: int, chat_limit: int, total_limit: int) -> int | None:
        """Counts one question. How many the chat has now used today, 0 at a limit, or None if the
        table can't be reached."""
        from azure.core.exceptions import AzureError

        try:
            used = self._count(f"{day}_{chat_id}", 1, chat_limit)
            self._count(day, 1, total_limit)
        except LimitReached:
            return 0
        except AzureError as error:
            log.error("Couldn't check the daily limit: %s", type(error).__name__)
            return None
        return used

    def give_back(self, day: str, chat_id: int) -> None:
        """Takes one question off the count again."""
        from azure.core.exceptions import AzureError

        try:
            self._count(f"{day}_{chat_id}", -1)
            self._count(day, -1)
        except (LimitReached, AzureError) as error:
            log.error("Couldn't give back a question: %s", type(error).__name__)

    def _count(self, key: str, change: int, limit: int | None = None) -> int:
        """The new count. Only counts if nobody else changed the row in between, so two questions
        at the same moment can't both take the last one."""
        from azure.core import MatchConditions
        from azure.core.exceptions import (
            ResourceExistsError,
            ResourceModifiedError,
            ResourceNotFoundError,
        )
        from azure.data.tables import UpdateMode

        for _ in range(10):
            row = {"PartitionKey": "limit", "RowKey": key, "expires": self._expires(2 * DAY)}
            try:
                found = self._table.get_entity("limit", key)
            except ResourceNotFoundError:
                found = None
            asked = found["asked"] if found else 0
            if limit is not None and asked >= limit:
                raise LimitReached
            row["asked"] = max(0, asked + change)
            try:
                if found is None:
                    self._table.create_entity(row)
                else:
                    self._table.update_entity(
                        row,
                        mode=UpdateMode.REPLACE,
                        etag=found.metadata["etag"],
                        match_condition=MatchConditions.IfNotModified,
                    )
                return row["asked"]
            except (ResourceExistsError, ResourceModifiedError):
                continue  # someone else counted first
        raise LimitReached  # too busy to count safely, so don't use the LLM

    def count_person(self, code: str, month: str) -> tuple[int, int] | None:
        """How many different people used SAM this month and ever, this one included. The code
        stands for one person and is all that is stored. None if the table can't be reached."""
        from azure.core.exceptions import AzureError, ResourceExistsError

        lists = {f"people {month}": {"expires": self._expires(40 * DAY)}, "people": {}}
        try:
            for name, extra in lists.items():
                try:
                    self._table.create_entity({"PartitionKey": name, "RowKey": code, **extra})
                except ResourceExistsError:
                    pass
            return tuple(
                sum(
                    1
                    for _ in self._table.query_entities(
                        "PartitionKey eq @name", parameters={"name": name}, select=["RowKey"]
                    )
                )
                for name in lists
            )
        except AzureError as error:
            log.error("Couldn't count a person: %s", type(error).__name__)
            return None

    def delete_expired(self) -> None:
        from azure.core import MatchConditions
        from azure.core.exceptions import AzureError, ResourceModifiedError, ResourceNotFoundError

        try:
            rows = self._table.query_entities(
                "expires lt @now", parameters={"now": self._expires(0)}
            )
            for row in rows:
                try:
                    self._table.delete_entity(
                        row,
                        etag=row.metadata["etag"],
                        match_condition=MatchConditions.IfNotModified,
                    )
                except (ResourceModifiedError, ResourceNotFoundError):
                    pass  # it was renewed or deleted meanwhile
        except AzureError as error:
            log.error("Couldn't delete expired rows: %s", type(error).__name__)
