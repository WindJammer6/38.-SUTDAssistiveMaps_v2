"""The floors in each building, places added from door signs, and the list of every place."""

import json
import re
import sys
from collections import Counter
from pathlib import Path
from unittest.mock import Mock

import pytest
from fakes import make_dialog

from sam.agent import AgentError, make_tools
from sam.assistant import Assistant
from sam.campus import load_buildings, load_whole_buildings
from sam.directory import DESCRIPTIONS_FILE, describes, load_answers, load_places
from sam.search import name_all

sys.path.append(str(Path(__file__).resolve().parents[1] / "scripts"))
from list_places import MAIN_README, README, build, with_missing_numbers  # noqa: E402

PLACES = load_places()
MAKERSPACE_2 = "Makerspace 2 / Electronic Lab / Laser Cutting Section"
MAKERSPACE_2_SPELLINGS = (
    "Makerspace 2",
    "makerspace2",
    "makerspace two",
    "Maker space two",
    "maker space 2",
    "where is makerspace-two",
)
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
    pi_lab = next(line for line in build().splitlines() if line.startswith("| Pi Lab |"))
    assert pi_lab.endswith("| 1 |")  # its photo is filed under its room code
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
        ("alumni office", "Alumni Office / Lounge"),
        ("board room", "Senior Management Office / Board Room"),
        ("boardroom", "Senior Management Office / Board Room"),
        ("meeting room 27", "Meeting Room 27"),
        ("3.504", "Alexander Graham Bell Room"),
        ("epic lab", "TL/iTrust Lab 10 (EPIC Lab)"),
        ("augmented human design lab", "LKYCIC Urban Psychology Lab"),  # its old name
        ("dance studio block 59", "Dance Studio at Block 59"),
        ("Makerspace 1", "Makerspace 1"),
        ("makerspace-one", "Makerspace 1"),
        *((name, MAKERSPACE_2) for name in MAKERSPACE_2_SPELLINGS),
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
        reply = dialog.pick(1, choice.data)
        assert reply.place.note and reply.place.note in reply.text  # not just "Building 59"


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


def test_a_hostel_drop_off_point_is_found_at_its_block():
    between = "Hostel Drop-off Point between Block 57 and 59"
    for block, name in (
        ("53", "Hostel Drop-off Point at Block 53"),
        ("57", between),
        ("59", between),
        ("61", "Block 61 Drop-off Point"),
    ):
        reply = make_dialog().answer(1, f"block {block} drop off")
        assert reply.place.name == name and "Level 1" in reply.place.where
        listed = make_dialog().answer(1, f"block {block} level 1").choices
        assert name in [c.label for c in listed]
        section = build().split(f"## Block {block}")[1].split("\n## ")[0]
        assert name in section.split("### Level 1")[1].split("###")[0]


def test_the_list_of_places_links_to_its_sections():
    page = build()
    links = re.findall(r"^\+ \[(.+)\]\(#(.+)\)$", page, re.M)
    assert len(links) == page.count("\n## ") - 1  # all but the contents themselves
    assert ("Building 1", "building-1") in links
    assert ("Things that aren't rooms", "things-that-arent-rooms") in links
    assert ("Where the descriptions come from", "descriptions") in links


def test_the_library_and_hostel_are_not_mistaken_for_their_drop_off_points():
    dialog = make_dialog()
    assert dialog.answer(1, "library").place.name == "Library"
    assert all("Block" in c.label for c in dialog.answer(1, "hostel").choices)


def test_building_3_upper_levels_admit_the_position_is_approximate():
    added = [p for p in PLACES if p.building == "3" and p.floor > 3]
    assert {p.floor for p in added} == {4, 5, 6, 7}
    assert all(p.approximate for p in added)
    shared_areas = {"Centre of Excellence Hub", "Steve Jobs Collaboration Space"}
    assert {p.name for p in added if not p.has_room_code} == shared_areas
    assert all(p.code.startswith(f"3.{p.floor}") for p in added if p.has_room_code)


