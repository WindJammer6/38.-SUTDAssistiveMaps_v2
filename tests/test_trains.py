"""Trains at Upper Changi MRT, from the saved timetable and LTA's disruption notices."""

import importlib.util
import io
import re
import zipfile
from datetime import date, datetime, timedelta
from pathlib import Path

import pytest
from fakes import NOW, alerts_feed, forecast_feed, make_dialog

from sam.live import SINGAPORE, FeedError, TrainAlerts
from sam.trains import SUNDAY, TrainTimes

TRAINS = TrainTimes()
SCRIPT = Path(__file__).resolve().parents[1] / "scripts" / "fetch_train_times.py"


def at(day, hour, minute=0):
    return datetime(2026, 12, day, hour, minute, tzinfo=SINGAPORE)


def ask(message, now=NOW, alerts=None):
    return make_dialog(now=now, alerts=alerts or alerts_feed()).answer(1, message)


# The timetable


def clocks(day):
    return {
        d.to: (f"{d.at(day)[0]:%H:%M}", f"{d.at(day)[-1]:%d %H:%M}")
        for d in TRAINS.on(day).directions
    }


def test_first_and_last_trains_match_the_operators_page():
    # SBS Transit's page says 5.38am and 6.21am; LTA's 5:37:57 is shown a minute early.
    assert clocks(date(2026, 12, 28)) == {
        "Bukit Panjang": ("05:37", "28 23:41"),
        "Sungei Bedok": ("06:21", "29 00:41"),
    }
    assert clocks(date(2026, 12, 27))["Bukit Panjang"] == ("05:55", "27 23:41")
    assert clocks(date(2026, 12, 27))["Sungei Bedok"][0] == "06:41"


def test_line_reaches_sungei_bedok_from_26_december():
    assert "Expo" in clocks(date(2026, 12, 25))
    assert "Sungei Bedok" in clocks(date(2026, 12, 26))


def test_public_holidays_run_the_sunday_timetable():
    christmas = date(2026, 12, 25)
    assert christmas.weekday() == 4 and TRAINS.day_type(christmas) == SUNDAY
    assert SUNDAY in TRAINS.on(christmas).days


def test_every_day_until_the_timetable_ends_has_trains():
    day = date(2026, 12, 25)
    while day <= date(2027, 12, 31):
        assert TRAINS.on(day), day
        day += timedelta(days=1)
    assert TRAINS.on(day) is None


@pytest.mark.parametrize("minute", range(0, 48 * 60, 97))
def test_next_trains_are_in_order_and_never_in_the_past(minute):
    now = at(25, 0) + timedelta(minutes=minute)
    directions = TRAINS.next_trains(now)
    assert len(directions) == 2
    for trains in directions:
        assert now < trains.times[0] and list(trains.times) == sorted(set(trains.times))
        assert trains.times[-1] <= trains.last


def test_after_midnight_still_uses_last_nights_timetable():
    to_bukit_panjang, to_sungei_bedok = TRAINS.next_trains(at(29, 0, 35))
    assert to_sungei_bedok.times == (at(29, 0, 41),)
    assert to_bukit_panjang.times[0] == at(29, 5, 37)


def test_christmas_eve_trains_run_until_2_am():
    to_bukit_panjang, to_expo = TRAINS.next_trains(at(25, 0, 49))
    assert to_bukit_panjang.last == at(25, 1, 7)
    assert to_expo.times[0] < at(25, 1) and to_expo.last == at(25, 2, 10)
    # It's a one-off, so it isn't shown as the usual Mon-Fri times.
    weekday = TRAINS.first_and_last(date(2026, 12, 24))["Mon-Fri"]
    assert weekday[0][2].strftime("%H:%M") == "23:41"


# Replies


@pytest.mark.parametrize(
    "message",
    [
        "train",
        "mrt",
        "MRT timings",
        "next train to Expo",
        "when is the next mrt",
        "What time is the next train?",
        "is the downtown line down",
        "mrt delay",
        "trains to sungei bedok",
        "train to Bukit Panjang please",
    ],
)
def test_next_trains(message):
    reply = ask(message)
    assert "To Bukit Panjang: 2:" in reply.text and "To Expo: 2:" in reply.text
    assert "LTA reports no Downtown Line disruption" in reply.text
    assert "planned times, not live" in reply.text
    assert reply.sure


@pytest.mark.parametrize(
    "message", ["last train", "first mrt", "what time is the last train to Expo", "train on sunday"]
)
def test_first_and_last_trains(message):
    text = ask(message).text
    assert "Mon-Fri" in text and "Sun and public holidays" in text
    assert "To Bukit Panjang: 5:37 am to 11:41 pm" in text


def test_today_is_not_mistaken_for_a_weekday_name():
    assert "last train" in ask("trains today").text


def test_where_is_the_mrt_sends_a_pin():
    pin = ask("where is the nearest mrt").pin
    assert "Upper Changi" in pin.name
    assert (pin.lat, pin.lng) == pytest.approx((1.34174, 103.96147), abs=0.0001)
    assert ask("next train").pin is None


