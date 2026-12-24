"""Copies Upper Changi MRT's trains from LTA's timetable for every line.

    python scripts/fetch_train_times.py

Needs LTA_ACCOUNT_KEY. Writes data/train_times.json. Run it by hand when LTA changes the timetable,
such as for late trains before a holiday. Add new public holidays to data/public_holidays.json once
a year. It stops without changing the file if the timetable no longer looks the way it expects.
"""

import csv
import io
import json
import os
import zipfile
from collections import defaultdict
from datetime import date, datetime, timedelta
from pathlib import Path

import httpx

OUTPUT = Path(__file__).resolve().parents[1] / "data" / "train_times.json"
URL = "https://datamall2.mytransport.sg/ltaodataservice/GTFSScheduleTrain"
STATION = "DT34"
DAYS = ("monday", "tuesday", "wednesday", "thursday", "friday", "saturday", "sunday")


def iso(day: str) -> str:
    return datetime.strptime(day, "%Y%m%d").date().isoformat()


def extract(archive: zipfile.ZipFile, today: date) -> dict:
    def rows(name: str):
        return csv.DictReader(io.TextIOWrapper(archive.open(name), "utf-8-sig"))

    trips = {row["trip_id"]: row for row in rows("trips.txt")}
    # service -> direction -> where to, and the times. Seconds are dropped, so never too late.
    found = defaultdict(lambda: defaultdict(lambda: (set(), set())))
    for row in rows("stop_times.txt"):
        if row["stop_id"].split("_")[0] == STATION:
            trip = trips[row["trip_id"]]
            names, times = found[trip["service_id"]][trip["direction_id"]]
            names.add(trip["trip_headsign"])
            hours, minutes, _ = row["departure_time"].split(":")
            times.add(f"{int(hours):02}:{minutes}")

    skipped = defaultdict(list)
    for row in rows("calendar_dates.txt"):
        if row["service_id"] in found:
            if row["exception_type"] != "2":
                raise SystemExit("The timetable adds extra days, which this script can't read yet.")
            skipped[row["service_id"]].append(iso(row["date"]))

    timetables = []
    for row in rows("calendar.txt"):
        directions = found.get(row["service_id"])
        # Yesterday's trains can still be running after midnight.
        yesterday = (today - timedelta(days=1)).isoformat()
        if not directions or iso(row["end_date"]) < yesterday:
            continue
        if len(directions) != 2 or any(len(names) != 1 for names, _ in directions.values()):
            raise SystemExit(f"Expected two directions with one destination each: {row}")
        timetables.append(
            {
                "days": [n for n, day in enumerate(DAYS) if row[day] == "1"],
                "from": iso(row["start_date"]),
                "to": iso(row["end_date"]),
                "except": skipped[row["service_id"]],
                "directions": [
                    {"to": next(iter(names)), "times": " ".join(sorted(times))}
                    for _, (names, times) in sorted(directions.items())
                ],
            }
        )
    if {day for table in timetables for day in table["days"]} != set(range(7)):
        raise SystemExit("Some days of the week have no trains.")
    stop = next(row for row in rows("stops.txt") if row["stop_id"] == STATION)
    return {
        "station": f"{stop['stop_name']} MRT ({STATION}, Downtown Line)",
        "address": "Upper Changi Road East, beside SUTD",
        "lat": round(float(stop["stop_lat"]), 6),
        "lng": round(float(stop["stop_lon"]), 6),
        "source": "LTA DataMall, GTFS Schedule (Train)",
        "timetables": timetables,
    }


if __name__ == "__main__":
    reply = httpx.get(URL, headers={"AccountKey": os.environ["LTA_ACCOUNT_KEY"]}, timeout=30)
    reply.raise_for_status()
    latest = reply.json()["value"][0]
    download = httpx.get(latest["link"], timeout=60)
    download.raise_for_status()
    record = extract(zipfile.ZipFile(io.BytesIO(download.content)), date.today())
    record = {"published": latest["timestamp"][:10], **record}
    OUTPUT.write_text(json.dumps(record, indent=1) + "\n", encoding="utf-8", newline="\n")
    for table in record["timetables"]:
        ends = [(d["to"], d["times"][:5], d["times"][-5:]) for d in table["directions"]]
        print(table["from"], table["to"], table["days"], ends)