def test_meeting_rooms_without_a_name_show_their_room_numbers():
    dialog = make_dialog()
    for code in ("3.403", "3.404", "3.405"):
        place = dialog.answer(1, code).place
        assert (place.name, place.where) == ("Unnamed Meeting Room", "Building 3, Level 4")
    text = dialog.pick(1, "group:Meeting rooms").text
    assert "Unnamed Meeting Room (3.403), Unnamed Meeting Room (3.404)" in text


def test_vending_machines_offer_both_spots_and_say_there_are_more():
    dialog = make_dialog()
    reply = dialog.answer(1, "where are the vending machines")
    assert reply.text.startswith("There are vending machines scattered around")
    assert [dialog.pick(1, c.data).place.where for c in reply.choices] == [
        "Building 2, Level 1",
        "Building 61, Level 2",
    ]


# Long lists


def test_a_long_list_shows_every_match_in_order():
    reply = make_dialog().answer(1, "Itrust")
    labs = [c.label for c in reply.choices if c.label.startswith("TL/iTrust Lab")]
    assert reply.sure and reply.text == "I found 12 matches. Which one?"
    assert len(reply.choices) == 12 and len(set(labs)) == 11
    assert labs[0] == "TL/iTrust Lab 1 (2.702)" and labs[-1] == "TL/iTrust Lab 12 (2.612A)"


def test_a_very_long_list_is_split_so_that_nothing_is_left_out():
    dialog = make_dialog()
    reply = dialog.answer(1, "labs")
    assert "Which building?" in reply.text
    assert all(len(c.data.encode()) <= 64 for c in reply.choices)
    total = 0
    for choice in reply.choices:
        size = int(re.search(r"\((\d+)\)", choice.label)[1])
        inside = dialog.pick(1, choice.data)
        assert len(inside.choices) == size if size > 1 else inside.place
        total += size
    assert reply.text == f"I found {total} matches. Which building?"


@pytest.mark.parametrize("message", ["More?", "more", "show me more", "the rest", "any others?"])
def test_more_after_a_list_never_reaches_the_llm(message):
    agent = Mock()
    sam = Assistant(make_dialog(), agent)
    shown = sam.answer(1, "Itrust")
    again = sam.answer(1, message)
    assert again.choices == shown.choices and again.text.startswith("That's all I know of.")
    sam.pick(1, "group:Think tanks")
    assert len(sam.answer(1, message).choices) == 29
    sam.pick(1, "in:1:3")
    assert "Building 1, Level 3" in sam.answer(1, message).text
    agent.answer.assert_not_called()


@pytest.mark.parametrize("before", ["think tanks", "where are the think tanks"])
def test_which_one_is_about_the_last_list(before):
    agent = Mock()
    sam = Assistant(make_dialog(), agent)
    sam.answer(1, before)
    reply = sam.answer(1, "Which one is closest to the library?")
    assert reply.sure and "(Think Tank)" in reply.text
    assert all(c.label.startswith("Think Tank") for c in reply.choices)
    agent.answer.assert_not_called()


def test_one_is_only_a_number_when_it_names_something():
    dialog = make_dialog()
    text = dialog.answer(1, "which one is closest to the library").text
    assert text.startswith("Closest to Library, Building 1, Level 1:")
    for message in ("the one stop centre", "where is the one-stop centre", "one stop centre"):
        assert dialog.answer(1, message).place.name == "One Stop Centre"
    assert dialog.answer(1, "think tank one").place.name == "Think Tank 1"
    assert dialog.answer(1, "building one").text.startswith("Building 1\n")


@pytest.mark.parametrize(
    "message",
    ["water cooler", "nearest water dispenser", "where can I get water", "drinking water"],
)
def test_water_coolers_are_at_the_toilets(message):
    reply = make_dialog().answer(1, message)
    assert reply.sure and reply.text.startswith("Most water coolers are at the toilet entrances")


