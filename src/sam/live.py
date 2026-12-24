"""Live data: rain forecast (NEA, via data.gov.sg), and bus arrivals and train disruptions (LTA).

Any feed can fail or go stale. It raises FeedError then, so the reply can say so.
"""

import logging
import re
import threading
import time
from collections.abc import Callable
from dataclasses import dataclass
from datetime import datetime, timedelta, timezone

import httpx

log = logging.getLogger("sam.live")

SINGAPORE = timezone(timedelta(hours=8))
FORECAST_URL = "https://api-open.data.gov.sg/v2/real-time/api/two-hr-forecast"
# The forecast has no SUTD area. Tampines is the closest of its reference points.
FORECAST_AREA = "Tampines"
BUS_URL = "https://datamall2.mytransport.sg/ltaodataservice/v3/BusArrival"
TRAIN_ALERTS_URL = "https://datamall2.mytransport.sg/ltaodataservice/TrainServiceAlerts"
TIMEOUT_SECONDS = 5


class FeedError(Exception):
    """The feed is down, out of date or not in the format we expect."""


def now_in_singapore() -> datetime:
    return datetime.now(SINGAPORE)


def clock_time(moment: datetime) -> str:
    return moment.astimezone(SINGAPORE).strftime("%I:%M %p").lstrip("0").lower()


def fetch_json(url: str, params: dict | None = None, headers: dict | None = None) -> dict:
    try:
        response = httpx.get(url, params=params, headers=headers, timeout=TIMEOUT_SECONDS)
        response.raise_for_status()
        return response.json()
    except (httpx.HTTPError, ValueError) as error:
        status = error.response.status_code if isinstance(error, httpx.HTTPStatusError) else ""
        log.warning("Feed failed: %s: %s %s", url, type(error).__name__, status)
        raise FeedError(url) from error


class _Cache:
    """Remembers answers briefly, so many users don't mean many requests."""

    def __init__(self, seconds: float):
        self._seconds = seconds
        self._saved: dict[str, tuple[float, object]] = {}
        self._lock = threading.Lock()

    def get(self, key: str, fetch: Callable[[], object]):
        with self._lock:
            saved = self._saved.get(key)
        if saved and time.monotonic() - saved[0] < self._seconds:
            return saved[1]
        value = fetch()
        with self._lock:
            self._saved[key] = (time.monotonic(), value)
        return value


@dataclass(frozen=True)
class Forecast:
    text: str
    start: datetime
    end: datetime
    updated: datetime

    @property
    def is_wet(self) -> bool:
        return any(word in self.text.lower() for word in ("rain", "shower", "thunder"))


class RainForecast:
    def __init__(self, fetch=fetch_json, now=now_in_singapore):
        self._fetch = fetch
        self._now = now
        self._cache = _Cache(seconds=5 * 60)

    def current(self) -> Forecast:
        forecast = self._cache.get("forecast", self._load)
        if forecast.end <= self._now():
            raise FeedError("The forecast period has passed")
        return forecast

    def _load(self) -> Forecast:
        data = self._fetch(FORECAST_URL)
        try:
            item = data["data"]["items"][0]
            period = item["valid_period"]
            text = next(f["forecast"] for f in item["forecasts"] if f["area"] == FORECAST_AREA)
            return Forecast(
                text=text,
                start=datetime.fromisoformat(period["start"]),
                end=datetime.fromisoformat(period["end"]),
                updated=datetime.fromisoformat(item["update_timestamp"]),
            )
        except (KeyError, IndexError, TypeError, ValueError, StopIteration) as error:
            raise FeedError("Unexpected forecast format") from error


@dataclass(frozen=True)
class Arrival:
    at: datetime
    tracked: bool  # False: from the timetable, not from the bus's position


@dataclass(frozen=True)
class StopTimes:
    fetched: datetime
    services: dict[str, tuple[Arrival, ...]]


class BusArrivals:
    def __init__(self, key: str | None, fetch=fetch_json, now=now_in_singapore):
        self._key = key
        self._fetch = fetch
        self._now = now
        self._cache = _Cache(seconds=20)  # how often LTA updates it

    @property
    def is_set_up(self) -> bool:
        return bool(self._key)

    def at_stop(self, code: str) -> StopTimes:
        if not self._key:
            raise FeedError("No LTA key")
        return self._cache.get(code, lambda: self._load(code))

    def _load(self, code: str) -> StopTimes:
        data = self._fetch(BUS_URL, params={"BusStopCode": code}, headers={"AccountKey": self._key})
        try:
            services = {}
            for service in data["Services"]:
                buses = (service.get(name) or {} for name in ("NextBus", "NextBus2", "NextBus3"))
                services[service["ServiceNo"]] = tuple(
                    Arrival(datetime.fromisoformat(b["EstimatedArrival"]), b.get("Monitored") == 1)
                    for b in buses
                    if b.get("EstimatedArrival")
                )
            return StopTimes(self._now(), services)
        except (KeyError, TypeError, ValueError, AttributeError) as error:
            raise FeedError("Unexpected bus format") from error


class TrainAlerts:
    """Disruptions on the Downtown Line, the one beside SUTD."""

    def __init__(self, key: str | None, fetch=fetch_json):
        self._key = key
        self._fetch = fetch
        self._cache = _Cache(seconds=60)

    def current(self) -> str | None:
        """LTA's latest notice, or None when the line is running normally."""
        if not self._key:
            raise FeedError("No LTA key")
        return self._cache.get("alerts", self._load)

    def _load(self) -> str | None:
        data = self._fetch(TRAIN_ALERTS_URL, headers={"AccountKey": self._key})
        try:
            value = data["value"]
            affected = [s for s in value["AffectedSegments"] if s["Line"] == "DTL"]
            notices = sorted(
                (m["CreatedDate"], m["Content"])
                for m in value["Message"]
                if re.search(r"\bDTL\b|\bDowntown Line\b", m["Content"])
            )
            if notices:  # small delays have a notice but no affected stations
                return " ".join(notices[-1][1].split())[:500]
            if affected:
                parts = (f"{s['Stations']}, direction: {s['Direction']}" for s in affected)
                return "No train service at " + "; ".join(parts)
            return None
        except (KeyError, TypeError, AttributeError) as error:
            raise FeedError("Unexpected train alert format") from error


def wait_text(arrival: Arrival, now: datetime) -> str | None:
    """LTA asks apps to round down. None means the bus has gone."""
    seconds = (arrival.at - now).total_seconds()
    if seconds < -30:
        return None
    text = "arriving" if seconds < 60 else f"{int(seconds // 60)} min"
    return text if arrival.tracked else text + "*"
