"""Understands "nearest think tank to TT1": which place to look around, and what to look for.

Both halves have to be clear. If only the first is, the caller can still list everything close by.
"""

import re
from collections import Counter
from dataclasses import dataclass

from sam.directory import Place
from sam.search import SERVICES, CampusSearch, Kind, tokenize
from sam.services import ServiceSearch

MAX_STARTS = 8  # "the auditorium" can be two places, but "think tank" is no place to start from

NEAREST = r"\b(?:nearest|closest)\b"
IM = r"(?:im|i am|were|we are|my \w+ is)"
# Tried in this order. Apostrophes are removed first, so "I'm" is "im".
SPLITS = [
    re.compile(pattern, re.I)
    for pattern in (
        # "what's near TT1", "which think tank is closest to TT1"
        r"(?P<kind>.*?)\b(?:near|nearby|close by|(?:nearest|closest|close|next) to|around|beside)"
        r"\s+(?P<start>.+)",
        # "nearest think tank to TT1"
        rf"{NEAREST}\s+(?P<kind>.+?)\s+(?:to|from)\s+(?P<start>.+)",
        # "nearest think tank, I'm at TT1"
        rf"{NEAREST}\s+(?P<kind>.+?)[,;.]*\s+(?:(?:if|when|since|and|as)\s+)?{IM}\s+"
        r"(?:(?:at|in|outside)\s+)?(?P<start>.+)",
        # "I'm at TT1, where is the nearest think tank"
        r"\b(?:at|in|from|outside)\s+(?P<start>.+?)[,;.]*\s+(?:(?:and|so|but|where|wheres|what|"
        rf"whats|which|show|find|give|tell|is|are|me|the|i|need|want)\s+)*{NEAREST}\s+(?P<kind>.+)",
        # "I'm at TT1, any think tanks close by"
        r"\b(?:at|in|from|outside)\s+(?P<start>.+?)(?:[,;]|\.\s)\s*(?P<kind>.+?)\s+"
        r"(?:near|nearby|close|close by|around)(?: me| here)?$",
        # "TT1 nearest think tank"
        rf"^(?P<start>.+?)[,:;]*\s+{NEAREST}\s+(?P<kind>.+)",
    )
]
IT = re.compile(r"(?:it|that|this|there|(?:that|this|the) (?:room|place))", re.I)
STATION = re.compile(r"(?:the )?(?:upper changi )?(?:mrt|train station|station)(?: station)?", re.I)
BUILDING = re.compile(r"(?:the )?(?:building|block|bldg|blk) ?(\d+)", re.I)

FILLER = set("nearest closest near nearby any some another other else available also".split())
ANYTHING = set("anything something everything room place location spot thing stuff".split())
OTHER_NAMES = {"classroom": "Cohort Classroom", "class": "Cohort Classroom"}
FOOD, BUS_STOP, STATION_KIND, LIFT = "Food", "Bus stop", "MRT station", "Lift"


@dataclass(frozen=True)
class Start:
    name: str
    where: str
    lat: float
    lng: float
    building: str | None = None
    floors: tuple[int, ...] = ()  # empty: unknown, so floors don't count
    place: Place | None = None

    @classmethod
    def at(cls, place: Place) -> "Start":
        return cls(
            place.label, place.where, place.lat, place.lng, place.building, place.floors, place
        )


@dataclass(frozen=True)
class Wanted:
    kind: str = ""  # a type of place, one of the four above, or empty for anything
    places: tuple[Place, ...] = ()  # what to choose from, unless it is one of the four above


@dataclass(frozen=True)
class Question:
    starts: tuple[Start, ...]  # several if the name fits more than one place
    asked: str  # the user's words for what they want
    wanted: Wanted | None  # None if SAM doesn't know what that is


class Around:
    def __init__(self, search: CampusSearch, services: ServiceSearch, station: Start):
        self._search, self._services, self._station = search, services, station
        self._types = Counter(p.type for p in search.places)

    def read(self, message: str, last: Place | None = None) -> Question | None:
        """None if the message doesn't name a place to look around."""
        text = re.sub(r"['’`]", "", message).strip(" ?!.\n")
        half = None
        for pattern in SPLITS:
            if not (found := pattern.search(text)):
                continue
            starts = self.starts(found["start"], last)
            if not starts:
                continue
            words = self._words(found["kind"])
            if set(words) & {*SERVICES["printing"], *SERVICES["cash"]}:
                return None  # there are only a few, so the normal answer lists them all
            question = Question(starts, " ".join(words), self.wanted(found["kind"]))
            if question.wanted:
                return question
            half = half or question
        return half

    def starts(self, text: str, last: Place | None = None) -> tuple[Start, ...]:
        text = text.strip(" ?!.,;")
        if IT.fullmatch(text):
            return (Start.at(last),) if last else ()
        if STATION.fullmatch(text):
            return (self._station,)
        if number := BUILDING.fullmatch(text):
            return self._whole_building(number[1])
        if (whole := self._search.whole_building(text)) and whole[1] is None:
            return self._whole_building(whole[0].number)  # "the sports centre"
        result = self._search.search(text)
        if result.kind is Kind.FOUND:
            return (Start.at(result.places[0]),)
        if result.kind is Kind.CHOICES and len(result.places) <= MAX_STARTS:
            return tuple(map(Start.at, result.places))
        outlets = [s for s in self._services.mentioned(text) if s.lat is not None]
        if len(outlets) != 1:
            return ()
        outlet = outlets[0]
        spot = re.search(r"Building (\d+), Level (\d+)", outlet.location)
        building, floors = (spot[1], (int(spot[2]),)) if spot else (None, ())
        return (Start(outlet.name, outlet.location, outlet.lat, outlet.lng, building, floors),)

    def _whole_building(self, number: str) -> tuple[Start, ...]:
        """The middle of its places, since a building has no position of its own."""
        inside = [p for p in self._search.places if p.building == number]
        if not inside:
            return ()
        lat, lng = (sum(getattr(p, x) for p in inside) / len(inside) for x in ("lat", "lng"))
        return (Start(f"Building {number}", f"Building {number}", lat, lng, number),)

    @staticmethod
    def _words(text: str) -> list[str]:
        return [w for w in tokenize(text) if w not in FILLER]

    def wanted(self, text: str) -> Wanted | None:
        words = self._words(text)
        if set(words) <= ANYTHING:
            return Wanted("", tuple(self._search.places))
        if set(words) <= {"lift", "lobby", "elevator"}:
            return Wanted(LIFT)
        if set(words) <= {"mrt", "train", "station"}:
            return Wanted(STATION_KIND)
        if words in (["bus"], ["bus", "stop"]):
            return Wanted(BUS_STOP)
        if set(words) & set(SERVICES["food"]):
            return Wanted(FOOD)
        short = [w for w in words if w != "room"]
        for tried in (words, short):
            name = OTHER_NAMES.get(" ".join(tried))
            kind = name or next((t for t in self._types if tokenize(t) == tried), None)
            if kind:
                return Wanted(kind, tuple(p for p in self._search.places if p.type == kind))
        # Also "gym", "capstone room" or "dance studio", which aren't types.
        for tried in (short, words):
            result = self._search.search(" ".join(tried))
            if result.kind in (Kind.FOUND, Kind.CHOICES):
                return Wanted(" ".join(tried), result.places)
        return None