def test_more_about_one_place_still_goes_to_the_llm():
    agent = Mock(answer=Mock(side_effect=AgentError("stop")))
    sam = Assistant(make_dialog(), agent)
    sam.answer(1, "more")
    sam.answer(1, "library")
    sam.answer(1, "more")
    assert agent.answer.call_count == 2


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
        ("3D printing", "Fab Lab"),
        ("3d printer", "Fab Lab"),
        ("counselling", "1.517"),
        ("drone", "2.400"),
        ("virtual reality", "2.605"),
        ("hacking", "1.612"),
    ],
)
def test_a_place_can_be_found_by_what_it_is_for(need, code):
    assert code in [p.code for p in make_dialog().search.by_purpose(need)]


def test_replies_say_what_a_place_is_for():
    dialog = make_dialog()
    for reply in (dialog.answer(1, "TT20"), dialog.pick(1, "2.305")):
        details, about = reply.text.split("\n\n")
        assert "Room 2.305" in details and about.startswith("A small classroom")
    assert "Exit E opens at Building 2" in dialog.answer(1, "upper changi mrt").text
    assert "Exit E" not in dialog.answer(1, "next train").text  # they didn't ask where it is


def test_replies_leave_out_a_description_that_was_not_found():
    text = make_dialog().answer(1, "hobby shop").text
    assert "2.303" in text and "Nothing found" not in text


@pytest.mark.parametrize("message", ["Whats at the library", "tell me about the library"])
def test_whats_there_comes_before_where_it_is(message):
    reply = make_dialog().answer(1, message)
    assert reply.sure and reply.place.name == "Library"  # so it never needs the LLM
    assert reply.text.index("cubicles") < reply.text.index("Building 1, Level 1")
    assert reply.text.count("cubicles") == 1


@pytest.mark.parametrize("message", ["where is the library", "what level is the library on"])
def test_where_it_is_still_comes_first(message):
    text = make_dialog().answer(1, message).text
    assert text.index("Building 1, Level 1") < text.index("cubicles")


def test_whats_there_when_nothing_is_known():
    text = make_dialog().answer(1, "what is the hobby shop").text
    assert "I don't know what it is for" in text and "2.303" in text


def test_large_sets_of_similar_places_have_a_group_name():
    shared = Counter(p.description for p in PLACES if p.description)
    for place in PLACES:
        assert place.group or shared[place.description] <= 3, place
        assert len(f"group:{place.group}".encode()) <= 64  # Telegram's limit for a button


def test_a_group_lists_all_its_places():
    dialog = make_dialog()
    reply = dialog.pick(1, "group:Think tanks")
    assert "group discussions" in reply.text and reply.place is None
    assert "• Building 2, Level 3: Think Tank 19 to 22" in reply.text and len(reply.choices) == 29
    assert dialog.pick(1, reply.choices[0].data).place.name == "Think Tank 1"
    assert dialog.answer(1, "what are think tanks for") == reply
    for name in dialog.search.groups:
        assert len(dialog.pick(1, f"group:{name}").text) < 4096
    assert "expired" in dialog.pick(1, "group:Old name").text


def test_without_the_llm_different_kinds_of_place_are_offered():
    reply = make_dialog().answer(1, "Where to study with friends?")
    labels = [c.label for c in reply.choices]
    assert {"Cohort classrooms", "Library"} <= set(labels) and not reply.sure
    assert not any("Lab" in label for label in labels)  # "a lab for studying materials"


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
    for message in ("fablab", "where is the fab lab", "fabrication lab", "fab lab entrance"):
        reply = dialog.answer(1, message)
        assert reply.place.code == "Fab Lab" and "The SUTD Fab Lab is a prototyping" in reply.text
    # The room with the 3D printers isn't a place of its own, but it is on a door.
    for message in ("3d prototyping section", "5.101-08"):
        assert dialog.answer(1, message).place.code == "Fab Lab"
    assert "3D Prototyping Section" not in {p.name for p in PLACES}
    assert "need training first" in dialog.answer(1, "where can I 3D print").text
    for message in ("where can I print", "nearest printer"):  # on paper
        reply = dialog.answer(1, message)
        assert "Pi Lab" in reply.text and "Fab Lab" not in reply.text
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
        assert "need training first" in result["answer"]
        about = {p.get("code", p["name"]): p["about"] for p in result["places"]}
        assert "3D printers" in about["Fab Lab"]


