"""Photos, and the address as a map link."""

import asyncio
import re
from types import SimpleNamespace
from unittest.mock import AsyncMock

import pytest
from fakes import make_dialog
from telegram.error import BadRequest

from sam import telegram_bot
from sam.campus import load_whole_buildings
from sam.dialog import Pin, Reply
from sam.photos import DATA, MAX_PHOTOS, Photos
from sam.services import load_bus_stops, load_services
from sam.telegram_bot import send, with_bold_name, with_map_link

PHOTOS = Photos()
SENT = SimpleNamespace(photo=[SimpleNamespace(file_id="small"), SimpleNamespace(file_id="large")])


@pytest.fixture(autouse=True)
def nothing_sent_yet():
    telegram_bot._sent_photos.clear()


def deliver(reply, send_photo=None, send_album=None):
    bot = SimpleNamespace(
        send_media_group=send_album or AsyncMock(side_effect=lambda _, album: [SENT] * len(album)),
        send_message=AsyncMock(),
        send_venue=AsyncMock(),
        send_photo=send_photo or AsyncMock(return_value=SENT),
    )
    update = SimpleNamespace(effective_chat=SimpleNamespace(id=7, type="private"))
    asyncio.run(send(update, SimpleNamespace(bot=bot), reply))
    return bot


OTHER_PLACES = {
    *(b.name for b in load_whole_buildings()),
    *(s.name for s in load_services()),
    *(s.name for s in load_bus_stops()),
}


def test_records_match_the_files_and_the_directory():
    files = {p.name for p in (DATA / "photos").iterdir()}
    assert files == {p.file for p in PHOTOS.all}
    search = make_dialog().search
    buildings = {p.building for p in search.places}
    for photo in PHOTOS.all:
        assert photo.places or photo.buildings or photo.albums
        assert set(photo.buildings) <= buildings
        assert all(search.get(name) or name in OTHER_PLACES for name in photo.places)
        assert photo.path.stat().st_size < 500_000
        if photo.license.startswith("CC"):  # these licences ask for a name and a link
            assert photo.by and photo.source in (DATA / "README.md").read_text(encoding="utf-8")


def test_similar_places_share_a_photo():
    shared = {"Think Tank": "classroom.jpg", "Cohort Classroom": "classroom.jpg"}
    shared |= {"DS-": "dyson_studio.jpg", "Housing Block": "hostel_room_2.jpg"}
    shared |= {"Hostel Block": "hostel_room.jpg"}
    for place in make_dialog().search.places:
        for start, file in shared.items():
            if place.name.startswith(start):
                photos = [p.file for p in PHOTOS.find(place.where, *place.codes, place.name)[0]]
                assert file in photos and photos[0] != file, place  # its own photo comes first


def test_photos_carry_no_location_or_camera_details():
    for photo in PHOTOS.all:
        assert b"Exif" not in photo.path.read_bytes()[:200], photo.file


def test_every_place_has_a_photo():
    for place in make_dialog().search.places:
        photos, _ = PHOTOS.find(place.where, place.code, place.name)
        assert 1 <= len(photos) <= MAX_PHOTOS, place


def test_a_photo_replaces_the_pin_and_the_address_opens_the_map():
    bot = deliver(make_dialog().answer(7, "luckin"))
    bot.send_message.assert_not_called()
    bot.send_venue.assert_not_called()
    _, picture = bot.send_photo.call_args.args
    assert picture == (DATA / "photos" / "luckin.jpg").read_bytes()
    caption = bot.send_photo.call_args.kwargs["caption"]
    link = r'<a href="https://www\.google\.com/maps/search/\?api=1&amp;query=1\.\d+,103\.\d+">'
    assert re.search(link + "Building 2, Level 1", caption)
    assert "hoto" not in caption  # a place's own photo needs no explanation


def test_several_photos_are_sent_together():
    bot = deliver(make_dialog().answer(7, "library"))
    bot.send_photo.assert_not_called()
    bot.send_message.assert_not_called()
    first, *others = bot.send_media_group.call_args.args[1]
    assert "Building 1, Level 1</a>" in first.caption
    assert len(others) == 3 and not any(photo.caption for photo in others)
    deliver(make_dialog().answer(7, "library"))
    assert set(telegram_bot._sent_photos) == {
        "library_entrance.jpg",
        "library.jpg",
        "library_2.jpg",
        "library_3.jpg",
    }


def test_a_refused_album_falls_back_to_the_pin():
    refuse = AsyncMock(side_effect=BadRequest("no"))
    bot = deliver(make_dialog().answer(7, "library"), send_album=refuse)
    assert refuse.await_count == 2 and "Library" in bot.send_message.call_args.args[1]
    bot.send_venue.assert_called_once()


@pytest.mark.parametrize("number", ["1", "2", "3"])
def test_a_building_with_two_photos_has_its_buttons_in_the_next_message(number):
    bot = deliver(make_dialog().answer(7, f"building {number}"))
    album = bot.send_media_group.call_args.args[1]
    assert [p.media.filename for p in album] == [
        f"building_{number}.jpg",
        f"building_{number}_board.jpg",
    ]
    assert not any(photo.caption for photo in album)
    bot.send_photo.assert_not_called()
    bot.send_venue.assert_not_called()
    sent = bot.send_message.call_args
    assert sent.args[1].startswith(f"<b>Building {number}</b>\n<a href=")
    labels = [b.text for row in sent.kwargs["reply_markup"].inline_keyboard for b in row]
    assert labels and all(label.startswith("Level ") for label in labels)


