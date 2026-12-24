"""The LangGraph agent, for questions the simple search can't resolve.

    START -> agent <-> tools
               |
             check -> END, or back to agent if it used no tool or invented something

The LLM reads the question and picks tools. Every fact must come from a tool: `check` rejects
an answer containing a number, link or place name that no tool returned.
"""

import json
import logging
import re
from dataclasses import dataclass
from typing import Annotated, TypedDict

from langchain.chat_models import init_chat_model
from langchain_core.language_models import BaseChatModel
from langchain_core.messages import AIMessage, AnyMessage, HumanMessage, SystemMessage, ToolMessage
from langchain_core.tools import tool
from langgraph.graph import END, START, StateGraph
from langgraph.graph.message import add_messages
from langgraph.prebuilt import ToolNode

from sam.dialog import EXTRA_TYPES, FOOD, Dialog
from sam.directory import Place
from sam.nearby import nearest
from sam.search import CampusSearch

log = logging.getLogger("sam.agent")

MAX_TOOL_ROUNDS = 5
MAX_RESULTS = 10
MAX_RETRIES = 2  # one nudge to use a tool, one to fix unsupported details

SYSTEM = """You are SAM (short for SUTD Assistive Maps), a campus assistant for the Singapore \
University of Technology and Design (SUTD), answering in a Telegram chat.

Use the tools for every fact. Your own knowledge of SUTD is out of date, so if the tools don't \
have something, say you don't know. Never fill a gap with a guess.

- If the question could mean several places, ask one short question.
- When you name a place, give its code, building and level.
- Room records don't say whether a room is free, quiet, open or bookable. Only if the user asks \
about that, say so, and offer places of the right type.
- Never name an office, team or service from memory. Pick the closest one in the list below and \
look it up with search_places.
- You can't see the user's location. For "near me", tell them to send: near me
- Write room codes, numbers and times exactly as the tools give them. Don't add up or convert \
them, and write counts as words ("three rooms").
- For anyone who teaches at SUTD, use find_professor. If it returns a link, give the link \
exactly as written, and never state an office or email it didn't return.
- If the question isn't about campus life at SUTD, say what you can help with instead.

Reply in plain text without Markdown, in at most about 80 words.

Named places you can look up: {names}."""

NUDGE = (
    "Automatic check: you answered without using a tool. If the question is about anything at "
    "SUTD, look it up now and answer from the result. If it isn't, repeat your answer."
)

RETRY = (
    "Automatic check: your answer contains details that no tool returned: {problems}. "
    "Answer again using only what the tools returned, or say you don't know."
)

NUMBER = re.compile(r"\d+(?:[.:]\d+)*(?:[a-z](?![a-z]))?")
LINK = re.compile(r"\S+@\S+\.\w+|https?://\S+")
LIST_MARKER = re.compile(r"^\s*\d+[.)]\s", re.M)


class AgentError(Exception):
    """No trustworthy answer. The caller falls back to the simple reply."""


class State(TypedDict):
    messages: Annotated[list[AnyMessage], add_messages]
    background: str  # earlier turns and the time: also counts as known
    problems: list[str]
    retries: int


@dataclass(frozen=True)
class AgentAnswer:
    text: str
    places: tuple[Place, ...]  # places the answer names, for pins and buttons
    tools_used: tuple[str, ...]


def _describe(place: Place) -> dict:
    record = {
        "code": place.code,
        "name": place.name,
        "type": place.type,
        "building": place.building,
        "level": place.floor,
        "nearest_lift": place.lift_lobby,
        "capacity": place.capacity,
    }
    return {key: value for key, value in record.items() if value is not None}


