"""Telegram front end: commands, buttons, photos and map links."""

import asyncio
import logging
import os
import re
from html import escape, unescape

import httpx
from telegram import (
    BotCommand,
    InlineKeyboardButton,
    InlineKeyboardMarkup,
    InputMediaPhoto,
    KeyboardButton,
    LinkPreviewOptions,
    ReplyKeyboardMarkup,
    Update,
)
from telegram.constants import MessageLimit, ParseMode
from telegram.error import BadRequest, TelegramError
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
from sam.campus import about_html
from sam.dialog import HELP, Pin, Reply
from sam.photos import BUILDING, Photo, Photos

log = logging.getLogger("sam")

WELCOME = """Hi{name}, I'm SAM v2. Welcome! 👋

SAM stands for SUTD Assistive Maps. I'm here to help you find your way around SUTD: rooms, labs, \
lecture theatres and the nearest lift. Just ask the way you'd ask a friend, like "where is \
the library?"

I can also help with:
🗺️ /about: campus map, and how to read a room code
🚌 /buses: bus arrival times
🚏 /busstops: one bus stop, with a map
🚇 /trains: Upper Changi MRT train times
🌦️ /weather: weather forecast
🍽️ /food: places to eat
🖨️ /printing: where to print, and the cash machine
💡 /suggest: share an idea, or report a mistake

You can write in English, 中文, Bahasa Melayu, தமிழ் or another language.

Send /help for example questions.

I'm a student project, not an official SUTD service.

Check out the source code here:
https://github.com/WindJammer6/38.-SUTDAssistiveMaps_v2"""

# Telegram's Menu button lists these, in this order.
COMMANDS = {
    "start": "Meet SAM v2",
    "help": "All commands, with example questions",
    "about": "🗺️ Campus map, and how to read a room code",
    "buses": "🚌 Bus arrival times around SUTD",
    "busstops": "🚏 Pick a bus stop for its times and map",
    "trains": "🚇 Upper Changi MRT train times",
    "weather": "🌦️ Weather forecast for the next 2 hours",
    "food": "🍽️ Places to eat on campus",
    "printing": "🖨️ Where to print or get cash on campus",
    "suggest": "💡 Share an idea, or report a mistake",
}

SUGGEST = """💡 Got an idea, or found a mistake?

Please PM the author, @Jetwei, on Telegram. I can't pass messages on myself, so anything you type \
here won't reach them.

If I got something wrong, tell them what you asked and what I said.

Thank you for helping to make SAM better! 🙏"""

# Lines that start with one of these are headings, so they are shown in bold.
HEADING = re.compile(r"^(?:🚌|🚏|🚇|📅|🗓|🍽|🍴|🖨|📄|🏧|⛈|🌧|🌫|💨|⛅|☁|🌙|☀|💡).*$", re.M)

PHOTOS = Photos()
PHOTO_CREDITS = (
    "https://github.com/WindJammer6/38.-SUTDAssistiveMaps_v2/blob/main/data/README.md#photo-credits"
)
# Telegram keeps each photo after the first time, so SAM can send its short ID instead of the file.
_sent_photos: dict[str, str] = {}


def map_link(pin: Pin) -> str:
    return f"https://www.google.com/maps/search/?api=1&query={pin.lat},{pin.lng}"


def username(update: Update) -> str | None:
    """Such as "@sam". Not everyone has one."""
    user = update.effective_user
    return f"@{user.username}" if user and user.username else None


def with_map_link(text: str, pin: Pin) -> str:
    """The reply as HTML, with the address linked to the map."""
    text, address = escape(text), escape(pin.address)
    link = f'<a href="{escape(map_link(pin))}">{address}</a>'
    if address in text:
        return text.replace(address, link, 1)
    return f"{text}\n\nMap: {link}"


def with_bold_name(html: str, name: str) -> str:
    """The place's name in bold: the line with only its name, or else where it is first named."""
    name = re.escape(escape(name))
    html, found = re.subn(rf"^{name}$", r"<b>\g<0></b>", html, count=1, flags=re.M)
    if found or "<b>" in html:  # a heading, such as a bus stop's, is bold already
        return html
    return re.sub(rf"(?<!\w){name}(?!\w)", r"<b>\g<0></b>", html, count=1, flags=re.I | re.A)


def photo_note(pin: Pin) -> str:
    building = f"Building {BUILDING.search(pin.address)[1]}"
    return f"The photo shows {building}, not the exact spot."


