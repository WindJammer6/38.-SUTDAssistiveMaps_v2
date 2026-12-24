"""The hostel is several blocks, each with its own pin."""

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
    assert len(dialog.answer(1, "hostel lounge").choices) == 2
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