def make_tools(dialog: Dialog, search: CampusSearch) -> list:
    types = ", ".join(sorted({p.type for p in search.places}))

    @tool
    def search_places(
        query: str = "",
        type: str = "",
        building: str = "",
        level: int | None = None,
        min_capacity: int | None = None,
    ) -> str:
        """Find rooms and places on campus. Give at least one argument."""
        building = building.lower().removeprefix("building").strip()
        result = search.search(query) if query else None

        def matching(places, type) -> list[Place]:
            return [
                p
                for p in places
                # By name too: the 300-seat Auditorium is filed under Lecture Theatre.
                if (not type or type.lower() in (p.type.lower(), p.name.lower()))
                and (not building or p.building == building)
                and (level is None or p.floor == level)
                and (min_capacity is None or (p.capacity or 0) >= min_capacity)
            ]

        found = matching(result.places if result else search.places, type)
        answer = {"match": result.kind.value if result else "filtered"}
        # A 300-seat "hall" may be called an auditorium: keep the size, drop the name.
        if not found and min_capacity is not None:
            found = matching(search.places, type) or matching(search.places, "")
            if found:
                answer["match"] = "other_name"
                answer["warning"] = (
                    "Nothing with that name or type is recorded as big enough. These places are."
                )
        answer["total"] = len(found)
        if min_capacity is not None:
            answer["note"] = (
                "Only places with a recorded capacity are listed. Suggest these first. For any "
                "other place, say its capacity isn't recorded."
            )
        answer["places"] = [_describe(p) for p in found[:MAX_RESULTS]]
        return json.dumps(answer, ensure_ascii=False)

    search_places.description += (
        " `query` is a name, nickname or room code. `type` is one of: "
        f"{types}. `match` in the result is 'found' for a sure match and 'suggestions' for a guess."
    )

    @tool
    def find_nearby(place: str, type: str = "") -> str:
        """List the places closest to a named place or room code, optionally of one type,
        which can also be "Food" or "Bus stop". Distances are straight lines."""
        result = search.search(place)
        if len(result.places) != 1:
            options = [_describe(p) for p in result.places[:MAX_RESULTS]]
            return json.dumps({"error": "Which place?", "options": options}, ensure_ascii=False)
        start = result.places[0]
        extra = next((t for t in EXTRA_TYPES if t.lower() == type.lower()), None)
        if extra:
            rows = [
                {
                    "name": item.name,
                    "where": item.location if extra == FOOD else item.road,
                    "metres": int(round(metres, -1)),
                }
                for metres, item in dialog.extras_by_distance(extra, start.lat, start.lng)
            ]
            return json.dumps({"from": _describe(start), "places": rows}, ensure_ascii=False)
        kind = next((p.type for p in search.places if p.type.lower() == type.lower()), None)
        if type and not kind:
            return json.dumps({"error": f"Unknown type. Use one of: {types}, Food, Bus stop"})
        close = nearest(search.places, start.lat, start.lng, kind, limit=6)
        rows = [
            {**_describe(p), "metres": int(round(metres, -1))} for metres, p in close if p != start
        ]
        return json.dumps({"from": _describe(start), "places": rows[:5]}, ensure_ascii=False)

    @tool
    def find_professor(query: str) -> str:
        """Find a professor by name or pillar (ASD, DAI, EPD, ESD, HASS, ISTD, SMT). `query` is
        "prof" and the name or pillar. May return a link to SUTD's own page instead of details.
        For a pillar's main office, use search_places."""
        return dialog.professor_text(query)

    @tool
    def find_services(kind: str, query: str = "") -> str:
        """List places to eat (kind="food") or print (kind="printing"). `query` can narrow food
        by dish, outlet or "halal"."""
        if kind not in ("food", "printing"):
            return "Unknown kind. Use food or printing."
        return dialog.service_text(kind, query)

    @tool
    def get_bus_times(service: str = "") -> str:
        """Live bus times and headings at the stops beside SUTD, for one service or all."""
        return dialog.bus_text(service)

    @tool
    def get_rain_forecast() -> str:
        """The official rain forecast for the next two hours around SUTD."""
        return dialog.rain_text()

    return [
        search_places,
        find_nearby,
        find_professor,
        find_services,
        get_bus_times,
        get_rain_forecast,
    ]


def _says(text: str, phrase: str) -> bool:
    """Whole words only: "Think Tank 20" does not say "Think Tank 2"."""
    return re.search(rf"(?<![\w.]){re.escape(phrase)}(?!\w|[.-]\d)", text, re.I) is not None


def unsupported(answer: str, evidence: str, places: list[Place]) -> list[str]:
    """Details in the answer that appear nowhere in the evidence."""
    known, said = evidence.lower(), LIST_MARKER.sub("", answer.lower())
    links = {link.rstrip(".,)") for link in LINK.findall(said)}
    problems = [link for link in links if link not in known]
    numbers = set(NUMBER.findall(LINK.sub(" ", said))) - set(NUMBER.findall(known))
    problems += sorted(numbers)
    for place in places:
        # Codes are numbers, so they are already checked above.
        if _says(answer, place.name) and not _says(evidence, place.name):
            problems.append(place.name)
    return list(dict.fromkeys(problems))


