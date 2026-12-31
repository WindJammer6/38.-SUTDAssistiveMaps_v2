"""Loads the campus directory (modSUTD's venues.json) into Place records."""

import json
import re
from collections.abc import Iterable
from dataclasses import dataclass, replace
from fnmatch import fnmatchcase
from pathlib import Path

DATA = Path(__file__).resolve().parents[2] / "data"
DATA_FILE = DATA / "modsutd" / "venues.json"
HOSTEL_FILE = DATA / "hostel_blocks.json"
# Not in modSUTD, so taken from OpenStreetMap, door signs and SUTD's directory boards.
SPORTS_FILE = DATA / "sports_and_music.json"
MORE_FILE = DATA / "more_places.json"
SIGNS_FILE = DATA / "sign_names.json"  # other names, as written on the doors
FIXES_FILE = DATA / "room_fixes.json"  # records to remove, correct or combine into one
DESCRIPTIONS_FILE = DATA / "descriptions.json"  # what each place is for
QUESTIONS_FILE = DATA / "common_questions.json"  # "where are the toilets", "taxi stand"

ROOM_CODE = re.compile(r"(?<![\d.])\d{1,2}\.\d{3}[a-z]?(?:[.-]\d{1,2})?(?![\da-z])", re.I)


def join(items: Iterable) -> str:
    """ "1, 2 and 3"."""
    *most, last = map(str, items)
    return f"{', '.join(most)} and {last}" if most else last


@dataclass(frozen=True)
class KnownAnswer:
    """For things that aren't rooms: the toilets, or the climbing wall inside a sports hall."""

    asks: tuple[str, ...]
    answer: str
    place: str | None = None  # the code of the place it is in, if SAM knows it
    whole: bool = False  # a joke, so only if nothing else is asked: not "food with my girlfriend"


def load_answers(path: Path = QUESTIONS_FILE) -> list[KnownAnswer]:
    rows = json.loads(path.read_text(encoding="utf-8"))
    return [KnownAnswer(**{**row, "asks": tuple(row["asks"])}) for row in rows]


@dataclass(frozen=True)
class Place:
    code: str  # room code, or the name for places without one (e.g. "Library")
    name: str
    building: str
    floor: int
    type: str
    lat: float
    lng: float
    approximate: bool  # the coordinates are only building-level
    lift_lobby: str | None
    alt_names: tuple[str, ...]
    extra_codes: tuple[str, ...]  # codes that appear only in the map label
    note: str | None = None  # where it is, if a building and level would mislead
    more_codes: tuple[str, ...] = ()  # its other rooms, such as the upper door of an auditorium
    more_floors: tuple[int, ...] = ()  # and the other levels it is on
    also_in: tuple[str, ...] = ()  # the other building, if it is between two
    about: str = ""  # what it is for
    group: str = ""  # the similar places it is one of, such as "Think tanks"

    @property
    def codes(self) -> tuple[str, ...]:
        return (self.code, *self.more_codes)

    @property
    def buildings(self) -> tuple[str, ...]:
        return (self.building, *self.also_in)

    @property
    def floors(self) -> tuple[int, ...]:
        return (self.floor, *self.more_floors)

    @property
    def has_room_code(self) -> bool:
        return ROOM_CODE.fullmatch(self.code) is not None

    @property
    def where(self) -> str:
        return self.note or f"Building {self.building}, {self.levels}"

    @property
    def levels(self) -> str:
        if not self.more_floors:
            return f"Level {self.floor}"
        if len(self.floors) > 2 and max(self.floors) - self.floor == len(self.floors) - 1:
            return f"Levels {self.floor} to {max(self.floors)}"
        return f"Levels {join(self.floors)}"

    @property
    def description(self) -> str:
        """`about`, unless it only says that nothing was found. That is for the LLM."""
        return "" if self.about.startswith("Nothing found") else self.about

    @property
    def label(self) -> str:
        return f"{self.name} ({', '.join(self.codes)})" if self.has_room_code else self.name

    def floors_from(self, floors: tuple[int, ...]) -> int:
        """Floors up (or down, if negative) from the closest of these."""
        return min((mine - floor for mine in self.floors for floor in floors), key=abs)


def combine(first: Place, others: list[Place], codes: list[str]) -> Place:
    """One record for a place with several doors, perhaps on several levels."""
    places = [first, *others]
    lifts = dict.fromkeys(p.lift_lobby for p in places if p.lift_lobby)
    return replace(
        first,
        lift_lobby=join(lifts) if lifts else None,
        alt_names=tuple(dict.fromkeys(name for p in places for name in p.alt_names)),
        extra_codes=tuple(dict.fromkeys(code for p in places for code in p.extra_codes)),
        more_codes=tuple(codes[1:]),
        more_floors=tuple(sorted({p.floor for p in others} - {first.floor})),
    )


def describes(row: dict, place: Place) -> bool:
    """Similar places share a description, so it can name them as "Think Tank *"."""
    return any(fnmatchcase(n, wanted) for wanted in row["places"] for n in (place.code, place.name))


def load_places(path: Path = DATA_FILE, hostel_path: Path = HOSTEL_FILE) -> list[Place]:
    rows = json.loads(path.read_text(encoding="utf-8"))
    fixes = json.loads(FIXES_FILE.read_text(encoding="utf-8"))
    # "Hostel" and "Antique House" are in the list to remove because we have one record per
    # building instead.
    rows = [row for row in rows if row["code"] not in fixes["remove"]]
    for extra in (hostel_path, SPORTS_FILE, MORE_FILE):
        rows += json.loads(extra.read_text(encoding="utf-8"))
    rows = [{**row, "code": fixes["recode"].get(row["code"], row["code"])} for row in rows]
    known_codes = {row["code"].lower() for row in rows}
    signs = json.loads(SIGNS_FILE.read_text(encoding="utf-8"))
    inside = {}  # "climbing wall" also finds the hall it is in
    for known in load_answers():
        inside.setdefault(known.place, []).extend(known.asks)
    places = []
    for row in rows:
        map_codes = ROOM_CODE.findall(row.get("mapName", ""))
        places.append(
            Place(
                code=row["code"],
                name=fixes["rename"].get(row["code"], row["name"]),
                building=str(row["building"]),
                floor=int(row["floor"]),
                type=fixes["retype"].get(row["code"], row["type"]),
                lat=float(row["lat"]),
                lng=float(row["lng"]),
                approximate=bool(row.get("coordApprox", False)),
                lift_lobby=row.get("liftLobby"),
                alt_names=(
                    *row.get("altNames", ()),
                    *signs.get(row["code"], ()),
                    *inside.get(row["code"], ()),
                ),
                extra_codes=tuple(c for c in map_codes if c.lower() not in known_codes),
                note=row.get("note"),
                also_in=tuple(row.get("alsoIn", ())),
            )
        )
    known = {p.code: p for p in places}
    if len({code.lower() for code in known}) != len(places):
        raise ValueError(f"Duplicate place codes in {path}")
    for codes in fixes["combine"]:
        first, others = known[codes[0]], [known.pop(c) for c in codes[1:] if c in known]
        known[first.code] = combine(first, others, codes)
    descriptions = json.loads(DESCRIPTIONS_FILE.read_text(encoding="utf-8"))
    places = []
    for place in known.values():
        row = next((row for row in descriptions if describes(row, place)), {})
        about, group = row.get("about", ""), row.get("group", "")
        places.append(replace(place, about=about, group=group))
    return places
