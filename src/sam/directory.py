"""Loads the campus directory (modSUTD's venues.json) into Place records."""

import json
import re
from dataclasses import dataclass
from pathlib import Path

DATA = Path(__file__).resolve().parents[2] / "data"
DATA_FILE = DATA / "modsutd" / "venues.json"
HOSTEL_FILE = DATA / "hostel_blocks.json"
# Not in modSUTD, so taken from OpenStreetMap, door signs and SUTD's directory boards.
SPORTS_FILE = DATA / "sports_and_music.json"
MORE_FILE = DATA / "more_places.json"
SIGNS_FILE = DATA / "sign_names.json"  # other names, as written on the doors

ROOM_CODE = re.compile(r"(?<![\d.])\d{1,2}\.\d{3}[a-z]?(?:[.-]\d{1,2})?(?![\da-z])", re.I)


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
    capacity: int | None
    alt_names: tuple[str, ...]
    extra_codes: tuple[str, ...]  # codes that appear only in the map label
    note: str | None = None  # where it is, if a building and level would mislead

    @property
    def has_room_code(self) -> bool:
        return ROOM_CODE.fullmatch(self.code) is not None

    @property
    def where(self) -> str:
        return self.note or f"Building {self.building}, Level {self.floor}"

    @property
    def label(self) -> str:
        return f"{self.name} ({self.code})" if self.has_room_code else self.name


def load_places(path: Path = DATA_FILE, hostel_path: Path = HOSTEL_FILE) -> list[Place]:
    rows = json.loads(path.read_text(encoding="utf-8"))
    # modSUTD has one record for all the hostel blocks, and one for the antique buildings, in the
    # wrong place. We have a record of each instead.
    rows = [row for row in rows if row["code"] not in ("Hostel", "Antique House")]
    for extra in (hostel_path, SPORTS_FILE, MORE_FILE):
        rows += json.loads(extra.read_text(encoding="utf-8"))
    known_codes = {row["code"].lower() for row in rows}
    signs = json.loads(SIGNS_FILE.read_text(encoding="utf-8"))
    places = []
    for row in rows:
        map_codes = ROOM_CODE.findall(row.get("mapName", ""))
        places.append(
            Place(
                code=row["code"],
                name=row["name"],
                building=str(row["building"]),
                floor=int(row["floor"]),
                type=row["type"],
                lat=float(row["lat"]),
                lng=float(row["lng"]),
                approximate=bool(row.get("coordApprox", False)),
                lift_lobby=row.get("liftLobby"),
                capacity=row.get("capacity"),
                alt_names=(*row.get("altNames", ()), *signs.get(row["code"], ())),
                extra_codes=tuple(c for c in map_codes if c.lower() not in known_codes),
                note=row.get("note"),
            )
        )
    if len({p.code.lower() for p in places}) != len(places):
        raise ValueError(f"Duplicate place codes in {path}")
    return places
