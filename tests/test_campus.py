"""The floors in each building, places added from door signs, and the list of every place."""

import json
import sys
from pathlib import Path

import pytest
from fakes import make_dialog

from sam.agent import make_tools
from sam.campus import load_buildings
from sam.directory import DESCRIPTIONS_FILE, describes, load_places

sys.path.append(str(Path(__file__).resolve().parents[1] / "scripts"))
from list_places import MAIN_README, README, build, with_missing_numbers  # noqa: E402

PLACES = load_places()
FIVE_303 = (
    "Career Development Centre / Education Technology / Environmental, Health and Safety Office"
)


def test_no_place_is_above_the_top_floor():
    floors = {number: b.floors for b in load_buildings() for number in b.numbers}
    assert floors["1"] == floors["2"] == floors["3"] == 7
    assert (floors["5"], floors["55"], floors["61"]) == (6, 12, 3) and "4" not in floors
    for place in PLACES:
        assert place.building == "Off campus" or 1 <= place.floor <= floors[place.building], place


def test_the_list_of_places_is_up_to_date():
    assert README.read_text(encoding="utf-8") == build(), "Run scripts/list_places.py"
    page = MAIN_README.read_text(encoding="utf-8")
    assert page == with_missing_numbers(page), "Run scripts/list_places.py"


@pytest.mark.parametrize(
    "message, name",
    [
        ("1.417", "Graduate Studies Cluster 7"),
        ("student activity centre", "Student Activity Centre"),
        ("where is cheers", "Cheers Convenience Store"),
        ("convenience store", "Cheers Convenience Store"),
        ("library drop off", "Library Drop-off Point"),
        ("block 61 drop off", "Block 61 Drop-off Point"),
        ("block 53 drop-off point", "Hostel Drop-off Point at Block 53"),
        ("playground", "Playground"),
        ("one stop centre", "One Stop Centre"),
        ("one-stop center", "One Stop Centre"),
        ("gym", "Fitness Centre / Gym"),
        ("fitness center", "Fitness Centre / Gym"),
        ("2.616", "IDiA Lab Annex"),
        ("2.301.09", "MARVL"),
        ("2.612", "TL/iTrust Lab 12"),  # its old number
        ("iTrust Lab 1", "TL/iTrust Lab 1"),
        ("opera stage", "Antique Opera Stage"),
        ("antique pavilion", "Antique Pavilion"),
        ("design ai fab lab", "Design AI Fab Lab"),
        ("bus terminal", "Changi Business Park Bus Terminal"),
        ("roboforge", "Composite Section"),  # the name on its door
        ("alumni office", "Alumini Office / Lounge"),
        ("board room", "Board Room"),
        ("career development centre", FIVE_303),
        ("education technology", FIVE_303),
        ("ehs office", FIVE_303),
        ("office of undergraduate studies", FIVE_303),
        ("Digital Gastronomy Lab", "Digital Gastronomy Lab"),
    ],
)
def test_added_places_are_found(message, name):
    assert make_dialog().answer(1, message).place.name == name


@pytest.mark.parametrize(
    "message, count",
    [("drop off point", 4), ("hostel drop off", 2), ("where is the antique house", 3)],
)
def test_places_with_several_spots_offer_a_choice(message, count):
    dialog = make_dialog()
    choices = dialog.answer(1, message).choices
    assert len(choices) == count
    for choice in choices:
        assert "Outdoors" in (text := dialog.pick(1, choice.data).text) or "pond" in text


@pytest.mark.parametrize(
    "messages, rooms, levels",
    [
        (("auditorium", "2.101", "2.302"), "2.101 and 2.302", "Building 2, Levels 1 and 3"),
        (("LT2", "1.203", "1.318"), "1.203 and 1.318", "Building 1, Levels 2 and 3"),
        (("root cove", "2.409a"), "2.311A and 2.409A", "Building 2, Levels 3 and 4"),
        (("studio 7",), "2.209 and 2.306", "Building 2, Levels 2 and 3"),
        (("hostel lounge",), "57.151 and 57.251", "Building 57, Levels 1 and 2"),
        (
            ("tech office", "2.711"),
            "2.312, 2.410, 2.511, 2.613 and 2.711",
            "Building 2, Levels 3 to 7",
        ),
    ],
)
def test_one_place_can_have_several_rooms(messages, rooms, levels):
    for message in messages:
        text = make_dialog().answer(1, message).text
        assert f"\nRooms {rooms}\n{levels}" in text


