"""The floors in each building, places added from door signs, and the list of every place."""

import sys
from pathlib import Path

import pytest
from fakes import make_dialog

from sam.campus import load_buildings
from sam.directory import load_places

sys.path.append(str(Path(__file__).resolve().parents[1] / "scripts"))
from list_places import README, build  # noqa: E402

PLACES = load_places()


def test_no_place_is_above_the_top_floor():
    floors = {number: b.floors for b in load_buildings() for number in b.numbers}
    assert floors["1"] == floors["2"] == floors["3"] == 7
    assert (floors["5"], floors["55"], floors["61"]) == (6, 12, 3) and "4" not in floors
    for place in PLACES:
        assert place.building == "Off campus" or 1 <= place.floor <= floors[place.building], place


def test_the_list_of_places_is_up_to_date():
    assert README.read_text(encoding="utf-8") == build(), "Run scripts/list_places.py"


@pytest.mark.parametrize(
    "message, name",
    [
        ("1.417", "Graduate Studies Cluster 7"),
        ("student activity centre", "Student Activity Centre"),
        ("where is cheers", "Cheers Convenience Store"),
        ("convenience store", "Cheers Convenience Store"),
        ("library drop off", "Library Drop-off Point"),
        ("where is the hostel drop-off point", "Hostel Drop-off Point"),
        ("opera stage", "Antique Opera Stage"),
        ("antique pavilion", "Antique Pavilion"),
        ("design ai fab lab", "Design AI Fab Lab"),
        ("bus terminal", "Changi Business Park Bus Terminal"),
        ("roboforge", "Composite Section"),  # the name on its door
        ("alumni office", "Alumini Office / Lounge"),
        ("board room", "Board Room"),
        ("Digital Gastronomy Lab", "Digital Gastronomy Lab"),
    ],
)
def test_added_places_are_found(message, name):
    assert make_dialog().answer(1, message).place.name == name


@pytest.mark.parametrize(
    "message, count", [("drop off point", 2), ("where is the antique house", 3)]
)
def test_places_with_several_spots_offer_a_choice(message, count):
    dialog = make_dialog()
    choices = dialog.answer(1, message).choices
    assert len(choices) == count
    for choice in choices:
        assert "Outdoors" in (text := dialog.pick(1, choice.data).text) or "pond" in text


def test_the_library_and_hostel_are_not_mistaken_for_their_drop_off_points():
    dialog = make_dialog()
    assert dialog.answer(1, "library").place.name == "Library"
    assert all("Block" in c.label for c in dialog.answer(1, "hostel").choices)


def test_building_3_placeholders_admit_the_position_is_approximate():
    added = [p for p in PLACES if p.building == "3" and p.floor > 3]
    assert {p.floor for p in added} == {4, 5, 6, 7}
    assert all(p.approximate and not p.has_room_code for p in added)


def test_offices_with_the_same_name_offer_a_choice():
    dialog = make_dialog()
    labels = [c.label for c in dialog.answer(1, "office of housing").choices]
    assert labels == ["Office of Housing (61.208)", "Office of Housing (59.191)"]
    assert len(dialog.answer(1, "office of education and innovation").choices) == 2


@pytest.mark.parametrize("message", ["how do I get up there", "how do I turn it off"])
def test_small_words_are_not_mistaken_for_the_drop_off_point(message):
    reply = make_dialog().answer(1, message)
    assert reply.place is None and not reply.sure