class CampusAgent:
    def __init__(self, model: BaseChatModel, dialog: Dialog, search: CampusSearch):
        self._places = search.places
        numbered = ("Think Tank", "Cohort Classroom")  # no need to list Think Tank 1 to 29
        names = dict.fromkeys(p.name for p in search.places if p.type not in numbered)
        self._system = SystemMessage(SYSTEM.format(names="; ".join(names)))
        tools = make_tools(dialog, search)
        self._model = model.bind_tools(tools)
        graph = StateGraph(State)
        graph.add_node("agent", self._think)
        graph.add_node("tools", ToolNode(tools))
        graph.add_node("check", self._check)
        graph.add_edge(START, "agent")
        graph.add_conditional_edges("agent", self._after_agent, ["tools", "check"])
        graph.add_edge("tools", "agent")
        graph.add_conditional_edges("check", self._after_check, ["agent", END])
        self.graph = graph.compile()

    def _think(self, state: State) -> dict:
        reply = self._model.invoke([self._system, *state["messages"]])
        usage = reply.usage_metadata or {}
        # Every call costs tokens, even if its answer is rejected later.
        read, wrote = usage.get("input_tokens", 0), usage.get("output_tokens", 0)
        log.info("LLM call: %d tokens in, %d out", read, wrote)
        return {"messages": [reply]}

    @staticmethod
    def _after_agent(state: State) -> str:
        if not state["messages"][-1].tool_calls:
            return "check"
        rounds = sum(1 for m in state["messages"] if isinstance(m, AIMessage) and m.tool_calls)
        if rounds > MAX_TOOL_ROUNDS:
            raise AgentError("Too many tool calls")
        return "tools"

    def _check(self, state: State) -> dict:
        text = state["messages"][-1].text.strip()
        if not text:
            raise AgentError("Empty answer")
        # HumanMessage: the question itself, so "there is no room 2.999" is allowed.
        seen = [m.text for m in state["messages"] if isinstance(m, ToolMessage)]
        if not seen and not state["retries"]:
            return {"problems": ["no tool used"], "retries": 1, "messages": [HumanMessage(NUDGE)]}
        seen += [state["messages"][0].text, state["background"]]
        problems = unsupported(text, "\n".join(seen), self._places)
        if not problems:
            return {"problems": []}
        if state["retries"] >= MAX_RETRIES:
            raise AgentError(f"Unsupported details: {problems}")
        return {
            "problems": problems,
            "retries": MAX_RETRIES,
            "messages": [HumanMessage(RETRY.format(problems=", ".join(problems)))],
        }

    @staticmethod
    def _after_check(state: State) -> str:
        return "agent" if state["problems"] else END

    def answer(self, question: str, background: str = "") -> AgentAnswer:
        content = f"{background}\n\nQuestion: {question}" if background else question
        try:
            state = self.graph.invoke(
                {
                    "messages": [HumanMessage(content)],
                    "background": background,
                    "problems": [],
                    "retries": 0,
                }
            )
        except AgentError:
            raise
        except Exception as error:  # any provider's network, quota or format error
            raise AgentError(type(error).__name__) from error
        text = state["messages"][-1].text.strip()
        used = [m.name for m in state["messages"] if isinstance(m, ToolMessage)]
        # Don't rely on the LLM for warnings that must always be there.
        sample = any(
            "Sample data" in m.text for m in state["messages"] if isinstance(m, ToolMessage)
        )
        if sample and "sample data" not in text.lower():
            text = f"Sample data: these people are invented.\n\n{text}"
        if "halal" in text.lower() and "certif" not in text.lower():
            text += "\n\nI can't confirm halal certification. Please ask the outlet."
        # Without a tool, a word like "hostel" is just a word, not a place SAM looked up.
        places = tuple(p for p in self._places if used and _says(text, p.code))
        return AgentAnswer(text, places, tuple(used))


def load_model(name: str, **extra) -> BaseChatModel:
    """`name` is "provider:model", such as "anthropic:claude-haiku-5-5"."""
    # One more try if the LLM is busy. Google's setting counts the first try as well.
    tries = 2 if name.startswith("google_genai:") else 1
    options = {"max_tokens": 2000, "timeout": 20, "max_retries": tries, **extra}
    if name.startswith("anthropic:"):
        options["output_config"] = {"effort": "low"}  # short lookups need little thinking
    return init_chat_model(name, **options)
