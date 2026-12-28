"""Many of these cases are real failures observed in the original SAM."""

import asyncio
from types import SimpleNamespace
from unittest.mock import AsyncMock

import pytest
from fakes import make_dialog
from telegram import Chat, Message, Update, User

from sam.dialog import MEMORY_SECONDS
from sam.directory import load_places
from sam.search import CampusSearch, Kind
from sam.telegram_bot import build_app, send

SEARCH = CampusSearch(load_places())


@pytest.fixture
def clock():
    return SimpleNamespace(now=1000.0)


@pytest.fixture
def dialog(clock):
    return make_dialog(clock=lambda: clock.now)


@pytest.mark.parametrize(
    "query, code",
    [
        ("Think Tank 20", "2.305"),
        ("think tank 20", "2.305"),
        ("TT20", "2.305"),
        ("tt 20", "2.305"),
        ("2.305", "2.305"),
        ("Where is 2.305?", "2.305"),
        ("Hi Sam, can you tell me where Think Tank 20 is please", "2.305"),
        ("Think Tnak 20", "2.305"),
        ("libary", "Library"),
        ("Librarry", "Library"),
        ("where's the library?", "Library"),
        ("1.101", "Library"),
        ("LT5", "2.505"),
        ("think tank 11", "1.503"),
        ("gym", "61.103"),
        ("ISTD", "1.502"),
        ("wee hur", "1.309"),
        ("Sports Hall 2", "61.106"),
        ("ISH 2", "61.106"),
        ("ish 1", "61.105"),
        ("security", "5.109"),
        ("which floor is the gym on", "61.103"),
        ("which building is TT20 in", "2.305"),
        ("2.410a think", None),
    ],
)
def test_finds_the_right_place(query, code):
    result = SEARCH.search(query)
    if code is None:
        assert result.kind is not Kind.FOUND
    else:
        assert result.kind is Kind.FOUND, result
        assert result.places[0].code == code


@pytest.mark.parametrize(
    "query",
    [
        "zzqxvkmn",
        "foobarqux",
        "2.999",
        "Think Tank 999",
        "I do not want the library",
        "I don't need printing",
        "Im looking for a security guard",
        "what's near the library",
        "library and canteen",
        "Where can I print?",
        "food",
        "hello",
        "How do you work?",
        "",
        "🙂",
    ],
)
def test_never_answers_confidently_when_unsure(query):
    assert SEARCH.search(query).kind is not Kind.FOUND


def test_every_place_is_found_by_its_code_and_name():
    for place in SEARCH.places:
        if place.has_room_code:
            assert SEARCH.search(place.code).places == (place,)
        assert place in SEARCH.search(place.name).places, place


def test_shared_names_offer_a_choice():
    result = SEARCH.search("office of housing")
    assert result.kind is Kind.CHOICES
    assert {p.code for p in result.places} == {"61.208", "59.191"}


def test_two_places_in_one_message():
    result = SEARCH.search("library and gym")
    assert result.kind is Kind.CHOICES
    assert [p.code for p in result.places] == ["Library", "61.103"]


def test_building_and_level_filters():
    result = SEARCH.search("think tanks in building 2 level 3")
    assert {p.code for p in result.places} == {"2.304", "2.305", "2.310", "2.311"}


def test_security_guard_suggests_the_control_room():
    result = SEARCH.search("Im looking for a security guard")
    assert result.kind is Kind.SUGGESTIONS
    assert [p.code for p in result.places] == ["5.109"]


def test_short_words_are_not_repaired_into_suggestions():
    found = SEARCH.search("bus stop").places  # not "shop"
    names = ["One Stop Centre", "Changi Business Park Bus Terminal"]
    assert sorted(p.name for p in found) == sorted(names)


def test_wrong_number_explains_the_range(dialog):
    assert "don't know of a Think Tank 999" in dialog.answer(1, "Think Tank 999").text


def test_follow_up_uses_the_last_place(dialog):
    dialog.answer(1, "library")
    assert dialog.answer(1, "Which floor is it on?").text == "Library is on Level 1 of Building 1."


def test_follow_up_is_per_chat_and_expires(dialog, clock):
    dialog.answer(1, "library")
    assert "Which place" in dialog.answer(2, "Which floor is it on?").text
    clock.now += MEMORY_SECONDS + 1
    assert "Which place" in dialog.answer(1, "Which floor is it on?").text


def test_failed_search_clears_the_last_place(dialog):
    dialog.answer(1, "library")
    dialog.answer(1, "zzqxvkmn")
    assert "Which place" in dialog.answer(1, "Which floor is it on?").text


def test_naming_a_place_is_not_a_follow_up(dialog):
    dialog.answer(1, "library")
    assert "Think Tank 20" in dialog.answer(1, "which floor is think tank 20 on").text


def fake_context():
    return SimpleNamespace(
        bot=SimpleNamespace(
            send_message=AsyncMock(), send_venue=AsyncMock(), send_photo=AsyncMock()
        )
    )


def test_telegram_sends_a_place(dialog):
    update = SimpleNamespace(effective_chat=SimpleNamespace(id=7))
    context = fake_context()
    asyncio.run(send(update, context, dialog.answer(7, "2.303")))
    assert "Room 2.303" in context.bot.send_photo.call_args.kwargs["caption"]


def test_telegram_buttons_lead_to_a_place(dialog):
    update = SimpleNamespace(effective_chat=SimpleNamespace(id=7))
    context = fake_context()
    asyncio.run(send(update, context, dialog.answer(7, "office of housing")))
    rows = context.bot.send_message.call_args.kwargs["reply_markup"].inline_keyboard
    assert dialog.pick(7, rows[0][0].callback_data).place.name == "Office of Housing"
    context.bot.send_venue.assert_not_called()


def test_button_data_fits_telegrams_limit():
    assert all(len(p.code.encode()) <= 64 for p in SEARCH.places)


def test_text_and_attachments_reach_different_handlers(dialog):
    app = build_app("123:fake", dialog)

    def handler_for(**content):
        message = Message(1, None, Chat(7, "private"), from_user=User(7, "T", False), **content)
        update = Update(1, message=message)
        return next(h for h in app.handlers[0] if h.check_update(update)).callback.__name__

    assert handler_for(text="library") == "on_text"
    assert handler_for(caption="library") == "on_other"
