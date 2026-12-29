"""Rain, buses, food and printing. The feeds are faked; see fakes.py."""

from datetime import timedelta

import httpx
import pytest
from fakes import NOW, bus, bus_feed, forecast_feed, make_dialog

from sam.live import BusArrivals, FeedError, RainForecast, fetch_json
from sam.search import CampusSearch, Kind
from sam.services import load_services

# Rain


@pytest.mark.parametrize("message", ["will it rain", "Is it raining?", "weather", "umbrella?"])
def test_dry_forecast(message):
    text = make_dialog(rain=forecast_feed("Partly Cloudy (Day)")).answer(1, message).text
    assert "Partly Cloudy (Day), 1:00 pm to 3:00 pm.\nNo rain is forecast." in text
    assert "Tampines" in text
    assert "updated it at 1:40 pm" in text


@pytest.mark.parametrize(
    "text", ["Light Rain", "Showers", "Heavy Thundery Showers with Gusty Winds"]
)
def test_wet_forecast(text):
    assert "Bring an umbrella" in make_dialog(rain=forecast_feed(text)).answer(1, "rain").text


def test_no_guess_when_the_forecast_is_down_or_old():
    old = forecast_feed(end=NOW - timedelta(minutes=1))
    for dialog in (make_dialog(), make_dialog(rain=old)):
        text = dialog.answer(1, "will it rain").text
        assert "can't get the rain forecast" in text
        assert "No rain" not in text


def test_changed_forecast_format_is_a_feed_error():
    with pytest.raises(FeedError):
        RainForecast(fetch=lambda url: {"data": {"items": []}}).current()


def test_forecast_is_cached():
    calls = []
    feed = forecast_feed()
    rain = RainForecast(fetch=lambda url: calls.append(url) or feed(url), now=lambda: NOW)
    rain.current()
    rain.current()
    assert len(calls) == 1


# Buses

STOPS = {
    "96449": {"20": [bus(239), bus(700, tracked=0)]},
    "96441": {"20": [bus(30)]},
    "96049": {"24": [bus(600)], "5": [bus(-120), bus(300)], "2": []},
    "96041": {},
}


def test_bus_times():
    text = make_dialog(rain=forecast_feed(), buses=bus_feed(STOPS)).answer(1, "next bus").text
    assert text.startswith("🚌 Bus times at 2:00 pm")
    assert "20 to Expo, then Tampines: 3 min, 11 min*" in text  # rounded down; * means timetable
    assert "20 to Simei, then Tampines: arriving" in text
    assert (
        "  5 to Simei, then Bukit Merah: 5 min\n  24 to Expo, then Ang Mo Kio: 10 min" in text
    )  # the 5 that left is gone
    assert "Opp SUTD, Upp Changi Rd East (96041)\n  No buses reported." in text
    assert "* From the timetable" in text


def test_one_service():
    text = make_dialog(buses=bus_feed(STOPS)).answer(1, "when is bus 24").text
    assert "24 to Expo, then Ang Mo Kio: 10 min" in text
    assert "  20" not in text and "  5" not in text


def test_bus_replies_leave_the_weather_out_unless_asked():
    dialog = make_dialog(rain=forecast_feed("Light Rain"), buses=bus_feed(STOPS))
    for reply in (dialog.answer(1, "bus"), dialog.pick(1, "stop:96449"), dialog.pick(1, "bus:24")):
        assert "rain" not in reply.text.lower()
    both = dialog.answer(1, "when is bus 24 and will it rain").text
    assert "24 to Expo" in both and "Light Rain" in both


def test_one_stop():
    text = make_dialog(buses=bus_feed(STOPS)).answer(1, "bus stop 96449").text
    assert "20 to Expo, then Tampines: 3 min" in text and "96441" not in text


def test_unknown_service_is_not_replaced_by_others():
    text = make_dialog(buses=bus_feed(STOPS)).answer(1, "bus 999").text
    assert text == "I don't have bus 999 at the stops beside SUTD."


