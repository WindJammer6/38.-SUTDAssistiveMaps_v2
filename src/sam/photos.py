"""Photos of places. Each one is listed in data/photos.json with what it shows and who took it.

To add one, put the file in data/photos and add a line to photos.json. "places" are room codes or
names, for a photo of that very place. "buildings" are for every other place in that building. A
place can have several photos, and they are shown in the order of the file.
"""

import json
import re
from collections import defaultdict
from dataclasses import dataclass
from pathlib import Path

DATA = Path(__file__).resolve().parents[2] / "data"
BUILDING = re.compile(r"\bBuilding (\d+)\b")
MAX_PHOTOS = 4  # in one reply


@dataclass(frozen=True)
class Photo:
    file: str
    shows: str
    year: int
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
        for name in names:
            if photos := self._by_place.get(name.lower()):
                return photos[:MAX_PHOTOS], True
        building = BUILDING.search(address)
        return self._by_building.get(building[1], [])[:1] if building else [], False

    def album(self, name: str) -> list[Photo]:
        return [p for p in self.all if name in p.albums]