@pytest.mark.parametrize(
    "message, name, file",
    [
        ("building 5", "Building 5", "building_5.jpg"),
        ("block 61", "Sports and Recreation Centre (Block 61)", "block_61.jpg"),
    ],
)
def test_a_whole_building_comes_with_its_photo_and_a_button_for_each_level(message, name, file):
    bot = deliver(make_dialog().answer(7, message))
    sent = bot.send_photo.call_args
    assert sent.args[1] == (DATA / "photos" / file).read_bytes()
    caption = sent.kwargs["caption"]
    assert caption.startswith(f"<b>{name}</b>\n<a href=") and "not the exact spot" not in caption
    labels = [b.text for row in sent.kwargs["reply_markup"].inline_keyboard for b in row]
    assert labels and all(label.startswith("Level ") for label in labels)


def test_a_building_photo_says_it_is_not_the_exact_spot(monkeypatch):
    monkeypatch.setitem(telegram_bot.PHOTOS._by_place, "5.101-0", [])  # every place has its own
    bot = deliver(make_dialog().answer(7, "Scrapyard"))
    caption = bot.send_photo.call_args.kwargs["caption"]
    assert "The photo shows Building 5, not the exact spot." in caption


@pytest.mark.parametrize(
    "names, file",
    [
        (("5.101-0", "Scrapyard"), "scrapyard.jpg"),
        (("DBS Digital Branch",), "dbs.jpg"),
        (("Fab Lab",), "fab_lab_entrance.jpg"),
        (("5.101", "Makerspace 1"), "5.101.jpg"),
        (("3.502",), "3.502.jpg"),
    ],
)
def test_places_meant_to_have_only_one_photo(names, file):
    photos, exact = PHOTOS.find("", *names)
    assert exact and [p.file for p in photos] == [file]


def test_a_place_with_several_rooms_shows_each_door_from_the_lowest_level():
    bot = deliver(make_dialog().answer(7, "2.511"))
    assert len(bot.send_media_group.call_args.args[1]) == 5
    photos, exact = Photos().find("", "2.312", "2.410", "2.511", "2.613", "2.711")
    assert exact and [p.file[:5] for p in photos] == ["2.312", "2.410", "2.511", "2.613", "2.711"]


def test_the_second_time_only_the_id_is_sent():
    reply = make_dialog().answer(7, "luckin")
    assert isinstance(deliver(reply).send_photo.call_args.args[1], bytes)
    assert deliver(reply).send_photo.call_args.args[1] == "large"


def test_without_a_photo_there_is_a_pin():
    bot = deliver(Reply("A new stop", pin=Pin("New stop", "Somapah Rd, bus stop 1", 1.34, 103.96)))
    bot.send_photo.assert_not_called()
    assert "Somapah Rd, bus stop 1</a>" in bot.send_message.call_args.args[1]
    bot.send_venue.assert_called_once()


@pytest.mark.parametrize("data", ["stop:96449", "stop:96441", "food:DBS Digital Branch"])
def test_bus_stops_and_the_cash_machine_have_photos(data):
    bot = deliver(make_dialog().pick(7, data))
    assert bot.send_photo.called or bot.send_media_group.called
    bot.send_venue.assert_not_called()


def test_a_refused_photo_falls_back_to_the_pin():
    bot = deliver(make_dialog().answer(7, "luckin"), AsyncMock(side_effect=BadRequest("no")))
    assert "Luckin" in bot.send_message.call_args.args[1]
    bot.send_venue.assert_called_once()


def test_an_old_photo_id_is_replaced():
    telegram_bot._sent_photos["luckin.jpg"] = "expired"
    bot = deliver(
        make_dialog().answer(7, "luckin"), AsyncMock(side_effect=[BadRequest("id"), SENT])
    )
    bot.send_message.assert_not_called()
    assert telegram_bot._sent_photos["luckin.jpg"] == "large"


@pytest.mark.parametrize(
    "html, name, expected",
    [
        ("Library\nBuilding 1", "Library", "<b>Library</b>\nBuilding 1"),
        # The line with only the name, not the sentence before it.
        ("It is in Hall 2.\n\nHall 2\nRoom", "Hall 2", "It is in Hall 2.\n\n<b>Hall 2</b>\nRoom"),
        ("Go to the Library, or library.", "Library", "Go to the <b>Library</b>, or library."),
        ("在Library里", "Library", "在<b>Library</b>里"),
        ("A &amp; B Lab", "A & B Lab", "<b>A &amp; B Lab</b>"),
        ("Think Tank 20", "Think Tank 2", "Think Tank 20"),
        ("<b>🚏 Bus stop</b>", "Bus stop", "<b>🚏 Bus stop</b>"),  # bold already
    ],
)
def test_the_name_of_a_place_is_bold(html, name, expected):
    assert with_bold_name(html, name) == expected


def test_text_from_the_llm_cannot_break_the_html():
    text = with_map_link("a < b & <i>c</i>", Pin("X", "Road & Lane", 1.0, 2.0))
    assert text.startswith("a &lt; b &amp; &lt;i&gt;c&lt;/i&gt;\n\nMap: <a href=")
    assert text.endswith(">Road &amp; Lane</a>")