def test_a_wrong_type_is_corrected():
    types = {p.code: p.type for p in PLACES}
    assert types["1.505"] == types["5.101-14"] == "Facility"


# Things that aren't rooms


@pytest.mark.parametrize(
    "message, answer",
    [
        ("where is the nearest rubbish bin", "Come on man... Do you really expect me"),
        ("where can I throw this away", "each rubbish bin is on campus?"),
        ("dustbins near the library", "each rubbish bin is on campus?"),
        ("where are the toilets", "follow the signs"),
        ("nearest washroom to TT1", "follow the signs"),
        ("lockers", "lockers all around campus"),
        ("where can I leave my bag", "lockers all around campus"),
        ("is there a clinic", "doesn't have a clinic or a nursing room"),
        ("nursing room", "doesn't have a clinic or a nursing room"),
        ("where can I pray", "doesn't have a prayer room or a quiet room"),
        ("quiet room", "doesn't have a prayer room or a quiet room"),
    ],
)
def test_things_without_a_known_spot(message, answer):
    dialog = make_dialog()
    reply = dialog.answer(1, message)
    assert answer in reply.text and reply.sure and not reply.place
    search = {t.name: t for t in make_tools(dialog, dialog.search)}["search_places"]
    assert answer in json.loads(search.invoke({"query": message}))["answer"]


@pytest.mark.parametrize(
    "message, joke",
    [
        ("where is building 4", "We don't talk about Building 4."),
        ("Where can I find a girlfriend?", "I do maps, not miracles."),
        ("where is my GPA", "Last seen in Week 1."),
        ("where are the campus cats", "They find you."),
        ("how do I escape SUTD", "Graduate. Or take the Downtown Line."),
    ],
)
def test_jokes(message, joke):
    reply = make_dialog().answer(1, message)
    assert reply.sure and reply.text.startswith(joke) and not reply.choices


@pytest.mark.parametrize(
    "message",
    ["study with my boyfriend", "how to check my GPA", "where to buy cat food", "escape room"],
)
def test_jokes_dont_hide_a_real_question(message):
    jokes = [known.answer for known in load_answers() if known.whole]
    assert len(jokes) == 5  # four jokes, and the water coolers
    assert make_dialog().answer(1, message).text not in jokes


def test_a_professor_is_not_a_rubbish_bin():
    assert "rubbish" not in make_dialog().answer(1, "prof bin").text


def test_a_toilet_and_a_place_is_left_to_the_llm():
    dialog = make_dialog()
    assert not dialog.answer(1, "where is the library and a toilet").sure
    nearby = {t.name: t for t in make_tools(dialog, dialog.search)}["find_nearby"]
    assert "follow the signs" in nearby.invoke({"place": "Library", "type": "toilet"})


@pytest.mark.parametrize(
    "message, answer, code",
    [
        ("rock climbing wall", "The rock climbing wall is in Sports Hall 2.", "61.106"),
        ("where is the running track", "The running track is in the Stadium.", "Stadium"),
        ("soccer field", "The soccer field is in the Stadium.", "Stadium"),
        ("taxi stand", "is the drop-off point at the library", "Library Drop-off Point"),
        ("bicycle parking", "beside Lecture Theatre 1, and around the hostels", "1.102"),
        ("NAMIC", "National Additive Manufacturing Innovation Cluster", "1.706"),
    ],
)
def test_things_inside_a_place_say_where_they_are(message, answer, code):
    dialog = make_dialog()
    reply = dialog.answer(1, message)
    assert answer in reply.text.split("\n\n")[0] and reply.place.code == code and reply.sure
    assert not dialog.answer(1, code).text.startswith(answer)  # only if they asked for it


