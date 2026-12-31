"""Writes data/README.md: every place SAM knows, and which ones have their own photo. Also
fills in the table of missing room numbers in the main README.

    uv run python scripts/list_places.py

Run it after changing anything in data/. A test fails if the page is out of date.
"""

import json
import re
from collections import defaultdict
from pathlib import Path

from sam.campus import load_buildings, load_whole_buildings
from sam.directory import (
    DESCRIPTIONS_FILE,
    ROOM_CODE,
    Place,
    describes,
    load_answers,
    load_places,
)
from sam.photos import Photos
from sam.services import load_bus_stops, load_services

README = Path(__file__).resolve().parents[1] / "data" / "README.md"
MAIN_README = README.parents[1] / "README.md"
START, END = "<!-- missing-rooms:start -->", "<!-- missing-rooms:end -->"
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


def anchor(heading: str) -> str:
    """The link GitHub gives a heading: "Things that aren't rooms" is things-that-arent-rooms."""
    if name := re.search(r'<a name="(.+)">', heading):
        return name[1]
    return re.sub(r"[^\w\- ]", "", heading.lower()).replace(" ", "-")


def with_contents(lines: list[str]) -> list[str]:
    """The page, with links to its sections before the first one."""
    headings = [line.removeprefix("## ") for line in lines if line.startswith("## ")]
    links = [f"+ [{re.sub(' <a .*', '', h)}](#{anchor(h)})" for h in headings]
    first = lines.index(f"## {headings[0]}")
    return [*lines[:first], "## Table of Contents", *links, "", *lines[first:]]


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


def with_missing_numbers(page: str) -> str:
    """The main README, with its table of missing room numbers filled in."""
    before, rest = page.split(START)
    rows = table(["Building", "Level", "Numbers"], missing_numbers(load_places()))
    return "\n".join([before + START, *rows[:-1], END + rest.split(END)[1]])


def without_photo(places: list[Place], photos: Photos) -> list[list[str]]:
    rows = defaultdict(list)
    for p in sorted(places, key=lambda p: (p.building.zfill(3), p.floor, p.code)):
        if not photos.find(p.where, *p.codes, p.name)[1]:
            rows[p.building, floor_title(p)].append(p.label)
    return [[building, floor, "; ".join(names)] for (building, floor), names in rows.items()]


