"""Near me and professor search."""

import asyncio
import json
from types import SimpleNamespace
from unittest.mock import AsyncMock

import pytest
from fakes import make_dialog
from telegram import Chat, Location, Message, ReplyKeyboardMarkup, Update, User

from sam.directory import load_places
from sam.nearby import distance, nearest
from sam.professors import Professor, ProfessorSearch, load_professors
from sam.search import CampusSearch
from sam.telegram_bot import build_app, send

SEARCH = CampusSearch(load_places())
TT20 = SEARCH.get("2.305")


@pytest.fixture
def dialog():
    return make_dialog()


def test_greetings_get_help_but_real_questions_do_not(dialog):
    assert "Send me a place" in dialog.answer(1, "Hi!").text
    assert dialog.answer(1, "hi sam, where is the library").place.code == "Library"


# Near me


def test_distance_is_in_metres():
    # A thousandth of a degree of latitude is about 111 m.
    assert distance(TT20.lat - 0.001, TT20.lng, TT20) == pytest.approx(111, abs=1)
    assert distance(TT20.lat, TT20.lng - 0.001, TT20) == pytest.approx(111, abs=1)


def test_nearest_is_sorted_and_filtered():
    found = nearest(SEARCH.places, TT20.lat, TT20.lng, "Think Tank")
    assert len(found) == 5
    assert found[0][0] == 0
    assert found == sorted(found, key=lambda pair: pair[0])
    assert {p.type for _, p in found} == {"Think Tank"}


@pytest.mark.parametrize(
    "message",
    [
        "near me",
        "What's near me?",
        "nearest think tank",
        "any labs nearby?",
        "closest gym to me",
        "food near me",
        "nearest bus stop",
    ],
)
def test_near_me_asks_for_a_location(dialog, message):
    assert dialog.answer(1, message).ask_location


@pytest.mark.parametrize(
    "message",
    [
        "what's near the library",
        "nearest lift to the library",
        "library",
        "not near me",
        "print near me",
    ],
)
def test_other_questions_do_not_ask_for_a_location(dialog, message):
    assert not dialog.answer(1, message).ask_location


def test_nearest_lift_is_still_a_follow_up(dialog):
    dialog.answer(1, "TT20")
    assert "Lift Lobby F" in dialog.answer(1, "where is the nearest lift").text


def test_location_then_type_then_place(dialog):
    types = dialog.locate(TT20.lat, TT20.lng)
    button = next(c for c in types.choices if c.label == "Think Tank")
    listed = dialog.pick(1, button.data)
    assert "Think Tank 20 (2.305): Building 2, Level 3, about 10 m" in listed.text
    assert "straight lines" in listed.text
    assert dialog.pick(1, "2.305").place == TT20


def test_every_type_button_works_and_fits_telegrams_limit(dialog):
    for choice in dialog.locate(TT20.lat, TT20.lng).choices:
        assert len(choice.data.encode()) <= 64
        assert dialog.pick(1, choice.data).choices


@pytest.mark.parametrize(
    "message",
    [
        "Nearest think tank to think tank 1",
        "closest think tank to TT1?",
        "think tanks near 1.308",
        "I'm at TT1, where is the nearest think tank",
        "i am at TT1. nearest think tank?",
        "from TT1, which is the closest think tank",
        "my class is at 1.308, any think tanks close by?",
        "where's the nearest think tank if I'm in TT1",
        "TT1 nearest think tank",
        "which think tank is closest to TT1",
        "nearest TT to TT1",
    ],
)
def test_nearest_of_a_type_to_a_place(dialog, message):
    reply = dialog.answer(1, message)
    assert reply.sure and [c.label for c in reply.choices][0] == "Think Tank 2 (Wee Hur) (1.309)"
    assert "1.308" not in [c.data for c in reply.choices]
    assert dialog.pick(1, reply.choices[0].data).place.code == "1.309"


def test_a_room_floors_away_is_not_the_nearest(dialog):
    reply = dialog.answer(1, "is there a lab near the physics lab")
    first = dialog.search.get(reply.choices[0].data)
    assert (first.building, first.floor, first.type) == ("2", 4, "Lab")


def test_near_a_place_understands_lifts_and_anything(dialog):
    assert "Lift Lobby C" in dialog.answer(1, "nearest lift to the library").text
    assert len(dialog.answer(1, "what is near the library").choices) == 5


