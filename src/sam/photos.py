"""Photos of places. Each one is listed in data/photos.json with what it shows and who took it.

To add one, put the file in data/photos and add a line to photos.json. "places" are room codes or
names, for a photo of that very place. "buildings" are for every other place in that building.
"""

import json
import re
from dataclasses import dataclass
from pathlib import Path

DATA = Path(__file__).resolve().parents[2] / "data"
BUILDING = re.compile(r"\bBuilding (\d+)\b")


@dataclass(frozen=True)
class Photo:
    file: str
    shows: str
    year: int
    places: tuple[str, ...] = ()
    buildings: tuple[str, ...] = ()
    by: str = ""  # who to credit, if the licence asks for it
    license: str = ""
    source: str = ""

    @property
    def path(self) -> Path:
        return DATA / "photos" / self.file


class Photos:
    def __init__(self, path: Path = DATA / "photos.json"):
        rows = json.loads(path.read_text(encoding="utf-8"))
        self.all = [
            Photo(**{**r, "places": tuple(r["places"]), "buildings": tuple(r["buildings"])})
            for r in rows
        ]
        self._by_place = {name.lower(): p for p in self.all for name in p.places}
        self._by_building = {number: p for p in self.all for number in p.buildings}

    def find(self, address: str, *names: str) -> tuple[Photo, bool] | None:
        """The photo, and whether it shows the place itself or only its building."""
        for name in names:
            if name.lower() in self._by_place:
                return self._by_place[name.lower()], True
        building = BUILDING.search(address)
        photo = self._by_building.get(building[1]) if building else None
        return (photo, False) if photo else None