def test_follow_ups_about_a_place_on_two_levels():
    dialog = make_dialog()
    dialog.answer(1, "auditorium")
    assert "on Levels 1 and 3 of Building 2" in dialog.answer(1, "which floor is it on").text
    assert "rooms 2.101 and 2.302" in dialog.answer(1, "what is its room number").text


def test_removed_details_stay_removed():
    assert not [p for p in PLACES if "mini think tank" in p.name.lower()]
    assert "apacity" not in make_dialog().answer(1, "cohort classroom 3").text


def test_the_tennis_courts_are_on_the_roof():
    text = make_dialog().answer(1, "tennis").text
    assert "On the rooftop of Building 61, Level 3" in text


def test_printing_covers_the_pi_lab_and_the_hostels():
    text = make_dialog().answer(1, "printing").text
    assert "Library" in text and "Pi Lab" in text and "privacy" in text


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


# What each place is for


def test_every_place_has_one_description():
    rows = json.loads(DESCRIPTIONS_FILE.read_text(encoding="utf-8"))
    for place in PLACES:
        assert sum(describes(row, place) for row in rows) == 1 and place.about, place
    for row in rows:
        assert row["source"] is None or row["source"].startswith("https://")
        for name in row["places"]:
            assert any(describes({"places": [name]}, p) for p in PLACES), name


@pytest.mark.parametrize(
    "need, code",
    [
        ("3D printing", "5.101-08"),
        ("3d printer", "5.101-08"),
        ("counselling", "1.517"),
        ("drone", "2.400"),
        ("virtual reality", "2.605"),
        ("hacking", "1.612"),
    ],
)
def test_a_place_can_be_found_by_what_it_is_for(need, code):
    assert code in [p.code for p in make_dialog().search.by_purpose(need)]


def test_a_name_with_a_number_is_not_a_need():
    assert make_dialog().search.by_purpose("think tank 99") == ()  # not the lab on thinking


def test_the_llm_hears_where_a_place_really_is():
    dialog = make_dialog()
    search = {t.name: t for t in make_tools(dialog, dialog.search)}["search_places"]
    result = json.loads(search.invoke({"query": "swimming pool", "building": "2"}))
    assert result["total"] == 0 and result["only_found_elsewhere"][0]["building"] == "61"


def test_similar_places_are_all_found():
    found = make_dialog().search.by_purpose("self-study")
    assert sum(p.type == "Cohort Classroom" for p in found) == 16
    assert make_dialog().search.by_purpose("zzz") == ()


def test_fablab_is_the_main_one_not_a_satellite():
    dialog = make_dialog()
    assert dialog.answer(1, "fablab").place.code == "5.101-08"
    assert dialog.answer(1, "fablab satellite 5").place.code == "2.602"
    for code in ("2.502", "2.602"):
        assert "isn't known to offer 3D printing" in dialog.search.get(code).about


def test_the_llm_sees_the_descriptions():
    dialog = make_dialog()
    tools = {t.name: t for t in make_tools(dialog, dialog.search)}
    for reply in (
        tools["search_places"].invoke({"query": "3d printing"}),
        tools["find_services"].invoke({"kind": "printing", "query": "3D printing"}),
    ):
        result = json.loads(reply)
        assert result["match"] == "by purpose"
        about = {p["code"]: p["about"] for p in result["places"]}
        assert "with the 3D printers" in about["5.101-08"]


def test_a_wrong_type_is_corrected():
    types = {p.code: p.type for p in PLACES}
    assert types["1.505"] == types["5.101-14"] == "Facility"
