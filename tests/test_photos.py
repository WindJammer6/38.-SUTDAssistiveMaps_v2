"""Photos, and the address as a map link."""

import asyncio
import re
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import AsyncMock

import pytest
from fakes import make_dialog
from telegram.error import BadRequest

from sam import telegram_bot
from sam.dialog import Pin
from sam.photos import DATA, Photos
from sam.telegram_bot import send, with_map_link

PHOTOS = Photos()
SENT = SimpleNamespace(photo=[SimpleNamespace(file_id="small"), SimpleNamespace(file_id="large")])


@pytest.fixture(autouse=True)
def nothing_sent_yet():
    telegram_bot._sent_photos.clear()


def deliver(reply, send_photo=None):
    bot = SimpleNamespace(
        send_message=AsyncMock(),
        send_venue=AsyncMock(),
        send_photo=send_photo or AsyncMock(return_value=SENT),
    )
    update = SimpleNamespace(effective_chat=SimpleNamespace(id=7, type="private"))
    asyncio.run(send(update, SimpleNamespace(bot=bot), reply))
    return bot


def test_records_match_the_files_and_the_directory():
    files = {p.name for p in (DATA / "photos").iterdir()}
    assert files == {p.file for p in PHOTOS.all}
    search = make_dialog().search
    buildings = {p.building for p in search.places}
    for photo in PHOTOS.all:
        assert photo.places or photo.buildings
        assert set(photo.buildings) <= buildings
        assert all(search.get(name) or name == "Upper Changi MRT" for name in photo.places)
        assert photo.path.stat().st_size < 500_000
        if photo.license.startswith("CC"):  # these licences ask for a name and a link
            assert photo.by and photo.source.startswith("https://")


def test_most_places_have_a_photo():
    places = make_dialog().search.places
    without = [p for p in places if not PHOTOS.find(p.where, p.code, p.name)]
    assert {p.building for p in without} == {"5"}
    assert len(without) < 20


def test_a_photo_replaces_the_pin_and_the_address_opens_the_map():
    bot = deliver(make_dialog().answer(7, "library"))
    bot.send_message.assert_not_called()
    bot.send_venue.assert_not_called()
    _, picture = bot.send_photo.call_args.args
    assert picture == DATA / "photos" / "library.jpg"
    caption = bot.send_photo.call_args.kwargs["caption"]
    link = r'<a href="https://www\.google\.com/maps/search/\?api=1&amp;query=1\.\d+,103\.\d+">'
    assert re.search(link + "Building 1, Level 1</a>", caption)
    assert "Photo: the SUTD Library, 2015. By <a" in caption and "CC BY-SA 4.0." in caption


def test_a_building_photo_says_it_is_not_the_exact_spot():
    dialog = make_dialog()
    for reply in (dialog.answer(7, "TT20"), dialog.pick(7, "food:Hafu")):
        caption = deliver(reply).send_photo.call_args.kwargs["caption"]
        assert "Buildings 1, 2 and 3 meet, 2015 (not the exact spot)" in caption


def test_the_second_time_only_the_id_is_sent():
    reply = make_dialog().answer(7, "library")
    assert isinstance(deliver(reply).send_photo.call_args.args[1], Path)
    assert deliver(reply).send_photo.call_args.args[1] == "large"


def test_without_a_photo_there_is_a_pin():
    bot = deliver(make_dialog().answer(7, "5.303"))
    bot.send_photo.assert_not_called()
    assert "Building 5, Level 3</a>" in bot.send_message.call_args.args[1]
    bot.send_venue.assert_called_once()


def test_a_refused_photo_falls_back_to_the_pin():
    bot = deliver(make_dialog().answer(7, "library"), AsyncMock(side_effect=BadRequest("no")))
    assert "Library" in bot.send_message.call_args.args[1]
    bot.send_venue.assert_called_once()


def test_an_old_photo_id_is_replaced():
    telegram_bot._sent_photos["library.jpg"] = "expired"
    bot = deliver(
        make_dialog().answer(7, "library"), AsyncMock(side_effect=[BadRequest("id"), SENT])
    )
    bot.send_message.assert_not_called()
    assert telegram_bot._sent_photos["library.jpg"] == "large"


def test_text_from_the_llm_cannot_break_the_html():
    text = with_map_link("a < b & <i>c</i>", Pin("X", "Road & Lane", 1.0, 2.0))
    assert text.startswith("a &lt; b &amp; &lt;i&gt;c&lt;/i&gt;\n\nMap: <a href=")
    assert text.endswith(">Road &amp; Lane</a>")