@pytest.mark.parametrize(
    "message, first",
    [
        ("nearest think tank to gomgom", "2.203"),  # a food outlet
        ("nearest think tank to the canteen", "2.201"),
        ("nearest classroom to TT1", "1.407"),
        ("closest capstone room to 1.411", "1.412"),
        ("nearest gym to hostel block 55", "61.103"),
        ("nearest meeting room to TT1", "1.507"),
        ("what's nearby TT20", "2.304"),
        ("nearest places to TT20", "2.304"),
        ("think tanks near building 2", "2.514"),
        ("nearest food to TT1", "food:Gomgom"),
        ("I'm at the library, where's the nearest food", "food:Hafu"),
        ("nearest bus stop to gomgom", "stop:96049"),
    ],
)
def test_many_kinds_of_start_and_target(dialog, message, first):
    reply = dialog.answer(1, message)
    assert reply.sure and reply.choices[0].data == first


def test_nearest_to_the_last_place(dialog):
    dialog.answer(1, "TT1")
    for _ in range(2):  # and again, straight after a list
        assert "Closest to Think Tank 1 (1.308)" in dialog.answer(1, "nearest lab to it").text
    assert "Closest to" not in dialog.answer(2, "nearest lab to it").text  # another chat


def test_floors_are_counted_and_shown(dialog):
    text = dialog.answer(1, "nearest think tank to TT1").text
    assert "3. Think Tank 6 (1.408): Building 1, Level 4 (1 floor up), about 10 m" in text
    assert (
        "floor"
        not in dialog.answer(1, "nearest think tank to the swimming pool").text.split("\n\n")[0]
    )  # floors of different buildings aren't compared


def test_an_unclear_start_is_asked_about(dialog):
    reply = dialog.answer(1, "nearest think tank to the office of housing")
    assert [c.data.split(":")[1] for c in reply.choices] == ["61.208", "59.191"]
    picked = dialog.pick(1, reply.choices[1].data)
    assert picked.text.startswith("Closest to Office of Housing (59.191)")
    assert "Think Tank" in picked.choices[0].label


def test_a_place_on_two_levels_counts_floors_from_the_closer_one(dialog):
    text = dialog.answer(1, "nearest think tank to the auditorium").text
    assert text.startswith("Closest to Auditorium (2.101, 2.302), Building 2, Levels 1 and 3")
    assert "Think Tank 20 (2.305): Building 2, Level 3, about" in text
    assert "Think Tank 16 (2.201): Building 2, Level 2 (1 floor" in text or "2.201" not in text
    reply = dialog.answer(1, "what's the nearest food to the auditorium in building 2")
    assert reply.choices[0].label == "SUTD Canteen"


def test_how_far_and_the_station(dialog):
    assert "about 90 m apart" in dialog.answer(1, "how far is TT1 from TT20").text
    reply = dialog.answer(1, "nearest mrt to TT1")
    assert "Upper Changi MRT is about" in reply.text and reply.pin
    assert dialog.answer(1, "think tanks near the MRT").choices


@pytest.mark.parametrize(
    "message, unknown",
    [
        ("quiet think tank near the library", "quiet think tank"),
        ("nearest vending machine to TT1", "vending machine"),
    ],
)
def test_an_unclear_nearest_question_is_left_to_the_llm(dialog, message, unknown):
    reply = dialog.answer(1, message)
    assert not reply.sure
    assert f'"{unknown}"' in reply.text and len(reply.choices) == 5  # if there is no LLM


@pytest.mark.parametrize("message", ["nearest think tank", "nearest think tank to me", "near here"])
def test_without_a_start_it_is_about_you(dialog, message):
    dialog.answer(1, "TT1")
    assert "Closest to" not in dialog.answer(1, message).text
    assert dialog.answer(1, "nearest think tank to here").ask_location


def test_approximate_positions_are_marked(dialog):
    library = SEARCH.get("Library")
    text = dialog.pick(1, f"near:Facility:{library.lat:.5f},{library.lng:.5f}").text
    line = next(line for line in text.splitlines() if "Library:" in line)
    assert line.endswith("position approximate")


def test_far_from_campus(dialog):
    reply = dialog.locate(1.2966, 103.7764)
    assert "km from campus" in reply.text
    assert not reply.choices


def test_unknown_type_button_is_refused(dialog):
    assert "expired" in dialog.pick(1, "near:Pool:1.34000,103.96000").text


