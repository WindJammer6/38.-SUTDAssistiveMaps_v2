"""The campus as a whole: its buildings, their floors, and how to read a room code."""

import json
from dataclasses import dataclass
from pathlib import Path

DATA = Path(__file__).resolve().parents[2] / "data"


@dataclass(frozen=True)
class Building:
    numbers: tuple[str, ...]
    name: str
    floors: int  # in each of them

    @property
    def height(self) -> str:
        each = " each" if len(self.numbers) > 1 else ""
        return f"{self.floors} floor{'' if self.floors == 1 else 's'}{each}"


def load_buildings(path: Path = DATA / "buildings.json") -> list[Building]:
    rows = json.loads(path.read_text(encoding="utf-8"))
    return [Building(tuple(r["numbers"]), r["name"], r["floors"]) for r in rows]


def about_text() -> str:
    """Goes under the campus map, so it has to stay short."""
    buildings = "\n".join(f"• {b.name}: {b.height}" for b in load_buildings())
    return (
        f"SUTD's campus\n{buildings}\nThere is no Building 4.\n\n"
        "How to read a room code\n"
        "2.410 is Building 2, Level 4, room 10.\n"
        "• 61.103 is Block 61, Level 1, room 3.\n"
        "• 1.410A is next to 1.410.\n"
        "• 5.101-16 is a smaller room in the area 5.101.\n\n"
        "Send me any code and I'll show you where it is."
    )