@pytest.mark.parametrize(
    "message", ["upper changi mrt", "Upper Changi", "upper changi station", "MRT station"]
)
def test_the_stations_name_shows_the_place_and_the_next_trains(message):
    reply = ask(message)
    assert reply.pin.name == "Upper Changi MRT" and "To Expo: 2:" in reply.text


def test_the_station_is_a_place():
    dialog = make_dialog()
    for name in ("upper changi exit e", "DT34"):
        assert dialog.answer(1, name).place.name == "Upper Changi MRT"
    near = dialog.answer(1, "what is near the mrt")
    assert "Upper Changi MRT" not in [c.label for c in near.choices]


@pytest.mark.parametrize(
    "message",
    [
        "cheap lunch near the MRT",
        "am I going to get wet walking to the MRT",
        "next train to Changi Airport",
        "train to Jurong East",
        "think tank 20",
        "next bus",
        "training room",
    ],
)
def test_other_questions_are_not_hijacked(message):
    dialog = make_dialog(alerts=alerts_feed(), rain=forecast_feed("Cloudy"))
    text = dialog.answer(1, message).text
    assert "First and last trains" not in text and "To Bukit Panjang" not in text


def test_no_trains_at_night():
    text = ask("next train", now=at(29, 2)).text
    assert text.count("no trains now") == 2
    assert "The next is 5:37 am" in text
    late = ask("next train", now=at(28, 23, 50)).text
    assert "To Bukit Panjang: no trains now. The next is Tuesday, 5:37 am" in late
    assert "To Sungei Bedok: 11:" in late


def test_warns_that_trains_may_run_later_before_a_holiday():
    warning = "trains may run later"
    assert warning in ask("last train", now=at(31, 20)).text
    assert warning in ask("train", now=at(31, 23) + timedelta(hours=2)).text  # after midnight
    assert warning not in ask("last train", now=at(24, 20)).text  # LTA's special one is saved
    assert warning not in ask("last train", now=at(28, 20)).text


def test_an_expired_timetable_is_never_used():
    later = datetime(2028, 1, 3, 12, tzinfo=SINGAPORE)
    for message in ("next train", "last train"):
        text = ask(message, now=later).text
        assert "I don't have" in text
        assert not re.search(r"To .*\d:\d\d [ap]m", text)


# Disruptions

DOWN = {"Line": "DTL", "Direction": "Both", "Stations": "DT33,DT34,DT35"}


def test_shows_the_latest_notice_for_our_line_only():
    feed = alerts_feed(
        (10, "1310hrs: DTL - Delay of 10 mins."),
        (40, "1340hrs: DTL - Delay of 25 mins."),
        (50, "1350hrs: NSL - No train service."),
    )
    text = ask("train", alerts=feed).text
    assert "LTA notice: 1340hrs: DTL - Delay of 25 mins." in text
    assert "NSL" not in text and "no Downtown Line disruption" not in text


def test_affected_stations_without_a_notice():
    assert "DT33,DT34,DT35" in ask("mrt", alerts=alerts_feed(segments=[DOWN])).text
    other = {**DOWN, "Line": "NEL"}
    assert "no Downtown Line disruption" in ask("mrt", alerts=alerts_feed(segments=[other])).text


def test_says_so_when_disruptions_cannot_be_checked():
    text = make_dialog().answer(1, "train").text  # the feed is down
    assert "couldn't check for disruptions" in text and "To Expo: 2:" in text
    assert "no Downtown Line disruption" not in text
    with pytest.raises(FeedError):
        TrainAlerts(None).current()
    with pytest.raises(FeedError):
        TrainAlerts("key", fetch=lambda url, **kwargs: {"value": []}).current()


# The script that saves the timetable


def test_script_keeps_only_our_station_and_current_timetables():
    spec = importlib.util.spec_from_file_location("fetch_train_times", SCRIPT)
    script = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(script)

    days = ",".join(script.DAYS)
    files = {
        "trips.txt": "trip_id,service_id,direction_id,trip_headsign\n"
        "1,NEW,0,A\n2,NEW,1,B\n3,OLD,0,A\n",
        "stop_times.txt": "trip_id,departure_time,stop_id\n"
        "1,24:10:59,DT34_A\n1,5:37:57,DT34_A\n2,6:21:00,DT34_B\n2,7:00:00,DT35_A\n"
        "3,9:00:00,DT34_A\n",
        "calendar.txt": f"service_id,{days},start_date,end_date\n"
        "NEW,1,1,1,1,1,1,1,20261226,20271231\nOLD,1,1,1,1,1,1,1,20250101,20251231\n",
        "calendar_dates.txt": "service_id,date,exception_type\nNEW,20270101,2\n",
        "stops.txt": "stop_id,stop_name,stop_lat,stop_lon\nDT34,X,1.3,103.9\n",
    }
    archive = zipfile.ZipFile(io.BytesIO(), "w")
    for name, text in files.items():
        archive.writestr(name, text)
    (only,) = script.extract(archive, date(2026, 12, 25))["timetables"]
    assert only["directions"] == [
        {"to": "A", "times": "05:37 24:10"},
        {"to": "B", "times": "06:21"},
    ]
    assert (only["from"], only["to"], only["except"]) == (
        "2026-12-26",
        "2027-12-31",
        ["2027-01-01"],
    )
