"""Writes data/README.md: every place SAM knows, and which ones have their own photo.

    uv run python scripts/list_places.py

Run it after changing anything in data/. A test fails if the page is out of date.
"""

import re
from collections import defaultdict
from pathlib import Path

from sam.campus import load_buildings
from sam.directory import Place, load_places
from sam.photos import Photos
from sam.services import load_bus_stops, load_services
from sam.trains import TrainTimes

README = Path(__file__).resolve().parents[1] / "data" / "README.md"
TITLES = {
    "0": "Design AI Fab Lab",
    "51": "Block 51",
    "53": "Block 53",
    "55": "Block 55",
    "57": "Block 57",
    "59": "Block 59",
    "61": "Block 61, the Sports and Recreation Centre",
    "Off campus": "Off campus",
}
HOSTELS = range(51, 60)  # residents' rooms, so nobody should go looking for the gaps


def photo_count(photos: Photos, address: str, *names: str) -> str:
    found, exact = photos.find(address, *names)
    if exact:
        return str(len(found))
    return "Building only" if found else "None"


def table(headings: list[str], rows: list[list[str]]) -> list[str]:
    lines = [headings, ["---"] * len(headings), *rows]
    return [f"| {' | '.join(line)} |" for line in lines] + [""]


def floor_title(place: Place) -> str:
    alone = place.note and "Level" not in place.note
    return "Outdoors or on its own" if alone else f"Level {place.floor}"


def missing_numbers(places: list[Place]) -> list[list[str]]:
    """Room numbers skipped between 01 and the highest one SAM knows, on each level."""
    seen = defaultdict(set)
    for code in (code for p in places for code in (*p.codes, *p.extra_codes)):
        if number := re.match(r"(\d+)\.(\d)(\d\d)", code):
            seen[int(number[1]), number[2]].add(int(number[3]))
    rows = []
    for (building, level), numbers in sorted(seen.items()):
        if building in HOSTELS:
            continue
        runs = []
        for n in (n for n in range(1, max(numbers)) if n not in numbers):
            if runs and runs[-1][-1] == n - 1:
                runs[-1].append(n)
            else:
                runs.append([n])
        codes = [[f"{building}.{level}{n:02}" for n in run] for run in runs]
        if codes:
            text = [f"{c[0]} to {c[-1]}" if len(c) > 2 else ", ".join(c) for c in codes]
            rows.append([str(building), level, ", ".join(text)])
    return rows


def without_photo(places: list[Place], photos: Photos) -> list[list[str]]:
    rows = defaultdict(list)
    for p in sorted(places, key=lambda p: (p.building.zfill(3), p.floor, p.code)):
        if not photos.find(p.where, *p.codes, p.name)[1]:
            rows[p.building, floor_title(p)].append(p.label)
    return [[building, floor, "; ".join(names)] for (building, floor), names in rows.items()]


def credits(photos: Photos) -> list[list[str]]:
    rows = []
    for photo in photos.all:
        if photo.source:
            who = f"[{photo.by}]({photo.source}), {photo.license}"
        elif photo.by:
            who = "Not known. Found online"
        else:
            continue
        rows.append([photo.file, photo.shows, str(photo.year or ""), who])
    return rows


def build() -> str:
    places, photos = load_places(), Photos()
    own = sum(photos.find(p.where, *p.codes, p.name)[1] for p in places)
    lines = [
        "# Places SAM knows",
        "",
        "Written by `scripts/list_places.py` from the files in this folder, so please don't edit "
        "it by hand. The [main README](../README.md#data) says where each record came from.",
        "",
        f"SAM knows {len(places)} rooms and places, plus the food outlets, bus stops and MRT "
        f"station at the end. {own} of the {len(places)} have a photo of their own. "
        '"Building only" means SAM shows a photo of the building and says it isn\'t the exact '
        "spot.",
        "",
        "## Floors in each building",
        "",
        *table(["Building", "Floors"], [[b.name, b.height] for b in load_buildings()]),
        "There is no Building 4. It isn't clear whether one is planned, or whether the number was "
        "skipped on purpose.",
        "",
        "**Reading a room code:** 2.410 is Building 2, Level 4, room 10.",
        "",
        "**Several room codes:** a place with doors on more than one level, or several rooms with "
        "one name, is one entry. It is listed under its lowest level.",
        "",
        "**Building 3, Levels 4 to 7:** these come from the directory board at Lift Lobby J, which "
        "gives no room numbers. Until someone can check them, they have a photo of the building "
        "and a rough position on the map.",
        "",
    ]
    by_building = defaultdict(lambda: defaultdict(list))
    for place in sorted(places, key=lambda p: (bool(p.note), p.floor, not p.has_room_code, p.code)):
        by_building[place.building][floor_title(place)].append(place)
    for number in sorted(by_building, key=lambda n: (not n.isdigit() or n == "0", n.zfill(3))):
        lines += [f"## {TITLES.get(number, f'Building {number}')}", ""]
        for title, found in by_building[number].items():
            rows = [
                [
                    ", ".join(p.codes) if p.has_room_code else "",
                    p.name,
                    p.type,
                    photo_count(photos, p.where, *p.codes, p.name),
                ]
                for p in found
            ]
            lines += [f"### {title}", "", *table(["Room", "Name", "Type", "Photos"], rows)]
    lines += ["## Food and printing", ""]
    rows = [[s.name, s.location, photo_count(photos, s.location, s.name)] for s in load_services()]
    lines += table(["Name", "Where", "Photos"], rows)
    lines += ["## Bus stops and MRT", ""]
    rows = [
        [s.name, f"{s.road}, bus stop {s.code}", photo_count(photos, s.road, s.name)]
        for s in load_bus_stops()
    ]
    trains = TrainTimes()
    station = "Upper Changi MRT"
    rows.append([station, trains.address, photo_count(photos, trains.address, station)])
    lines += table(["Name", "Where", "Photos"], rows)
    lines += [
        "## Room numbers not seen yet",
        "",
        "Room numbers on a level normally run on from 01, so these gaps may be rooms that aren't "
        "in the records. Some could be stores, plant rooms or toilets, or numbers that were never "
        "used. Rooms after the last known number can't be spotted this way, and the hostels are "
        "left out because most rooms there are people's homes.",
        "",
        *table(["Building", "Level", "Numbers"], missing_numbers(places)),
        "## Places without their own photo",
        "",
        *table(["Building", "Level", "Places"], without_photo(places, photos)),
        "## Photo credits",
        "",
        "The author took every photo except these. The campus map was drawn by "
        "`scripts/draw_map.py`, after the directory board on campus.",
        "",
        *table(["File", "Shows", "Year", "By"], credits(photos)),
    ]
    return "\n".join(lines).rstrip() + "\n"


if __name__ == "__main__":
    README.write_text(build(), encoding="utf-8", newline="\n")
    print(f"Wrote {README}")
