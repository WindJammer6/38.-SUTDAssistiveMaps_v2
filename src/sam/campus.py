"""The campus as a whole: its buildings, their floors, and how to read a room code."""

import json
from dataclasses import dataclass
from html import escape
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


def about_html() -> str:
    """Goes under the campus map in Telegram, so it has to stay short."""
    # &#160; is a space that never splits "12 floors" over two lines.
    buildings = "\n".join(
        f"• {escape(b.name)}: <b>{b.height.replace(' ', '&#160;')}</b>" for b in load_buildings()
    )
    return (
        f"<b>🏢 Buildings</b>\n{buildings}\n"
        "<i>There is no Building 4.</i>\n\n"
        "<b>🔢 How to read a room code</b>\n"
        "<blockquote><b>2.410</b>\nBuilding 2 → Level 4 → Room 10</blockquote>\n"
        "• <b>61.103</b>: Block 61, Level 1, room 3\n"
        "• <b>1.410A</b>: next to 1.410\n"
        "• <b>5.101-16</b>: a smaller room inside 5.101\n\n"
        "Send me any room code and I'll show you where it is."
    )
