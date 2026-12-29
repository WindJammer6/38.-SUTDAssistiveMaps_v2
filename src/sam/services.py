"""Food, printing and cash machine records, and the bus stops around campus."""

import json
from dataclasses import dataclass
from datetime import date
from pathlib import Path

from sam.search import FILLER, SERVICES, tokenize

DATA = Path(__file__).resolve().parents[2] / "data"

# Words that ask for food, printing or cash in general rather than for one outlet.
GENERIC = {word for words in SERVICES.values() for word in words} - {"canteen", "cafe", "coffee"}
# Too vague to pick an outlet when nobody mentioned food.
VAGUE = GENERIC | {"library", "building", "level", "court", "option", "own", "paradise", "facing"}


@dataclass(frozen=True)
class Service:
    kind: str
    name: str
    location: str
    about: str
    hours: str | None
    keywords: tuple[str, ...]
    source: str | None  # None: its page can't be opened, so there is no link to give
    checked_on: str
    confirmed: bool  # False: we could not read the source page ourselves
    lat: float | None = None
    lng: float | None = None
    approximate: bool = False  # the position is a neighbour's
    details: str = ""  # what else is there. Lists leave it out, and the stalls
    stalls: tuple[str, ...] = ()
    hours_from: str = ""  # where the hours are from, for data/README.md

    @property
    def hours_vary(self) -> bool:
        return bool(self.hours) and not self.hours.startswith("24 hours")

    @property
    def stall_list(self) -> str:
        return "\n".join(["Stalls:", *(f"• {stall}" for stall in self.stalls)])


@dataclass(frozen=True)
class BusStop:
    code: str
    name: str
    road: str
    lat: float
    lng: float
    services: dict[str, str]  # service number -> where it goes from this side of the road


def load_services(path: Path = DATA / "services.json") -> list[Service]:
    rows = json.loads(path.read_text(encoding="utf-8"))
    services = [
        Service(**{k: tuple(v) if isinstance(v, list) else v for k, v in row.items()})
        for row in rows
    ]
    for service in services:
        date.fromisoformat(service.checked_on)
        sourced = (service.source or "").startswith("https://")
        if service.kind not in SERVICES or (service.confirmed and not sourced):
            raise ValueError(f"{service.name} needs a known kind and a source link")
    return services


def load_bus_stops(path: Path = DATA / "bus_stops.json") -> list[BusStop]:
    rows = json.loads(path.read_text(encoding="utf-8"))["stops"]
    return [BusStop(**row) for row in rows]


class ServiceSearch:
    def __init__(self, services: list[Service]):
        self.services = services
        self._names = {s: set(tokenize(s.name)) for s in services}
        self._words = {
            s: self._names[s] | set(tokenize(" ".join((s.about, *s.keywords)))) for s in services
        }

    def of_kind(self, kind: str, query: str) -> list[Service]:
        """Everything of one kind, narrowed if the query names a dish or an outlet."""
        kinds = {kind}
        if kind == "printing" and set(tokenize(query)) & set(SERVICES["cash"]):
            kinds.add("cash")  # /printing asks for both
        everything = [s for s in self.services if s.kind in kinds]
        wanted = set(tokenize(query)) - GENERIC - FILLER
        return [s for s in everything if wanted & self._words[s]] or everything

    def mentioned(self, query: str) -> list[Service]:
        """Food outlets a query points to without saying "food": "luckin", "halal"."""
        words = set(tokenize(query)) - VAGUE
        food = [s for s in self.services if s.kind == "food"]
        return [s for s in food if words and words <= self._words[s]]