def test_every_known_answer_names_a_real_place():
    search = make_dialog().search
    for known in load_answers():
        assert known.asks and (known.place is None or search.get(known.place)), known


def test_the_three_car_parks():
    dialog = make_dialog()
    choices = dialog.answer(1, "where can I park my car").choices
    names = ["Campus Car Park", "Hostel Car Park", "Design AI Fab Lab Car Park"]
    assert [c.label for c in choices] == names
    assert dialog.answer(1, "design ai fab lab").place.code == "Design AI Fab Lab"
    assert "below Buildings 1, 2 and 3" in dialog.pick(1, choices[0].data).text


def test_an_unnamed_room_is_not_a_graduate_cluster():
    dialog = make_dialog()
    assert dialog.answer(1, "1.709").place.name == "Unnamed Room"
    assert dialog.answer(1, "graduate studies cluster 2").place.code == "2.603"


@pytest.mark.parametrize(
    "message, answer",
    [
        ("meeting room 15", "Meeting Room 15. The ones I know are 14, 22 and 26 to 29."),
        (
            "graduate studies cluster 5",
            "Graduate Studies Cluster 5. The ones I know are 1 to 4, 6 and 7.",
        ),
        ("itrust lab 7", "TL/iTrust Lab 7. The ones I know are 1 to 6 and 8 to 12."),
        ("lecture theatre 9", "Lecture Theatre 9. The ones I know are 1 to 5."),
    ],
)
def test_an_unknown_number_is_not_said_to_be_missing_from_campus(message, answer):
    reply = make_dialog().answer(1, message)
    assert f"I don't know of a {answer}" in reply.text and not reply.sure


def test_the_cash_machine_is_listed_with_printing():
    dialog = make_dialog()
    for message in ("atm", "where can I withdraw cash", "dbs"):
        reply = dialog.answer(1, message)
        assert reply.text.startswith("DBS Digital Branch") and reply.pin
        assert "outside Lobby C" in reply.text and "Pi Lab" not in reply.text
    both = dialog.answer(1, "printing cash")  # what /printing sends
    assert "Pi Lab" in both.text and "DBS Digital Branch" in both.text
    assert dialog.pick(1, both.choices[0].data).pin.name == "DBS Digital Branch"
    assert "DBS" not in dialog.answer(1, "where can I print").text


# The pillar offices, and descriptions as a backup when the LLM can't answer


@pytest.mark.parametrize(
    "message, codes",
    [
        ("pillar offices", ["1.302", "1.502", "1.602", "1.702"]),
        ("where are the pillar offices", ["1.302", "1.502", "1.602", "1.702"]),
        ("faculty office", ["1.302", "1.402", "1.502", "1.602", "1.702"]),
    ],
)
def test_pillar_and_faculty_offices_offer_a_choice(message, codes):
    reply = make_dialog().answer(1, message)
    assert [c.data for c in reply.choices] == codes and reply.sure


@pytest.mark.parametrize("message", ["istd pillar office", "ISTD faculty office", "ISTD office"])
def test_one_pillar_goes_straight_to_its_office(message):
    assert make_dialog().answer(1, message).place.code == "1.502"


@pytest.mark.parametrize("message", ["faculty", "ESD faculty", "prof tan office"])
def test_faculty_alone_still_means_people(message):
    reply = make_dialog().answer(1, message)
    assert not reply.place and not any(c.data[0].isdigit() for c in reply.choices)