def test_failed_stops_are_admitted():
    dialog = make_dialog(buses=bus_feed({"96449": STOPS["96449"]}))
    assert "Some stops didn't answer" in dialog.answer(1, "bus").text
    assert make_dialog().answer(1, "bus").text.startswith("⚠️ I can't get live bus times")


def test_no_buses_at_night():
    empty = {code: {} for code in STOPS}
    text = make_dialog(buses=bus_feed(empty)).answer(1, "bus").text
    assert text.count("No buses reported.") == 4
    assert "may not be running at this hour" in text


def test_without_a_key_it_lists_stops():
    reply = make_dialog(key=None).answer(1, "bus")
    assert reply.text.startswith("Live bus times aren't set up yet")
    assert "  5 to Pasir Ris\n  24 to Changi Airport" in reply.text
    assert "min" not in reply.text and not reply.choices


@pytest.mark.parametrize(
    "text, icon",
    [
        ("Light Rain", "🌧️"),
        ("Heavy Thundery Showers with Gusty Winds", "⛈️"),
        ("Cloudy", "☁️"),
        ("Partly Cloudy (Day)", "⛅"),
        ("Slightly Hazy", "🌫️"),
        ("Windy", "💨"),
        ("Fair (Day)", "☀️"),
    ],
)
def test_weather_icons(text, icon):
    assert make_dialog(rain=forecast_feed(text)).answer(1, "weather").text.startswith(icon)


def test_refresh_button():
    dialog = make_dialog(buses=bus_feed(STOPS))
    reply = dialog.answer(1, "bus 24")
    assert reply.choices[0].data == "bus:24"
    assert dialog.pick(1, "bus:24").text == reply.text


def test_key_is_sent_as_a_header_not_in_the_url():
    seen = {}

    def fetch(url, params=None, headers=None):
        seen.update(url=url, params=params, headers=headers)
        return {"Services": []}

    BusArrivals("secret", fetch=fetch).at_stop("96449")
    assert seen["headers"] == {"AccountKey": "secret"}
    assert "secret" not in seen["url"] + str(seen["params"])


def test_network_errors_become_feed_errors(monkeypatch):
    def fail(*args, **kwargs):
        raise httpx.ConnectTimeout("slow")

    monkeypatch.setattr(httpx, "get", fail)
    with pytest.raises(FeedError):
        fetch_json("https://example.com")


# Food and printing


@pytest.mark.parametrize(
    "message",
    ["food", "I'm hungry", "where can I eat", "food near me", "where can I eat with my girlfriend"],
)
def test_food_lists_every_outlet(message):
    text = make_dialog().answer(1, message).text
    for name in ("SUTD Canteen", "Wok Paradise", "Gomgom", "Luckin", "Hafu", "Cayenne's", "Cheers"):
        assert name in text
    assert "Listed on 29 Dec 2026" in text and "https://www.sutd.edu.sg/" in text


@pytest.mark.parametrize(
    "message, expected, absent",
    [
        ("canteen", "SUTD Canteen", "Gomgom"),
        ("luckin", "Luckin Coffee", "SUTD Canteen"),
        ("halal food", "Gomgom", "Luckin Coffee"),
        ("halal", "Muslim-owned and halal", "Luckin Coffee"),
        ("halal", "all halal", "Hafu\n"),
        ("wish padang", "Wish Padang (Muslim food, halal)", "Gomgom"),
        ("halal", "check with the stall", "Cheers"),
        ("food", "Gomgom", "check with the stall"),
        ("mala", "Hafu", "Gomgom"),
        ("where is gomgom", "Gomgom", "Hafu\n"),
        ("coffee", "Luckin", "Hafu\n"),
    ],
)
def test_food_can_be_narrowed(message, expected, absent):
    text = make_dialog().answer(1, message).text
    assert expected in text
    assert absent not in text


def test_one_outlet_looks_like_any_other_place():
    dialog = make_dialog()
    assert dialog.answer(1, "luckin").text == (
        "Luckin Coffee\nBuilding 2, Level 1 (#01-202), beside Gomgom\nCoffee and drinks\n"
        "Hours: Mon-Fri 7:30am-6pm in term time, 8am-4pm in vacations\n"
        "Hours can differ in vacations and on public holidays.\n"
        "Its position on the map is approximate."
    )
    assert "\nHours: Mon-Fri" in dialog.pick(1, "food:SUTD Canteen").text
    assert dialog.pick(1, "food:Cheers").text.startswith("Cheers\nBuilding 2, Level 1 (#01-201)\n")


