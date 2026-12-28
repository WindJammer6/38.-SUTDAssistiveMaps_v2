"""Photos of places. Each one is listed in data/photos.json with what it shows and, if it isn't the
author's own, who took it. data/README.md has the credits.

To add one, put the file in data/photos and add a line to photos.json. "places" are room codes or
names, for a photo of that very place. "buildings" are for every other place in that building. A
place can have several photos, and they are shown in the order of its rooms, then of the file.
"""

import json
import re
from collections import defaultdict
from dataclasses import dataclass
from pathlib import Path

DATA = Path(__file__).resolve().parents[2] / "data"
BUILDING = re.compile(r"\bBuildings? (\d+)\b")
MAX_PHOTOS = 5  # in one reply


@dataclass(frozen=True)
class Photo:
    file: str
    shows: str
    year: int | None  # None: not known
    places: tuple[str, ...] = ()
    buildings: tuple[str, ...] = ()
    albums: tuple[str, ...] = ()  # "about" is for the /about command
    by: str = ""  # who to credit, if the licence asks for it
    license: str = ""
    source: str = ""

    @property
    def path(self) -> Path:
        return DATA / "photos" / self.file


class Photos:
    def __init__(self, path: Path = DATA / "photos.json"):
        self.all = []
        self._by_place = defaultdict(list)
        self._by_building = defaultdict(list)
        for row in json.loads(path.read_text(encoding="utf-8")):
            photo = Photo(**{k: tuple(v) if isinstance(v, list) else v for k, v in row.items()})
            self.all.append(photo)
            for name in photo.places:
                self._by_place[name.lower()].append(photo)
            for number in photo.buildings:
                self._by_building[number].append(photo)

    def find(self, address: str, *names: str) -> tuple[list[Photo], bool]:
        """The photos, and whether they show the place itself or only its building."""
        photos = [p for name in names for p in self._by_place.get(name.lower(), ())]
        if photos:
            return list(dict.fromkeys(photos))[:MAX_PHOTOS], True
        building = BUILDING.search(address)
        return self._by_building.get(building[1], [])[:1] if building else [], False

    def album(self, name: str) -> list[Photo]:
        return [p for p in self.all if name in p.albums]