async def send_photos(bot, chat_id: int, photos: list[Photo], caption: str, keyboard=None) -> bool:
    """False if Telegram won't take them, so the caller can send a map pin instead."""
    # Telegram counts only the text people see, not the links.
    if len(unescape(re.sub(r"<[^>]+>", "", caption))) > MessageLimit.CAPTION_LENGTH:
        return False
    html = ParseMode.HTML
    captions = [caption] + [None] * (len(photos) - 1)
    saved = [_sent_photos.get(p.file) for p in photos]
    for pictures in (saved, [None] * len(photos)):
        pictures = [i or p.path.read_bytes() for i, p in zip(pictures, photos, strict=True)]
        try:
            if len(photos) == 1:
                sent = [
                    await bot.send_photo(
                        chat_id,
                        pictures[0],
                        filename=photos[0].file,
                        caption=caption,
                        parse_mode=html,
                        reply_markup=keyboard,
                    )
                ]
            else:  # an album shows its first caption below all the photos
                album = [
                    InputMediaPhoto(picture, caption, html, filename=photo.file)
                    for picture, photo, caption in zip(pictures, photos, captions, strict=True)
                ]
                sent = await bot.send_media_group(chat_id, album)
        except BadRequest as error:
            log.warning("Telegram refused %s: %s", ", ".join(p.file for p in photos), error)
            continue
        for photo, message in zip(photos, sent, strict=True):
            _sent_photos[photo.file] = message.photo[-1].file_id
        return True
    return False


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
    pin, names = reply.pin, [reply.pin.name] if reply.pin else []
    if reply.place:
        place = reply.place
        pin, names = Pin(place.name, place.where, place.lat, place.lng), [*place.codes, place.name]
    text = with_map_link(reply.text, pin) if pin else escape(reply.text, quote=False)
    text = HEADING.sub(r"<b>\g<0></b>", text)
    if title := pin.name if pin else reply.title:
        text = with_bold_name(text, title)
    photos, exact = PHOTOS.find(pin.address, *names) if pin else ([], False)
    sent = False
    if keyboard and exact and len(photos) > 1:
        # Telegram doesn't allow buttons under an album, so they go in a message after it.
        sent = await send_photos(context.bot, chat_id, photos, "")
    elif photos:
        photos = photos[:1] if keyboard else photos
        caption = text if exact else f"{text}\n\n{photo_note(pin)}"
        if await send_photos(context.bot, chat_id, photos, caption, keyboard):
            return
    await context.bot.send_message(
        chat_id,
        text,
        parse_mode=ParseMode.HTML,
        reply_markup=keyboard,
        link_preview_options=LinkPreviewOptions(is_disabled=True),
    )
    if pin and not sent:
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
        user = update.effective_user
        name = username(update) or (user.first_name if user else "")
        await send(update, context, Reply(WELCOME.format(name=f" {name}" if name else "")))

    async def on_help(update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
        commands = "\n".join(f"/{name}: {about}" for name, about in COMMANDS.items())
        await send(update, context, Reply(f"{HELP}\n\nCommands:\n{commands}"))

    async def on_about(update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
        chat_id, photos = update.effective_chat.id, PHOTOS.album("about")
        text = f'{about_html()}\n\n<a href="{PHOTO_CREDITS}">Map credits</a>'
        if not await send_photos(context.bot, chat_id, photos, text):
            await context.bot.send_message(
                chat_id,
                text,
                parse_mode=ParseMode.HTML,
                reply_markup=None,
                link_preview_options=LinkPreviewOptions(is_disabled=True),
            )

    async def on_suggest(update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
        await send(update, context, Reply(SUGGEST))

    async def answer(update: Update, context: ContextTypes.DEFAULT_TYPE, question: str) -> None:
        # A thread, because bus and rain answers wait on the network.
        reply = await asyncio.to_thread(
            sam.answer, update.effective_chat.id, question, username(update)
        )
        await send(update, context, reply)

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
        await answer(update, context, " ".join(["printing", *(context.args or ["cash"])]))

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
    # Telegram can take a while to confirm a photo. Giving up at the usual 5 seconds would tell the
    # user that something went wrong, just before the photo arrives.
    transport = httpx.AsyncHTTPTransport(retries=3)
    request = HTTPXRequest(read_timeout=30, httpx_kwargs={"transport": transport})
    app = Application.builder().token(token).request(request).post_init(set_menu).build()
    app.add_handler(CommandHandler("start", on_start))
    app.add_handler(CommandHandler("help", on_help))
    app.add_handler(CommandHandler("about", on_about))
    app.add_handler(CommandHandler("buses", on_buses))
    app.add_handler(CommandHandler("busstops", on_busstops))
    app.add_handler(CommandHandler("trains", on_trains))
    app.add_handler(CommandHandler("weather", on_weather))
    app.add_handler(CommandHandler("food", on_food))
    app.add_handler(CommandHandler("printing", on_printing))
    app.add_handler(CommandHandler("suggest", on_suggest))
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
