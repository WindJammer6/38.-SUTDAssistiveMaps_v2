"""Decides who answers: the simple search first, the LLM agent only when that isn't sure."""

import logging
import os
import re
import threading
import time
import unicodedata
from dataclasses import replace

from sam.dialog import (
    ASK_BUTTON,
    MAX_BUTTONS,
    MEMORY_SECONDS,
    MORE,
    Dialog,
    Reply,
    build_dialog,
    option_choices,
    plain,
)
from sam.live import clock_time, now_in_singapore
from sam.store import MemoryLimits

log = logging.getLogger("sam.assistant")

MAX_QUESTION = 400  # characters
MAX_TURNS = 3  # earlier exchanges the agent can see
MAX_REMEMBERED = 600  # characters of each answer
DAILY_LIMIT = 200  # agent questions a day, for everyone together
CHAT_LIMIT = 30  # and for one chat

LIMIT_REACHED = (
    "I've reached today's limit for harder questions, so I can only give simple answers. "
    "Please ask me again after midnight."
)
LAST_QUESTION = (
    f"That was the last of your {CHAT_LIMIT} harder questions for today. Until midnight I can "
    "only give simple answers, in English."
)
# Google's own limits. Its day ends at 3 or 4 pm in Singapore, depending on the time of year.
OUT_FOR_THE_DAY = (
    "The AI I use for harder questions has reached its free limit for today, so I can only give "
    "simple answers. It will be back by 4 pm {day}."
)
OUT_FOR_A_MINUTE = (
    "I'm getting too many harder questions right now, so I can only give simple answers. "
    "Please ask again in a minute."
)
ENGLISH_ONLY = (
    'Sorry, right now I can only understand English. Please try something like "library", '
    '"2.305" or "next bus", or ask again in your language later.'
)
# Words that show a message isn't in English even though it has only plain letters. The simple
# search would miss them if the message also has a word it knows, as in "bus 24 kapan datang".
OTHER_LANGUAGES = set(
    """mana dimana bila kapan berapa bagaimana saya boleh hujan cuaca perpustakaan tandas datang
    donde cuando quiero llega autobus biblioteca quand trouve bibliotheque wo wann ist komme
    bibliothek saan nasaan paano kailan""".split()
)


def is_english(message: str) -> bool:
    """A quick guess. Accents don't count, because of words like "café"."""
    plain = unicodedata.normalize("NFKD", message.lower())
    plain = "".join(c for c in plain if not unicodedata.combining(c))
    if any(c.isalpha() and not c.isascii() for c in plain.replace("ø", "o")):
        return False
    return not OTHER_LANGUAGES & set(re.findall(r"[a-z]+", plain))


class LazyAgent:
    """Loads the LLM libraries at the first question that needs them. They take several seconds,
    and most questions never do."""

    def __init__(self, load):
        self._load = load
        self._agent = None
        self._lock = threading.Lock()

    def answer(self, question: str, background: str = ""):
        from sam.agent import NoReplyError

        with self._lock:
            if self._agent is None:
                try:
                    self._agent = self._load()
                except Exception as error:  # such as a missing key; the simple reply still works
                    raise NoReplyError(f"Couldn't load: {type(error).__name__}") from error
        return self._agent.answer(question, background)


