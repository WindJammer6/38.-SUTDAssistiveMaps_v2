"""Places that modSUTD's list lacks: hostel blocks, music rooms and sports courts."""

import pytest
from fakes import make_dialog

from sam.directory import load_places

BLOCKS = {p.building: p for p in load_places() if p.type == "Hostel"}


@pytest.fixture
def dialog():
    return make_dialog()


def test_five_blocks_in_five_places():
    assert sorted(BLOCKS) == ["51", "53", "55", "57", "59"]
    assert len({(p.lat, p.lng) for p in BLOCKS.values()}) == 5


@pytest.mark.parametrize("message", ["hostel", "where is the hostel", "hostels", "dorm"])
def test_hostel_asks_which_block(dialog, message):
    reply = dialog.answer(1, message)
    assert {c.label for c in reply.choices} == {p.name for p in BLOCKS.values()}
    assert reply.place is None


@pytest.mark.parametrize("number", ["51", "53", "55", "57", "59"])
@pytest.mark.parametrize(
    "wording", ["hostel block {}", "blk {}", "Block {}", "hostel {}", "where is hostel blk {}"]
)
def test_a_block_is_found_directly(dialog, wording, number):
    assert dialog.answer(1, wording.format(number)).place == BLOCKS[number]


def test_rooms_inside_the_blocks_are_still_found(dialog):
    assert dialog.answer(1, "hostel lounge").place.codes == ("57.151", "57.251")
    assert dialog.answer(1, "MPH 1").place.code == "55.222"
    labels = [c.label for c in dialog.answer(1, "block 55 level 2").choices]
    assert len(labels) == 2 and all("Multipurpose Hall" in label for label in labels)


def test_blocks_that_do_not_exist_are_not_invented(dialog):
    reply = dialog.answer(1, "hostel block 63")
    assert reply.place is None and not reply.sure


def test_nearest_hostel_block_is_a_choice(dialog):
    here = BLOCKS["59"]
    button = next(c for c in dialog.locate(here.lat, here.lng).choices if c.label == "Hostel")
    assert (
        "1. Hostel Block 59: Building 59, Level 1, about 10 m" in dialog.pick(1, button.data).text
    )


@pytest.mark.parametrize(
    "message", ["music room", "where are the music rooms", "jamming studio", "band room"]
)
def test_music_rooms_asks_which_one(dialog, message):
    labels = [c.label for c in dialog.answer(1, message).choices]
    assert labels == ["Music Room 1 (61.209)", "Music Room 2 (61.210)"]


def test_a_music_room_has_the_number_on_its_door(dialog):
    reply = dialog.answer(1, "where is music room 2")
    assert reply.place.name == "Music Room 2"
    assert "Building 61" in reply.text and "Level 2" in reply.text
    assert "Room 61.210" in reply.text
    assert not dialog.answer(1, "music room 3").sure


@pytest.mark.parametrize(
    "message, name",
    [
        ("squash court", "Squash Courts"),
        ("where can I find the squash courts?", "Squash Courts"),
        ("basketball court", "Outdoor Basketball Court"),
        ("where is the basketball court", "Outdoor Basketball Court"),
        ("street soccer court", "Street Soccer Court"),
        ("futsal court", "Street Soccer Court"),
        ("footsall court", "Street Soccer Court"),
        ("futsal", "Street Soccer Court"),
        ("tennis court", "Tennis Courts"),
    ],
)
def test_courts_are_found(dialog, message, name):
    assert dialog.answer(1, message).place.name == name


def test_an_outdoor_court_is_not_given_a_level(dialog):
    reply = dialog.answer(1, "basketball court")
    assert "Outdoors, beside the Swimming Pool" in reply.text and "Level" not in reply.text
    assert "is outdoors, beside" in dialog.answer(1, "which floor is it on").text
    assert "Building 61, Level 1" in dialog.answer(1, "squash").text


def test_a_food_court_is_not_a_sports_court(dialog):
    reply = dialog.answer(1, "food court")
    assert "Wok Paradise" in reply.text
    assert "You also mentioned" not in reply.text
    assert "Basketball" in dialog.answer(1, "food near the basketball court").text


@pytest.mark.parametrize("message", ["badminton court", "volleyball court"])
def test_other_courts_are_not_confused_with_these(dialog, message):
    reply = dialog.answer(1, message)
    assert reply.place is None and not reply.sure