def sources(places: list[Place]) -> tuple[list[list[str]], str]:
    """The pages behind the descriptions, and the places nothing was found for."""
    rows, unknown = defaultdict(list), ""
    for row in json.loads(DESCRIPTIONS_FILE.read_text(encoding="utf-8")):
        named = [p for p in places if describes(row, p)]
        names = ", ".join(
            row["places"] if any("*" in n for n in row["places"]) else [p.label for p in named]
        )
        if row["source"]:
            rows[row["source"]].append(names)
        elif row["about"].startswith("Nothing found"):
            unknown = "; ".join(p.label for p in named)
    return [[f"<{link}>", "; ".join(names)] for link, names in rows.items()], unknown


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
    pages, unknown = sources(places)
    own = sum(photos.find(p.where, *p.codes, p.name)[1] for p in places)
    lines = [
        "# Places SAM knows",
        "",
        "Written by `scripts/list_places.py` from the files in this folder, so please don't edit "
        "it by hand. The [main README](../README.md#data) says where each record came from.",
        "",
        f"SAM knows {len(places)} rooms and places, plus the food outlets and bus stops "
        f"at the end. {own} of the {len(places)} have a photo of their own. "
        '"Building only" means SAM shows a photo of the building and says it isn\'t the exact '
        "spot.",
        "",
        "**What it is for:** a short description, which SAM shows when it finds the place. It also "
        'helps Gemini pick the right one: "Fab Lab" alone doesn\'t say which room has the 3D '
        "printers, but its description does. Similar places, such as the "
        "think tanks, share one. See [where they come from](#descriptions).",
        "",
        "## Floors in each building",
        "",
        *table(["Building", "Floors"], [[b.name, b.height] for b in load_buildings()]),
        "There is no Building 4. It isn't clear whether one is planned, or whether the number was "
        "skipped on purpose.",
        "",
        "**Buildings as places:** SAM also knows these by themselves. It shows its photos, says "
        "what is in the building, and asks which place there you want, with a button for each "
        "level.",
        "",
        *table(["Building", "What SAM says"], [[b.name, b.about] for b in load_whole_buildings()]),
        "**Reading a room code:** 2.410 is Building 2, Level 4, room 10.",
        "",
        "**Several room codes:** a place with doors on more than one level, or several rooms with "
        "one name, is one entry. It is listed under its lowest level.",
        "",
        "**Building 3, Levels 4 to 7:** the names and room numbers are from the signs on the "
        "doors. The number of the Alexander Graham Bell Room is worked out from the rooms around "
        "it, because its sign was hard to read. All of them have only a rough position on the map.",
        "",
    ]
    by_building = defaultdict(lambda: defaultdict(list))
    for place in sorted(places, key=lambda p: (bool(p.note), p.floor, not p.has_room_code, p.code)):
        for building in place.buildings:
            by_building[building][floor_title(place)].append(place)
    for number in sorted(by_building, key=lambda n: (not n.isdigit() or n == "0", n.zfill(3))):
        lines += [f"## {TITLES.get(number, f'Building {number}')}", ""]
        for title, found in by_building[number].items():
            rows = [
                [
                    ", ".join(p.codes) if p.has_room_code else "",
                    p.name,
                    p.type,
                    p.about,
                    photo_count(photos, p.where, *p.codes, p.name),
                ]
                for p in found
            ]
            headings = ["Room", "Name", "Type", "What it is for", "Photos"]
            lines += [f"### {title}", "", *table(headings, rows)]
    lines += ["## Food, printing and cash", ""]
    rows = [
        [
            s.name,
            s.location,
            ". ".join(
                t[0].upper() + t[1:]
                for t in (s.about, s.details, s.stalls and f"Stalls: {', '.join(s.stalls)}")
                if t
            ),
            f"{s.hours}. From {s.hours_from}" if s.hours else "",
            # By room code too: Pi Lab's photo is filed under 1.505.
            photo_count(photos, s.location, s.name, *ROOM_CODE.findall(s.location)),
        ]
        for s in load_services()
    ]
    lines += table(["Name", "Where", "What it has", "Hours", "Photos"], rows)
    lines += ["## Bus stops", ""]
    rows = [
        [s.name, f"{s.road}, bus stop {s.code}", photo_count(photos, s.road, s.name)]
        for s in load_bus_stops()
    ]
    lines += table(["Name", "Where", "Photos"], rows)
    lines += [
        "## Things that aren't rooms",
        "",
        "People also ask for these. SAM answers from this table, and doesn't have the exact "
        "location of any toilet or locker.",
        "",
        *table(
            ["If you ask for", "SAM says"],
            [[a.asks[0], a.answer] for a in load_answers()],
        ),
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
        '## Where the descriptions come from <a name="descriptions"></a>',
        "",
        "They are kept in `data/descriptions.json`, not copied word for word, and were checked "
        "on 28 December 2026. These follow a web page:",
        "",
        *table(["Page", "Places"], pages),
        "The rest are worked out from the room's name, its door sign or the author's knowledge, so "
        f"some may be off. Nothing was found for these: {unknown}.",
        "",
        "## Photo credits",
        "",
        "The author took every photo except these. The campus map was drawn by "
        "`scripts/draw_map.py`, after the directory board on campus.",
        "",
        *table(["File", "Shows", "Year", "By"], credits(photos)),
    ]
    return "\n".join(with_contents(lines)).rstrip() + "\n"


if __name__ == "__main__":
    README.write_text(build(), encoding="utf-8", newline="\n")
    page = with_missing_numbers(MAIN_README.read_text(encoding="utf-8"))
    MAIN_README.write_text(page, encoding="utf-8", newline="\n")
    print(f"Wrote {README} and the missing rooms in {MAIN_README}")
