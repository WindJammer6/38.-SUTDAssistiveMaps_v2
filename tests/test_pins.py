"""Map pins and distances for food outlets and bus stops."""

import asyncio
import json
from types import SimpleNamespace
from unittest.mock import AsyncMock

import pytest
from fakes import make_dialog

from sam.agent import make_tools
from sam.nearby import OFF_CAMPUS_METRES, distance
from sam.services import load_bus_stops, load_services
from sam.telegram_bot import send

FOOD = [s for s in load_services() if s.kind == "food"]


@pytest.fixture
def dialog():
    return make_dialog()


def test_every_outlet_and_stop_is_on_or_beside_campus(dialog):
    library = dialog.search.get("Library")
    assert len(FOOD) == 6
    for item in [*FOOD, *load_bus_stops()]:
        assert distance(library.lat, library.lng, item) < OFF_CAMPUS_METRES / 2, item.name


def test_food_buttons_send_a_pin(dialog):
    reply = dialog.answer(1, "food")
    assert [c.label for c in reply.choices] == [s.name for s in FOOD]
    for choice, outlet in zip(reply.choices, FOOD, strict=True):
        assert len(choice.data.encode()) <= 64
        picked = dialog.pick(1, choice.data)
        assert (picked.pin.name, picked.pin.lat) == (outlet.name, outlet.lat)
        assert outlet.location in picked.text


def test_one_outlet_gets_its_pin_straight_away(dialog):
    assert dialog.answer(1, "where is gomgom").pin.name == "Gomgom"
    assert "approximate" not in dialog.answer(1, "gomgom").text
    assert "approximate" in dialog.answer(1, "luckin").text


def test_stop_button_sends_a_pin_but_refresh_does_not(dialog):
    stop = dialog.bus_stops().choices[0]
    reply = dialog.pick(1, stop.data)
    assert reply.pin.name == "SUTD" and "96449" in reply.pin.address
    assert dialog.pick(1, reply.choices[0].data).pin is None


@pytest.mark.parametrize(
    "message, first",
    [
        ("food near lecture theatre 5", "Gomgom"),
        ("food near 2.101", "SUTD Canteen"),
        ("what's the nearest food to the auditorium in building 2", None),  # there are two
        ("bus stop near the library", "Opp SUTD"),
    ],
)
def test_near_a_place(dialog, message, first):
    reply = dialog.answer(1, message)
    if first:
        assert reply.text.splitlines()[1].startswith(f"1. {first}: about ")
        assert reply.choices[0].label == first
    else:
        assert "SUTD Canteen" in reply.text


def test_near_a_place_keeps_the_dish(dialog):
    text = dialog.answer(1, "halal food near the library").text
    assert "Gomgom" in text and "Hafu" not in text
    assert "can't confirm halal certification" in text


def test_near_a_shared_location(dialog):
    stop = load_bus_stops()[2]
    buttons = {c.label: c.data for c in dialog.locate(stop.lat, stop.lng).choices}
    assert "1. Upp Changi Stn/SUTD: about 10 m" in dialog.pick(1, buttons["Bus stop"]).text
    assert "1. Cayenne's by Daa.Gengs" in dialog.pick(1, buttons["Food"]).text


def test_food_near_me_still_lists_outlets_without_a_location(dialog):
    reply = dialog.answer(1, "food near me")
    assert reply.ask_location and "SUTD Canteen" in reply.text


def test_it_does_not_mean_an_earlier_room_after_an_outlet(dialog):
    dialog.answer(1, "library")
    dialog.pick(1, "food:Hafu")
    assert "Which place" in dialog.answer(1, "which floor is it on").text


def test_unknown_buttons_expire(dialog):
    assert "expired" in dialog.pick(1, "food:Closed Cafe").text
    assert "expired" in dialog.pick(1, "stop:00000").text


def test_llm_tool_covers_food_and_stops(dialog):
    nearby = next(t for t in make_tools(dialog, dialog.search) if t.name == "find_nearby")
    food = json.loads(nearby.invoke({"place": "2.505", "type": "food"}))["places"]
    assert len(food) == 6 and food[0]["name"] in ("Gomgom", "Luckin Coffee")
    stops = json.loads(nearby.invoke({"place": "Library", "type": "Bus stop"}))["places"]
    assert stops[0]["name"] == "Opp SUTD"


def test_telegram_sends_a_pin_when_there_is_no_photo(dialog):
    bot = SimpleNamespace(send_message=AsyncMock(), send_venue=AsyncMock())
    update = SimpleNamespace(effective_chat=SimpleNamespace(id=7, type="private"))
    asyncio.run(send(update, SimpleNamespace(bot=bot), dialog.pick(7, "stop:96449")))
    sent = bot.send_venue.call_args.kwargs
    assert (sent["title"], sent["latitude"], sent["longitude"]) == ("SUTD", 1.339802, 103.963882)
