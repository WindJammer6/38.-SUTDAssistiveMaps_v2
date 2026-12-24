"""A Dialog on the real records but with fake live feeds, so tests never use the network."""

import time
from datetime import datetime, timedelta

from sam.dialog import Dialog
from sam.directory import load_places
from sam.live import SINGAPORE, BusArrivals, FeedError, RainForecast, TrainAlerts
from sam.professors import ProfessorSearch, load_professors
from sam.search import CampusSearch
from sam.services import ServiceSearch, load_bus_stops, load_services
from sam.trains import TrainTimes

NOW = datetime(2026, 12, 23, 14, 0, tzinfo=SINGAPORE)


def down(url, params=None, headers=None):
    raise FeedError(url)


def forecast_feed(text="Cloudy", end=NOW + timedelta(hours=1)):
    item = {
        "update_timestamp": (NOW - timedelta(minutes=20)).isoformat(),
        "valid_period": {"start": (end - timedelta(hours=2)).isoformat(), "end": end.isoformat()},
        "forecasts": [
            {"area": "Bedok", "forecast": "Windy"},
            {"area": "Tampines", "forecast": text},
        ],
    }
    return lambda url, params=None, headers=None: {"data": {"items": [item]}}


def bus(seconds, tracked=1):
    at = (NOW + timedelta(seconds=seconds)).isoformat()
    return {"EstimatedArrival": at, "Monitored": tracked}


NO_BUS = {"EstimatedArrival": "", "Monitored": 0}


def bus_feed(stops):
    """stops: {stop code: {service: [bus, ...]}}. Stops not listed fail."""

    def fetch(url, params=None, headers=None):
        services = stops.get(params["BusStopCode"])
        if services is None:
            raise FeedError(url)
        names = ("NextBus", "NextBus2", "NextBus3")
        rows = [
            {
                "ServiceNo": number,
                **dict(zip(names, [*buses, NO_BUS, NO_BUS, NO_BUS], strict=False)),
            }
            for number, buses in services.items()
        ]
        return {"Services": rows}

    return fetch


def alerts_feed(*messages, segments=()):
    """LTA's train alerts. With no arguments, everything is running normally."""
    notices = [{"Content": text, "CreatedDate": f"2026-12-23 13:{n:02}:00"} for n, text in messages]
    value = {"Status": 2 if segments else 1, "AffectedSegments": list(segments), "Message": notices}
    return lambda url, **kwargs: {"value": value}


def make_dialog(
    professors=None,
    rain=down,
    buses=down,
    trains=None,
    alerts=down,
    key="test-key",
    clock=time.monotonic,
    now=NOW,
):
    return Dialog(
        CampusSearch(load_places()),
        professors or ProfessorSearch(load_professors()),
        ServiceSearch(load_services()),
        load_bus_stops(),
        RainForecast(fetch=rain, now=lambda: NOW),
        BusArrivals(key, fetch=buses, now=lambda: NOW),
        trains or TrainTimes(),
        TrainAlerts(key, fetch=alerts),
        clock=clock,
        now=lambda: now,
    )