@pytest.mark.parametrize(
    "message, start, hours",
    [
        ("is cheers open now?", "Cheers\n", "Hours: 24 hours, every day"),
        ("what time does gomgom close", "Gomgom\n", "Hours: Mon-Fri 8:30am-8pm, Sat-Sun 10am-6pm"),
        ("Hafu opening hours", "Hafu\n", "Hours: Daily 10am-8pm"),
        ("is the canteen still open on saturday", "SUTD Canteen\n", "Sat 8am-2pm"),
        ("food", "🍽️ Places to eat", "🕒 Hours: Mon-Fri 9am-10pm, Sat 12pm-10pm"),
    ],
)
def test_opening_hours(message, start, hours):
    reply = make_dialog().answer(1, message)
    assert reply.sure and reply.text.startswith(start) and hours in reply.text
    # An unmanned shop doesn't close for the holidays.
    assert ("Hours can differ" in reply.text) == (start != "Cheers\n")


def test_every_outlet_has_hours_and_says_where_they_are_from():
    for service in load_services():
        assert bool(service.hours) == bool(service.hours_from) == (service.kind == "food")


def test_opening_hours_of_other_places_are_not_made_up():
    dialog = make_dialog()
    assert not dialog.answer(1, "is the library open now").sure
    assert "First and last trains" in dialog.answer(1, "what time does the mrt open").text
    assert dialog.answer(1, "close to gomgom").text.startswith("Closest to Gomgom")


def test_the_stalls_are_for_one_outlet_and_the_llm():
    dialog = make_dialog()
    for text in (dialog.answer(1, "wok paradise").text, dialog.service_text("food", "")):
        assert "Flowmee" in text
    assert "Flowmee" not in dialog.answer(1, "food").text  # the list stays short
    canteen = dialog.pick(1, "food:SUTD Canteen").text
    assert "\nStalls:\n• Dong Sheng Chicken Rice\n• Uncle Lim" in canteen
    assert len(canteen) < 900  # a caption holds 1024, with the map link and the halal note
    assert "isn't a laboratory" in dialog.service_text("printing", "")
    assert "laboratory" not in dialog.answer(1, "printing").text


def test_nearest_food_leaves_out_where_you_are():
    for start in ("cheers", "gomgom"):
        text = make_dialog().answer(1, f"nearest food to {start}").text.lower()
        assert "hafu:" in text and f". {start}:" not in text


def test_printing_gives_no_dead_link():
    text = make_dialog().answer(1, "Where can I print?").text
    assert "📄 Library\n📍 Building 1" in text
    assert "photocopying" not in text and "Printing services" not in text
    assert "confirmed" not in text and "http" not in text and "None" not in text


def test_3d_printing_is_not_sent_to_the_paper_printers():
    assert "photocopying" not in make_dialog().answer(1, "3d printing").text


def test_places_still_come_first():
    dialog = make_dialog()
    assert dialog.answer(1, "library").place.code == "Library"
    assert dialog.answer(1, "office of housing").choices
    assert "SUTD Canteen" in dialog.answer(1, "library and canteen").text


def test_declined_topics_are_not_answered():
    for message in ("I don't need a bus", "not food"):
        assert "Which place do you want" in make_dialog().answer(1, message).text


def test_no_place_name_is_mistaken_for_a_live_question():
    from sam.directory import load_places

    dialog = make_dialog()
    for place in load_places():
        reply = dialog.answer(1, place.name)
        assert reply.place or reply.choices or reply.pin.name == place.name, place.name
        text = reply.text.replace(place.name, "").replace(place.about, "")
        assert "bus" not in text.lower().split(), place.name


def test_search_marks_services():
    from sam.directory import load_places

    assert CampusSearch(load_places()).search("lunch").kind is Kind.SERVICE