@pytest.mark.parametrize(
    "message, code",
    [
        ("where can I fly my drone", "2.400"),
        ("my laptop cannot connect to wifi", "2.204"),
        ("which lab has virtual reality", "2.605"),
    ],
)
def test_descriptions_are_a_backup_without_the_llm(message, code):
    reply = make_dialog().answer(1, message)
    assert code in [c.data for c in reply.choices]
    assert not reply.sure  # so the LLM is still asked first


def test_the_backup_offers_nothing_for_an_unknown_topic_or_number():
    for message in ("what is the capital of France", "think tank 99", "2.999"):
        assert not make_dialog().answer(1, message).choices


# Whole buildings


@pytest.mark.parametrize(
    "message, number",
    [
        ("building 1", "1"),
        ("where is building 2?", "2"),
        ("what's in building 3", "3"),
        ("blk 5", "5"),
        ("building2", "2"),
        ("buidling 1", "1"),
        ("building 61", "61"),
        ("block 61", "61"),
        ("Sports and Recreation Centre", "61"),
        ("sports & recreational center", "61"),
        ("where is the sports centre", "61"),
        ("SRC", "61"),
    ],
)
def test_a_whole_building_is_a_place(message, number):
    reply = make_dialog().answer(1, message)
    building = next(b for b in load_whole_buildings() if b.number == number)
    assert reply.sure and reply.pin.name == building.name and building.about in reply.text
    assert f"Which place in {building.short} are you looking for?" in reply.text
    assert reply.choices[0].data.startswith(f"in:{number}:")


def test_every_place_in_a_building_can_be_reached_with_its_buttons():
    dialog = make_dialog()
    for building in load_whole_buildings():
        reached = set()
        for level in dialog.answer(1, building.name).choices:
            inside = dialog.pick(1, level.data)
            assert inside.title == f"{building.short}, {level.label}"
            for choice in inside.choices:
                assert len(choice.data.encode()) <= 64
                reply = dialog.pick(1, choice.data)
                assert reply.place or reply.pin, choice
                reached.add(choice.data)
        assert {p.code for p in PLACES if p.building == building.number} <= reached
    assert {"food:SUTD Canteen", "food:Gomgom"} <= {
        c.data for level in (1, 2) for c in dialog.pick(1, f"in:2:{level}").choices
    }


@pytest.mark.parametrize("message", ["building 1 level 3", "level 3 of building 1"])
def test_one_level_of_a_building(message):
    reply = make_dialog().answer(1, message)
    assert reply.text.startswith("Building 1, Level 3\n") and len(reply.choices) == 11
    assert "1.308" in [c.data for c in reply.choices]


def test_a_level_without_places_offers_the_others():
    reply = make_dialog().answer(1, "building 5 level 6")
    assert "I don't know of any places there. Building 5 has 6 levels." in reply.text
    assert [c.label for c in reply.choices] == ["Level 1", "Level 2", "Level 3", "Level 4"]


@pytest.mark.parametrize(
    "message, expected",
    [
        ("block 55", "Hostel Block 55"),
        ("block 61 drop off", "Block 61 Drop-off Point"),
        ("campus centre", "Campus Centre"),
    ],
)
def test_places_that_sound_like_a_building_are_still_found(message, expected):
    assert make_dialog().answer(1, message).place.name == expected


def test_what_a_building_is_said_to_have_is_there():
    text = {b.number: b.about for b in load_whole_buildings()}
    for kind in ("Think Tank", "Cohort Classroom", "Lecture Theatre", "Dance Studio"):
        for number, about in text.items():
            inside = [p.name for p in PLACES if p.building == number and p.name.startswith(kind)]
            if inside:
                *_, said = name_all(inside).partition(f"{kind} ")
                assert f"{kind}s {said}" in about, (number, name_all(inside))


def test_the_sports_centre_is_somewhere_to_look_around():
    reply = make_dialog().answer(1, "food near the sports centre")
    assert reply.text.startswith("Closest to Building 61 (Food)")