class Assistant:
    def __init__(
        self,
        dialog: Dialog,
        agent=None,
        clock=time.monotonic,
        now=now_in_singapore,
        limits=None,
    ):
        self._dialog = dialog
        self._agent = agent
        self._clock = clock
        self._now = now
        self._turns: dict[int, list[tuple[float, str, str]]] = {}
        self._limits = limits or MemoryLimits()

    @property
    def has_agent(self) -> bool:
        return self._agent is not None

    def locate(self, lat: float, lng: float) -> Reply:
        return self._dialog.locate(lat, lng)  # never sent to the LLM

    def bus_stops(self) -> Reply:
        return self._dialog.bus_stops()

    def pick(self, chat_id: int, data: str) -> Reply:
        reply = self._dialog.pick(chat_id, data)
        pin = reply.place or reply.pin
        if pin:
            self._remember(chat_id, pin.name, reply.text)
        elif reply.title:  # a group of similar places, or one level of a building
            self._remember(chat_id, reply.title, reply.text)
        elif data.startswith(ASK_BUTTON):  # part of a long list
            self._remember(chat_id, data.removeprefix(ASK_BUTTON), reply.text)
        return reply

    def answer(self, chat_id: int, message: str, username: str | None = None) -> Reply:
        # The list is already complete, and the LLM would only make up the rest.
        if MORE.fullmatch(plain(message)) and (turns := self._recent(chat_id)):
            if again := self._dialog.list_again(*turns[-1][1:]):
                return again
        english = is_english(message)
        asked = None
        if turns := self._recent(chat_id):
            asked = self._dialog.which_one(message, *turns[-1][1:])
        reply = self._dialog.answer(chat_id, asked or message)
        note = ""
        if self._agent and len(message) <= MAX_QUESTION and not (reply.sure and english):
            today = self._now().date().isoformat()
            used = self._limits.take(today, chat_id, CHAT_LIMIT, DAILY_LIMIT)
            if used:
                found, note = self._ask_agent(chat_id, message, today, username)
                if found:
                    self._remember(chat_id, message, found.text)
                    if used == CHAT_LIMIT:
                        found = replace(found, text=f"{found.text}\n\n{LAST_QUESTION}")
                    return found
            elif used == 0:
                log.warning("Agent limit reached for today")
                note = LIMIT_REACHED
        if not english and not reply.sure and not reply.choices:
            reply = Reply(ENGLISH_ONLY)
        log.info("Answered by the simple search")
        self._remember(chat_id, message, reply.text)
        # With buttons, the note goes first, so that "Did you mean:" stays right above them.
        parts = [note, reply.text] if reply.choices else [reply.text, note]
        return replace(reply, text="\n\n".join(parts)) if note else reply

    def _ask_agent(
        self, chat_id: int, message: str, today: str, username: str | None
    ) -> tuple[Reply | None, str]:
        """The answer, or None and what to tell the user about it, if anything."""
        from sam.agent import AgentError, NoReplyError

        now = self._now()
        lines = [f"Time in Singapore: {now:%A} {now.day} {now:%B %Y}, {clock_time(now)}"]
        if username:
            lines.append(f"The user's Telegram username: {username}")
        for _, question, answer in self._recent(chat_id):
            lines.append(f"Earlier, the user said: {question}\nSam replied: {answer}")
        try:
            found = self._agent.answer(message, "\n".join(lines))
        except AgentError as error:
            log.warning("Agent gave no usable answer: %s", error)
            if isinstance(error, NoReplyError):
                self._limits.give_back(today, chat_id)  # nobody should pay for Google's failure
                if error.limit == "day":
                    return None, OUT_FOR_THE_DAY.format(
                        day="today" if now.hour < 16 else "tomorrow"
                    )
                if error.limit == "minute":
                    return None, OUT_FOR_A_MINUTE
            return None, ""
        log.info("Answered by the agent using %s", ", ".join(found.tools_used) or "no tools")
        if found.building:
            return replace(self._dialog.building(found.building), text=found.text), ""
        if len(found.places) == 1 and not found.groups:
            self._dialog.remember_place(chat_id, found.places[0])
            return Reply(found.text, place=found.places[0]), ""
        said = found.text.lower()

        def position(option) -> int:  # so the buttons are in the same order as the answer
            names = [option] if isinstance(option, str) else [option.name, *option.codes]
            return min((i for n in names if (i := said.find(n.lower())) >= 0), default=len(said))

        options = sorted((*found.groups, *found.places), key=position)
        return Reply(found.text, choices=option_choices(options[:MAX_BUTTONS])), ""

    def _recent(self, chat_id: int) -> list[tuple[float, str, str]]:
        cutoff = self._clock() - MEMORY_SECONDS
        return [turn for turn in self._turns.get(chat_id, []) if turn[0] >= cutoff]

    def _remember(self, chat_id: int, question: str, answer: str) -> None:
        if not self._agent:
            return
        # Forget other expired chats too. Changed in place, because on a server several chats are
        # answered at the same time.
        for other in list(self._turns):
            if not self._recent(other):
                self._turns.pop(other, None)
        turn = (self._clock(), question[:MAX_QUESTION], answer[:MAX_REMEMBERED])
        self._turns[chat_id] = [*self._recent(chat_id), turn][-MAX_TURNS:]

    # The server saves a chat after each message, because SAM may be asleep before the next one.

    def snapshot(self, chat_id: int) -> dict:
        state = {"last": self._dialog.last_place(chat_id), "turns": self._recent(chat_id)}
        return {key: value for key, value in state.items() if value}

    def restore(self, chat_id: int, state: dict) -> None:
        """Replaces whatever this copy remembered, which may be out of date."""
        self._dialog.set_last_place(chat_id, state.get("last"))
        self._turns[chat_id] = [tuple(turn) for turn in state.get("turns", [])]


def build_assistant(clock=time.monotonic, limits=None, lazy=False) -> Assistant:
    """Reads LTA_ACCOUNT_KEY and LLM_MODEL. Without LLM_MODEL there is no agent.

    `lazy` starts faster, but only finds a wrong LLM_MODEL when a question needs it.
    """
    dialog = build_dialog(os.environ.get("LTA_ACCOUNT_KEY"), clock)
    name = os.environ.get("LLM_MODEL")
    if not name:
        return Assistant(dialog, clock=clock, limits=limits)

    def load_agent():
        from sam.agent import CampusAgent, load_model  # slow to import, so only when used

        return CampusAgent(load_model(name), dialog, dialog.search)

    agent = LazyAgent(load_agent) if lazy else load_agent()
    return Assistant(dialog, agent, clock=clock, limits=limits)
