"""The Telegram command menu."""

import asyncio
from datetime import datetime
from types import SimpleNamespace
from unittest.mock import AsyncMock

import pytest
from fakes import alerts_feed, bus, bus_feed, forecast_feed, make_dialog
from telegram import Chat, Message, MessageEntity, Update, User
from telegram.error import BadRequest, NetworkError

from sam.assistant import Assistant
from sam.dialog import HELP
from sam.telegram_bot import COMMANDS, build_app, set_menu


class NoAgent:
    def answer(self, question, background=""):
        raise AssertionError(f"The LLM was asked: {question}")


def run(text, send_photo=None, user=None):
    """Send a command through the real handlers and return what SAM sends back."""
    feed = bus_feed({"96449": {"20": [bus(120)]}, "96049": {"24": [bus(300)], "5": [bus(60)]}})
    rain = forecast_feed("Light Rain")
    sam = Assistant(make_dialog(rain=rain, buses=feed, alerts=alerts_feed()), NoAgent())
    app = build_app("123:fake", sam)
    command = MessageEntity(MessageEntity.BOT_COMMAND, 0, len(text.split()[0]))
    message = Message(
        1,
        datetime.now(),
        Chat(7, "private"),
        user or User(7, "Tan", False),
        text=text,
        entities=[command],
    )
    message.set_bot(SimpleNamespace(username="sam_test_bot"))
    update = Update(1, message=message)
    for handler in app.handlers[0]:
        match = handler.check_update(update)
        if match is not None and match is not False:
            break
    args = match[0] if isinstance(match, tuple) else []
    context = SimpleNamespace(args=args, bot=SimpleNamespace(send_message=AsyncMock()))
    context.bot.send_photo = send_photo or AsyncMock(side_effect=BadRequest("no"))
    asyncio.run(handler.callback(update, context))
    sent = context.bot.send_message.call_args
    if not sent:
        return None, None
    return sent.args[1], sent.kwargs["reply_markup"]


def test_start_introduces_sam_and_leaves_the_details_to_help():
    text, _ = run("/start")
    assert text.startswith("Hi Tan, I'm SAM v2.")  # no username, so the first name
    assert "SUTD Assistive Maps" in text
    assert "/help" in text and HELP not in text
    assert "source code here:\nhttps://github.com/WindJammer6/38.-SUTDAssistiveMaps_v2" in text


def test_start_greets_people_by_username():
    text, _ = run("/start", user=User(7, "<b>Tan", False, username="tan_wei"))
    assert text.startswith("Hi @tan_wei, I'm SAM v2.")
    text, _ = run("/start", user=User(7, "<b>Tan", False))
    assert text.startswith("Hi &lt;b&gt;Tan, I'm SAM v2.")  # a name can't break the message


def test_headings_are_bold():
    text, _ = run("/food")
    assert "<b>🍽️ Places to eat on campus</b>" in text and "<b>🍴 Luckin Coffee</b>" in text
    assert "\n📍 Building 2, Level 1" in text


def test_start_lists_each_feature_separately():
    text, _ = run("/start")
    assert all(f"/{name}: " in text for name in COMMANDS if name not in ("start", "help"))


def test_about_shows_the_campus_map_and_explains_room_codes():
    photo = AsyncMock(return_value=SimpleNamespace(photo=[SimpleNamespace(file_id="x")]))
    assert run("/about", photo) == (None, None)  # one picture, with the text under it
    assert photo.call_args.kwargs["filename"] == "campus_map.png"
    caption = photo.call_args.kwargs["caption"]
    assert "Building 5: <b>6&#160;floors</b>" in caption and "no Building 4" in caption
    assert "<b>2.410</b>\nBuilding 2 → Level 4 → Room 10" in caption and "#photo-credits" in caption


def test_about_still_answers_without_its_photos():
    text, _ = run("/about")
    assert "12&#160;floors" in text and "<b>2.410</b>\nBuilding 2" in text


def test_suggest_points_to_the_author():
    for command in ("/suggest", "/suggest add more jokes"):
        text, _ = run(command)
        assert "PM the author, @Jetwei," in text and "Thank you" in text
        assert "won't reach them" in text  # or people would think that SAM passed it on


def test_weather():
    for command in ("/weather", "/weather tomorrow"):
        text, _ = run(command)
        assert "light rain" in text.lower() and "Tampines" in text


def test_help_lists_every_command():
    text, _ = run("/help")
    assert HELP in text
    assert all(f"/{name}: {about}" in text for name, about in COMMANDS.items())


def test_buses_shows_every_stop_or_one_service():
    text, _ = run("/buses")
    assert "20 to" in text and "24 to" in text
    text, _ = run("/buses 24")
    assert "24 to" in text and "20 to" not in text


def test_busstops_offers_a_button_per_stop():
    text, markup = run("/busstops")
    buttons = [button for row in markup.inline_keyboard for button in row]
    assert text == "<b>🚏 Which bus stop?</b>"
    assert len(buttons) == 4
    for button in buttons:
        code = button.callback_data.removeprefix("stop:")
        assert code in make_dialog().pick(1, button.callback_data).text


@pytest.mark.parametrize(
    "command, heading", [("/food", "Places to eat"), ("/printing", "Printing and cash on campus")]
)
def test_food_and_printing(command, heading):
    assert heading in run(command)[0]
    assert heading in run(f"{command}@sam_test_bot")[0]  # how groups send it


def test_trains_shows_the_next_trains_or_the_first_and_last():
    assert "To Bukit Panjang: 2:" in run("/trains")[0]
    assert "Mon-Fri" in run("/trains last")[0]


def test_unknown_commands_get_help():
    assert "Commands:" in run("/timetable")[0]


def test_menu_matches_the_commands():
    app = SimpleNamespace(bot=SimpleNamespace(set_my_commands=AsyncMock()))
    asyncio.run(set_menu(app))
    sent = app.bot.set_my_commands.call_args.args[0]
    assert [c.command for c in sent] == list(COMMANDS)


def test_bot_starts_even_if_the_menu_cannot_be_set():
    failing = AsyncMock(side_effect=NetworkError("offline"))
    asyncio.run(set_menu(SimpleNamespace(bot=SimpleNamespace(set_my_commands=failing))))
