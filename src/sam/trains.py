"""Trains at Upper Changi MRT, the station beside SUTD, from LTA's timetable.

LTA has no live train times except during a disruption, so these are planned times.
"""

import json
from dataclasses import dataclass
from datetime import date, datetime, time, timedelta
from pathlib import Path

from sam.live import SINGAPORE

DATA = Path(__file__).resolve().parents[2] / "data"
SUNDAY = 6  # also the timetable for public holidays
DAY_TYPES = {"Mon-Fri": range(5), "Sat": (5,), "Sun and public holidays": (SUNDAY,)}


@dataclass(frozen=True)
class Direction:
    to: str
    minutes: tuple[int, ...]  # after midnight. 24:41 is 12:41 am, on the night before's timetable

    def at(self, day: date) -> list[datetime]:
        midnight = datetime.combine(day, time(), SINGAPORE)
        return [midnight + timedelta(minutes=m) for m in self.minutes]


@dataclass(frozen=True)
class Timetable:
    days: tuple[int, ...]  # 0 is Monday
    start: date
    end: date
    skipped: tuple[date, ...]
    directions: tuple[Direction, ...]  # always in the same order


@dataclass(frozen=True)
class NextTrains:
    to: str
    times: tuple[datetime, ...]
    last: datetime  # the last train of the same night


def _minutes(clock: str) -> int:
    hours, minutes = clock.split(":")
    return int(hours) * 60 + int(minutes)


class TrainTimes:
    def __init__(
        self,
        path: Path = DATA / "train_times.json",
        holidays: Path = DATA / "public_holidays.json",
    ):
        record = json.loads(path.read_text(encoding="utf-8"))
        self.station, self.address = record["station"], record["address"]
        self.lat, self.lng = record["lat"], record["lng"]
        self.published = date.fromisoformat(record["published"])
        self._holidays = {
            date.fromisoformat(day)
            for day in json.loads(holidays.read_text(encoding="utf-8"))["dates"]
        }
        self._timetables = [
            Timetable(
                tuple(row["days"]),
                date.fromisoformat(row["from"]),
                date.fromisoformat(row["to"]),
                tuple(date.fromisoformat(day) for day in row["except"]),
                tuple(
                    Direction(d["to"], tuple(_minutes(t) for t in d["times"].split()))
                    for d in row["directions"]
                ),
            )
            for row in record["timetables"]
        ]

    def day_type(self, day: date) -> int:
        return SUNDAY if day in self._holidays else day.weekday()

    def on(self, day: date) -> Timetable | None:
        for table in self._timetables:
            if (
                table.start <= day <= table.end
                and self.day_type(day) in table.days
                and day not in table.skipped
            ):
                return table
        return None

    def may_run_later(self, now: datetime) -> bool:
        """The night before a public holiday, if LTA hadn't published its special timetable yet."""
        tonight = (now.astimezone(SINGAPORE) - timedelta(hours=4)).date()  # nights end after 12 am
        table = self.on(tonight)
        special = table is not None and table.start == table.end
        return tonight + timedelta(days=1) in self._holidays and not special

    def next_trains(self, now: datetime, count: int = 3) -> list[NextTrains]:
        """The next few trains each way. Empty if the timetable doesn't cover today."""
        today = now.astimezone(SINGAPORE).date()
        if not self.on(today):
            return []
        found: dict[int, list[tuple[datetime, str, datetime]]] = {}
        # Yesterday's timetable runs past midnight, and tonight's may already be over.
        for day in (today - timedelta(days=1), today, today + timedelta(days=1)):
            table = self.on(day)
            for number, direction in enumerate(table.directions if table else ()):
                times = direction.at(day)
                coming = [(t, direction.to, times[-1]) for t in times if t > now]
                found.setdefault(number, []).extend(coming)
        result = []
        for trains in found.values():
            if trains:
                _, to, last = trains[0]
                tonight = tuple(t for t, _, _ in trains if t <= last)
                result.append(NextTrains(to, tonight[:count], last))
        return result

    def first_and_last(self, today: date) -> dict[str, list[tuple[str, datetime, datetime]]]:
        """For each kind of day: where to, first train, last train."""
        found = {}
        for name, types in DAY_TYPES.items():
            for day in (today + timedelta(days=n) for n in range(14)):
                table = self.on(day) if self.day_type(day) in types else None
                if table and table.start != table.end:  # not a one-off, such as Christmas Eve
                    found[name] = [(d.to, d.at(day)[0], d.at(day)[-1]) for d in table.directions]
                    break
        return found