def test_location_is_not_kept(dialog):
    before = dict(vars(dialog))
    dialog.pick(1, dialog.locate(TT20.lat, TT20.lng).choices[0].data)
    assert vars(dialog) == before
    assert not dialog._last


# Professor search


@pytest.mark.parametrize(
    "message",
    [
        "prof ada sample",
        "Where is Prof Ada Sample's office?",
        "professor ada",
        "Ada Sample",
        "ada",
        "istd prof ada",
    ],
)
def test_finds_a_professor(dialog, message):
    text = dialog.answer(1, message).text
    assert text.startswith("Sample data")
    assert "Office: SAMPLE-01" in text


def test_shared_surname_asks_which(dialog):
    reply = dialog.answer(1, "prof sample")
    assert [c.label for c in reply.choices] == ["Ada Sample (ISTD)", "Ben Sample (EPD)"]
    assert "SAMPLE-02" in dialog.pick(1, reply.choices[1].data).text


def test_pillar_lists_people(dialog):
    labels = [c.label for c in dialog.answer(1, "istd professors").choices]
    assert labels == ["Ada Sample (ISTD)", "Farah Testcase (DAI, ISTD)"]


@pytest.mark.parametrize("message", ["prof chloe placeholdr", "prof ada smith", "prof testcse"])
def test_near_misses_ask_instead_of_answering(dialog, message):
    reply = dialog.answer(1, message)
    assert "Did you mean" in reply.text
    assert "Office" not in reply.text


@pytest.mark.parametrize(
    "message", ["prof zzqxvk", "professors", "epd prof ada", "I don't want prof sample", "prof"]
)
def test_never_names_an_office_when_unsure(dialog, message):
    assert "Office" not in dialog.answer(1, message).text


def test_every_professor_reply_is_labelled(dialog):
    for message in ("prof ada", "prof sample", "prof ad smith", "prof zzqxvk", "asd profs", "prof"):
        assert dialog.answer(1, message).text.startswith("Sample data"), message


def test_missing_office_says_so(dialog):
    assert "Office: not listed" in dialog.answer(1, "prof farah").text


def test_professor_search_does_not_capture_places(dialog):
    assert dialog.answer(1, "ISTD").place.code == "1.502"
    assert dialog.answer(1, "library").place.code == "Library"


def test_it_does_not_mean_an_earlier_room_after_a_professor(dialog):
    dialog.answer(1, "library")
    dialog.answer(1, "prof ada")
    assert "Which place" in dialog.answer(1, "which floor is it on").text


def test_real_records_show_their_source_and_a_pin():
    person = Professor("Test Person", "Professor", ("ISTD",), None, "2.305", "SUTD", "2026-12-23")
    reply = make_dialog(professors=ProfessorSearch([person])).answer(1, "prof test person")
    assert reply.place == TT20
    assert "From SUTD's site on 23 Dec 2026:\nSUTD" in reply.text
    assert "Sample data" not in reply.text


def test_real_records_need_a_checked_date(tmp_path):
    row = {"name": "A B", "title": "", "pillars": [], "email": None, "office": None}
    path = tmp_path / "people.json"
    path.write_text(json.dumps([{**row, "source": "SUTD", "checked_on": None}]), encoding="utf-8")
    with pytest.raises(ValueError, match="checked_on"):
        load_professors(path)


# Telegram


def handler_name(app, kind="message", **content):
    message = Message(1, None, Chat(7, "private"), from_user=User(7, "T", False), **content)
    update = Update(1, **{kind: message})
    handler = next((h for h in app.handlers[0] if h.check_update(update)), None)
    return handler and handler.callback.__name__


def test_live_location_edits_are_ignored(dialog):
    app = build_app("123:fake", dialog)
    location = Location(TT20.lng, TT20.lat)
    assert handler_name(app, location=location) == "on_location"
    assert handler_name(app, kind="edited_message", location=location) is None


@pytest.mark.parametrize("chat_type, has_button", [("private", True), ("group", False)])
def test_location_button_only_in_private_chats(dialog, chat_type, has_button):
    context = SimpleNamespace(bot=SimpleNamespace(send_message=AsyncMock()))
    update = SimpleNamespace(effective_chat=SimpleNamespace(id=7, type=chat_type))
    asyncio.run(send(update, context, dialog.answer(7, "near me")))
    markup = context.bot.send_message.call_args.kwargs["reply_markup"]
    assert isinstance(markup, ReplyKeyboardMarkup) is has_button
