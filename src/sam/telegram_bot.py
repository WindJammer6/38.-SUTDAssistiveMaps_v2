"""Telegram front end, using long polling."""

import asyncio
import logging
import os

import httpx
from telegram import (
    BotCommand,
    InlineKeyboardButton,
    InlineKeyboardMarkup,
    KeyboardButton,
    LinkPreviewOptions,
    ReplyKeyboardMarkup,
    Update,
)
from telegram.error import TelegramError
from telegram.ext import (
    Application,
    CallbackQueryHandler,
    CommandHandler,
    ContextTypes,
    MessageHandler,
    filters,
)
from telegram.request import HTTPXRequest

from sam.assistant import Assistant, build_assistant
from sam.dialog import HELP, Pin, Reply

log = logging.getLogger("sam")

WELCOME = """Hi, I'm SAM v2. Welcome!

SAM stands for SUTD Assistive Maps. I'm here to help you find your way around SUTD: rooms, labs, \
lecture theatres and the nearest lift. Just ask the way you'd ask a friend, like "where is \
the library?"

I can also help with:
/buses: bus arrival times
/busstops: one bus stop, with a map pin
/trains: Upper Changi MRT train times
/weather: weather forecast
/food: places to eat
/printing: where to print

Send /help for example questions.

I'm a student project, not an official SUTD service.

Check out the source code here:
https://github.com/WindJammer6/38.-SUTDAssistiveMaps_v2"""

# Telegram's Menu button lists these, in this order.
COMMANDS = {
    "start": "Meet SAM v2",
    "help": "All commands, with example questions",
    "buses": "Bus arrival times around SUTD",
    "busstops": "Pick a bus stop for its times and map pin",
    "trains": "Upper Changi MRT train times",
    "weather": "Weather forecast for the next 2 hours",
    "food": "Places to eat on campus",
    "printing": "Where to print on campus",
}


async def send(update: Update, context: ContextTypes.DEFAULT_TYPE, reply: Reply) -> None:
    chat_id = update.effective_chat.id
    keyboard = None
    if reply.choices:
        buttons = [InlineKeyboardButton(c.label, callback_data=c.data) for c in reply.choices]
        width = 2 if all(len(c.label) <= 16 for c in reply.choices) else 1
        keyboard = InlineKeyboardMarkup(
            [buttons[i : i + width] for i in range(0, len(buttons), width)]
        )
    elif reply.ask_location and update.effective_chat.type == "private":
        # Telegram only allows this button in private chats.
        keyboard = ReplyKeyboardMarkup(
            [[KeyboardButton("Share my location", request_location=True)]],
            resize_keyboard=True,
            one_time_keyboard=True,
        )
    await context.bot.send_message(
        chat_id,
        reply.text,
        reply_markup=keyboard,
        link_preview_options=LinkPreviewOptions(is_disabled=True),
    )
    pin, place = reply.pin, reply.place
    if place:
        address = place.note or f"SUTD {place.where}"
        pin = Pin(place.name, address, place.lat, place.lng)
    if pin:
        await context.bot.send_venue(
            chat_id,
            latitude=pin.lat,
            longitude=pin.lng,
            title=pin.name,
            address=pin.address,
        )


async def set_menu(app: Application) -> None:
    try:
        await app.bot.set_my_commands([BotCommand(*item) for item in COMMANDS.items()])
    except TelegramError as error:  # the bot works without its menu
        log.warning("Couldn't set the command menu: %s", type(error).__name__)


def build_app(token: str, sam: Assistant) -> Application:
    async def on_start(update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
        await send(update, context, Reply(WELCOME))

    async def on_help(update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
        commands = "\n".join(f"/{name}: {about}" for name, about in COMMANDS.items())
        await send(update, context, Reply(f"{HELP}\n\nCommands:\n{commands}"))

    async def answer(update: Update, context: ContextTypes.DEFAULT_TYPE, question: str) -> None:
        # A thread, because bus and rain answers wait on the network.
        await send(
            update, context, await asyncio.to_thread(sam.answer, update.effective_chat.id, question)
        )

    async def on_text(update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
        await answer(update, context, update.effective_message.text)

    # Words after a command narrow it down: "/buses 24", "/food halal".
    async def on_buses(update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
        await answer(update, context, " ".join(["bus", *context.args]))

    async def on_trains(update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
        await answer(update, context, " ".join(["train", *context.args]))

    async def on_weather(update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
        await answer(update, context, "weather")

    async def on_food(update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
        await answer(update, context, " ".join(["food", *context.args]))

    async def on_printing(update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
        await answer(update, context, " ".join(["printing", *context.args]))

    async def on_busstops(update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
        await send(update, context, sam.bus_stops())

    async def on_button(update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
        await update.callback_query.answer()
        reply = await asyncio.to_thread(
            sam.pick, update.effective_chat.id, update.callback_query.data
        )
        await send(update, context, reply)

    async def on_location(update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
        location = update.effective_message.location
        await send(update, context, sam.locate(location.latitude, location.longitude))

    async def on_other(update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
        await send(update, context, Reply("I can only read text and locations."))

    async def on_error(update: object, context: ContextTypes.DEFAULT_TYPE) -> None:
        log.error("Update failed", exc_info=context.error)
        if isinstance(update, Update) and update.effective_chat:
            await send(update, context, Reply("Something went wrong on my side. Please try again."))

    # Tries again only if the connection never opened, so nothing can be sent twice.
    request = HTTPXRequest(httpx_kwargs={"transport": httpx.AsyncHTTPTransport(retries=3)})
    app = Application.builder().token(token).request(request).post_init(set_menu).build()
    app.add_handler(CommandHandler("start", on_start))
    app.add_handler(CommandHandler("help", on_help))
    app.add_handler(CommandHandler("buses", on_buses))
    app.add_handler(CommandHandler("busstops", on_busstops))
    app.add_handler(CommandHandler("trains", on_trains))
    app.add_handler(CommandHandler("weather", on_weather))
    app.add_handler(CommandHandler("food", on_food))
    app.add_handler(CommandHandler("printing", on_printing))
    app.add_handler(MessageHandler(filters.COMMAND, on_help))  # unknown commands
    app.add_handler(MessageHandler(filters.TEXT, on_text))
    app.add_handler(CallbackQueryHandler(on_button))
    # A live location keeps sending edits; answer only the first message.
    new = filters.UpdateType.MESSAGE
    app.add_handler(MessageHandler(new & filters.LOCATION, on_location))
    app.add_handler(MessageHandler(new & ~filters.StatusUpdate.ALL & ~filters.LOCATION, on_other))
    app.add_error_handler(on_error)
    return app


def main() -> None:
    logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(name)s %(message)s")
    logging.getLogger("httpx").setLevel(logging.WARNING)  # its INFO lines contain the token
    token = os.environ.get("TELEGRAM_BOT_TOKEN")
    if not token:
        raise SystemExit("Set TELEGRAM_BOT_TOKEN first. See README.md.")
    sam = build_assistant()
    log.info("Live bus times: %s", "on" if os.environ.get("LTA_ACCOUNT_KEY") else "off")
    log.info("LLM agent: %s", os.environ["LLM_MODEL"] if sam.has_agent else "off")
    build_app(token, sam).run_polling()


if __name__ == "__main__":
    main()
