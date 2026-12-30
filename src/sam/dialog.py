"""Turns a message into a reply. Knows nothing about Telegram, so it is easy to test."""

import re
import time
from collections import Counter
from collections.abc import Callable, Iterable
from concurrent.futures import ThreadPoolExecutor
from dataclasses import dataclass, replace
from datetime import date, datetime, timedelta

from sam.around import BUS_STOP, FOOD, LIFT, STATION_KIND, Around, Start, Wanted
from sam.campus import WholeBuilding
from sam.directory import Place, join, load_places
from sam.live import (
    FORECAST_AREA,
    BusArrivals,
    FeedError,
    Forecast,
    RainForecast,
    StopTimes,
    TrainAlerts,
    clock_time,
    now_in_singapore,
    wait_text,
)
from sam.nearby import OFF_CAMPUS_METRES, distance, nearest, nearest_to
from sam.professors import (
    PILLARS,
    Professor,
    ProfessorSearch,
    directory_link,
    real_professors,
)
from sam.search import (
    NEGATION,
    PRONOUN,
    SERVICES,
    CampusSearch,
    Kind,
    Result,
    in_name_order,
    name_all,
    tokenize,
)
from sam.services import BusStop, Service, ServiceSearch, load_bus_stops, load_services
from sam.trains import TrainTimes

MEMORY_SECONDS = 10 * 60
MAX_BUTTONS = 8  # for guesses and offers
MAX_LIST = 40  # when every match is right. A longer list is split by building or level first
MIN_GROUP = 3  # fewer similar places than this are offered one by one

HELP = (
    "Send me a place, a room code or a type of room:\n"
    "• Think Tank 20, or TT20\n"
    "• 2.305\n"
    "• Building 2\n"
    "• think tanks in building 2\n\n"
    'After I find a place you can ask "which floor is it on?".\n\n'
    'Say "near me" or share your location to see what is close.\n'
    'Ask for "prof tan" or "ISTD professors" for SUTD\'s page about them.\n\n'
    'I also answer "bus 24", "next train", "weather", "food", "where can I print" and "ATM".'
)

# Only questions made entirely of these words count as follow-ups, so
# "which floor is the library on" is still a normal search.
FOLLOW_UP = re.compile(
    r"^(?:and |so |ok |okay )?(?:what|whats|which|where|wheres|how|is|on|the|nearest|closest|many|"
    r"people|does|do|can|it|its|that|there|in|at|to|room|number|code|"
    r"floor|level|building|block|lift|lobby|\s)+$"
)
TOPICS = {
    "floor": r"\b(floor|level)\b",
    "lift": r"\b(lift|lobby)\b",
    "building": r"\b(building|block)\b",
    "code": r"\b(room number|room code|code|which room|what room)\b",
}
# "nearest lift to the library" is about the library, not about you.
NEAR_ME = re.compile(
    r"\b(?:near|around|close to) me\b|\bnearby$|\b(?:nearest|closest)\b(?!.* to (?!me\b|here\b))"
)
NEAR_BUTTON = re.compile(r"near:([^:]+):(-?\d+\.\d+),(-?\d+\.\d+)")
# "think tanks near the library": about the surroundings, not the place itself.
AROUND = re.compile(r"\b(?:near|nearby|nearest|closest|close|around|beside)\b")
FROM_BUTTON = re.compile(r"from:([^:]+):(.*)")
ASK_BUTTON = "ask:"  # then a message to answer, as if the user had sent it
INSIDE_BUTTON = re.compile(r"in:(\d+):(\d+)")
ON_LEVEL = re.compile(r"Building (\d+), Level (\d+)")
# "What's at the library", but not "what level is the library on".
WHATS_THERE = re.compile(r"\b(?:whats?|tell|about|used)\b")
WHERE_IS_IT = re.compile(
    r"\b(?:floor|level|building|block|room|code|number|lift|lobby|way|location|directions?|where)\b"
)
HOW_FAR = re.compile(r"\b(?:how far|distance)\b")
STRAIGHT_LINES = "\nDistances are straight lines, so the walk is longer."
ANY_TYPE = "Anything"
EXTRA_TYPES = (FOOD, BUS_STOP)  # not campus rooms, so they have their own records
BUS = re.compile(r"\b(?:bus(?! terminal)|buses|leaving campus|leave campus)\b")
RAIN = re.compile(r"\b(?:rain|raining|rainy|weather|umbrella|forecast)\b")
TRAIN = re.compile(r"\b(?:mrt|trains?|downtown line|dtl)\b")
# Only messages made entirely of these words are about the trains themselves. "Lunch near the MRT"
# isn't, and neither is a train to a station on another line.
TRAIN_NAMES = re.compile(r"\b(?:downtown line|upper changi|bukit panjang|sungei bedok)\b")
# Just the station's name, so probably asking for the place as well as the trains.
STATION_NAME = re.compile(
    r"(?:the )?(?:upper changi(?: mrt| train)?(?: station| stn)?|(?:mrt|train) (?:station|stn))"
)
TRAIN_WORDS = set(
    "mrt train trains dtl dt34 station stn sutd expo xilin next first last earliest latest when "
    "whens what whats which time times timing timings timetable schedule is are the a an at in on "
    "of for from to towards beside near nearest closest me how do does i we you get go can tell "
    "show please there any another now today tonight tomorrow monday tuesday wednesday thursday "
    "friday saturday sunday weekday weekdays weekend weekends public holiday holidays night late "
    "where wheres down working running run delay delays delayed disruption disruptions disrupted "
    "breakdown broken fault status still open close start end stop until and or it "
    "often come comes coming frequency arrive arrives arriving arrival arrivals leave".split()
)
FIRST_LAST = re.compile(
    r"\b(?:first|last|earliest|latest|start|end|open|close|until|tomorrow|weekdays?|weekends?|"
    r"holidays?|\w+day(?<!today))\b"
)
# "Is Cheers open now?", "what time does Gomgom close"
OPENING = re.compile(r"\b(?:open|opens|opening|close|closes|closed|closing|hours?)\b")
OPENING_WORDS = re.compile(
    rf"{OPENING.pattern}|\b(?:times?|timings?|now|still|today|tonight|tomorrow|until|till|late|when|"
    r"yet|weekdays?|weekends?|(?:public )?holidays?|(?:mon|tues|wednes|thurs|fri|satur|sun)days?)\b"
)
HOURS_NOTE = "Hours can differ in vacations and on public holidays."
HALAL_NOTE = (
    "\nHalal details are as of 28 Dec 2026, from an SUTD student and SUTD's website. "
    "Please check with the stall."
)
HEADINGS = {"food": "🍽️ Places to eat on campus", "printing": "🖨️ Printing on campus"}
PRINTING_AND_CASH = "🖨️ Printing and cash on campus"
ICONS = {"food": "🍴", "printing": "📄", "cash": "🏧"}
# "More?" after a list.
MORE = re.compile(
    r"(?:(?:show|see|give|list|any|tell)(?: me)? )?(?:(?:the )?(?:more|rest|others?|all)|next)"
    r"(?: of them| results?| matches| ones| please| pls)*"
)
GREETING = re.compile(r"(?:hi|hello|hey|yo|good (?:morning|afternoon|evening))(?: there| sam)*")


@dataclass(frozen=True)
class Choice:
    label: str
    data: str  # comes back through Dialog.pick; Telegram allows 64 bytes


@dataclass(frozen=True)
class Pin:
    name: str
    address: str
    lat: float
    lng: float


@dataclass(frozen=True)
class Reply:
    text: str
    place: Place | None = None  # send its photo or a map pin
    pin: Pin | None = None  # or for something that isn't a campus place
    choices: tuple[Choice, ...] = ()  # show these as buttons
    ask_location: bool = False  # offer a "share my location" button
    title: str = ""  # shown in bold, if it isn't the name of a place or pin
    sure: bool = True  # False: the simple search could not resolve the question


def place_choices(places: Iterable[Place]) -> tuple[Choice, ...]:
    return tuple(Choice(p.label, p.code) for p in places)


def in_groups(places: Iterable[Place]) -> list[str | Place]:
    """Several similar places become the name of their group: "Think tanks"."""
    places = list(places)
    sizes = Counter(p.group for p in places if p.group)
    return list(dict.fromkeys(p.group if sizes[p.group] >= MIN_GROUP else p for p in places))


def option_choices(options: Iterable[str | Place]) -> tuple[Choice, ...]:
    """One button for each place or group of similar places."""
    return tuple(
        Choice(o, f"group:{o}") if isinstance(o, str) else Choice(o.label, o.code) for o in options
    )


def service_pin(service: Service) -> Pin:
    return Pin(service.name, service.location, service.lat, service.lng)


def plain(message: str) -> str:
    text = re.sub(r"['’]", "", message.lower())
    return re.sub(r"[^\w\s]", " ", text).strip()


def weather_icon(forecast: Forecast) -> str:
    text = forecast.text.lower()
    if "thunder" in text:
        return "⛈️"
    if forecast.is_wet:
        return "🌧️"
    if re.search(r"haz[ey]|mist|fog", text):
        return "🌫️"
    if "wind" in text:
        return "💨"
    if "cloudy" in text:
        return "⛅" if "partly" in text else "☁️"
    return "☀️" if 7 <= forecast.start.hour < 19 else "🌙"


def describe(place: Place, about_first: bool = False) -> str:
    lines = [place.name]
    if about_first:
        about = place.description or "I don't know what it is for, but here is where it is."
        lines.append(f"\n{about}\n")
    if place.has_room_code:
        lines.append(f"Room{'s' if place.more_codes else ''} {join(place.codes)}")
    lines.append(place.where)
    if place.lift_lobby:
        lines.append(f"Nearest lift: {place.lift_lobby}")
    if place.approximate:
        lines.append("Its position on the map is approximate.")
    if place.description and not about_first:
        lines.append(f"\n{place.description}")
    return "\n".join(lines)


def describe_service(service: Service) -> str:
    """One outlet, laid out like any other place."""
    lines = [service.name, service.location]
    if service.about:
        lines.append(service.about[0].upper() + service.about[1:])
    if service.stalls:
        lines.append(service.stall_list)
    if service.hours:
        lines.append(f"Hours: {service.hours}")
    if service.hours_vary:
        lines.append(HOURS_NOTE)
    if service.approximate:
        lines.append("Its position on the map is approximate.")
    return "\n".join(lines)


class Dialog:
    def __init__(
        self,
        search: CampusSearch,
        professors: ProfessorSearch,
        services: ServiceSearch,
        stops: list[BusStop],
        rain: RainForecast,
        buses: BusArrivals,
        trains: TrainTimes,
        alerts: TrainAlerts,
        clock: Callable[[], float] = time.monotonic,
        now: Callable[[], datetime] = now_in_singapore,
    ):
        self.search = search
        self._professors = professors
        self._services = services
        self._stops = stops
        self._rain = rain
        self._buses = buses
        self._trains = trains
        self._alerts = alerts
        self._now = now
        name = "Upper Changi MRT"
        place = search.get(name)  # so it isn't listed as close to itself
        station = Start(name, trains.address, trains.lat, trains.lng, place=place)
        self._station_about = place.description if place else ""
        self.around = Around(search, services, station)
        self._types = [t for t, _ in Counter(p.type for p in search.places).most_common()]
        self._clock = clock
        self._last: dict[int, tuple[float, Place]] = {}

    def pick(self, chat_id: int, data: str) -> Reply:
        """The user pressed a button."""
        if data.startswith(ASK_BUTTON):
            return self.answer(chat_id, data.removeprefix(ASK_BUTTON))
        near = NEAR_BUTTON.fullmatch(data)
        if near:
            return self._near(near[1], float(near[2]), float(near[3]))
        if data.startswith("bus:"):
            return self._bus_times(data.removeprefix("bus:"))
        if data.startswith("stop:"):
            stop = next((s for s in self._stops if data == f"stop:{s.code}"), None)
            if stop:
                self._last.pop(chat_id, None)
                pin = Pin(stop.name, f"{stop.road}, bus stop {stop.code}", stop.lat, stop.lng)
                return replace(self._bus_times(stop.code), pin=pin)
        if data.startswith("food:"):
            outlets = (s for s in self._services.services if s.lat is not None)
            outlet = next((s for s in outlets if data == f"food:{s.name}"), None)
            if outlet:
                self._last.pop(chat_id, None)
                return self._service_reply([outlet], "")
        if data.startswith("group:") and data.removeprefix("group:") in self.search.groups:
            self._last.pop(chat_id, None)
            return self._group(data.removeprefix("group:"))
        inside = INSIDE_BUTTON.fullmatch(data)
        if inside and (whole := self.search.whole_building(f"building {inside[1]}")):
            self._last.pop(chat_id, None)
            return self._level(whole[0], int(inside[2]))
        if data.startswith("prof:"):
            person = self._professors.get(data.removeprefix("prof:"))
            if person:
                self._last.pop(chat_id, None)
                return self._person(person)
        if (begin := FROM_BUTTON.fullmatch(data)) and (place := self.search.get(begin[1])):
            return self._closest(chat_id, Start.at(place), self.around.wanted(begin[2]), begin[2])
        place = self.search.get(data)
        if place is None:
            return Reply("That option has expired. Please search again.")
        return self._found(chat_id, place)

    def answer(self, chat_id: int, message: str) -> Reply:
        if GREETING.fullmatch(plain(message)):
            return Reply("Hi, I'm SAM v2.\n\n" + HELP)
        topic = self._follow_up_topic(message)
        if topic:
            return self._follow_up(chat_id, topic)
        around = None
        # "Prof Bin" isn't after a rubbish bin.
        about_prof = re.search(r"\bprof", plain(message))
        known = None if about_prof else self.search.known_answer(message)
        if not NEGATION.search(plain(message)):
            if known and not known.place:
                self._last.pop(chat_id, None)
                # "the library and a toilet" also asks for something else.
                return Reply(known.answer, sure=" and " not in plain(message))
            if outlets := self._asks_hours_of(message):
                self._last.pop(chat_id, None)
                return self._service_reply(outlets, message)
            around = self._near_place(chat_id, message)
            if around and around.sure:
                return around
            live = self._food_or_stop_nearby(message) or self._live_answer(message)
            if live:
                self._last.pop(chat_id, None)
                return live
        if self._wants_near_me(message) and self.search.search(message).kind is not Kind.SERVICE:
            return Reply(
                "Share your location and I'll list what's close. On a phone, tap the button "
                "below. I use it for that reply and don't store it.",
                ask_location=True,
            )
        # A full name is clear enough on its own; a single word might be a place.
        # "Faculty office" is a place, though "faculty" alone asks about people.
        about_people = self._professors.is_about_professors(message) and not (
            {"faculty", "office"} <= set(tokenize(message))
            and self.search.search(message).kind in (Kind.FOUND, Kind.CHOICES)
        )
        if about_people or self._professors.is_named_in(message, min_words=2):
            return self._find_professor(chat_id, message)
        if around:
            return around

        if whole := self.search.whole_building(message):
            self._last.pop(chat_id, None)
            building, level = whole
            return self.building(building) if level is None else self._level(building, level)

        result = self.search.search(message)
        text = plain(message)
        whats_there = WHATS_THERE.search(text) and not WHERE_IS_IT.search(text)
        if result.kind is Kind.FOUND:
            found = self._found(chat_id, result.places[0])
            if AROUND.search(plain(message)):
                text = f"I'm not sure what you want near it, but here it is:\n\n{found.text}"
                return replace(found, text=text, sure=False)
            if known and known.place in result.places[0].codes:
                return replace(found, text=f"{known.answer}\n\n{found.text}")
            if whats_there:
                return replace(found, text=describe(result.places[0], about_first=True))
            return found
        if result.kind is Kind.CHOICES and whats_there:
            group = result.places[0].group
            if group and set(result.places) == set(self.search.groups[group]):
                self._last.pop(chat_id, None)
                return self._group(group)

        if result.kind in (Kind.NOT_FOUND, Kind.SUGGESTIONS) and self._professors.is_named_in(
            message, min_words=1
        ):
            return self._find_professor(chat_id, message)

        if result.kind in (Kind.NOT_FOUND, Kind.SUGGESTIONS):
            outlets = self._services.mentioned(message)
            if outlets:
                self._last.pop(chat_id, None)
                return self._service_reply(outlets, message)

            if not result.detail:  # the LLM is asked first, so this is for when it can't answer
                fits = (*result.places, *self.search.by_purpose(message))
                if fits:
                    result = Result(Kind.SUGGESTIONS, tuple(dict.fromkeys(fits)))

        # The last place is no longer clearly "it".
        self._last.pop(chat_id, None)
        if result.kind is Kind.CHOICES:
            return self._matches(message, result.places)
        if result.kind is Kind.SUGGESTIONS:
            choices = option_choices(in_groups(result.places)[:MAX_BUTTONS])
            return Reply(
                f"{result.detail or 'I am not sure.'} Did you mean:", choices=choices, sure=False
            )
        if result.kind is Kind.NEGATED:
            return Reply("Which place do you want? Send me just its name or room code.", sure=False)
        if result.kind is Kind.SERVICE:
            services = self._services.of_kind(result.detail, message)
            return self._service_reply(services, message, result.places)
        return Reply(
            f"{result.detail or 'I could not find that.'} "
            "Try a room code like 2.305 or a name like Think Tank 20.",
            sure=False,
        )

    def list_again(self, asked: str, shown: str) -> Reply | None:
        """For "more?" after a list. None if what was `shown` for `asked` wasn't one."""
        if asked in self.search.groups:
            reply = self._group(asked)
        elif (whole := self.search.whole_building(asked)) and whole[1] is not None:
            reply = self._level(*whole)
        elif (result := self.search.search(asked)).kind is Kind.CHOICES:
            reply = self._matches(asked, result.places)
        else:
            return None
        if not reply.text.startswith(shown):
            return None
        if reply.choices[0].data.startswith(ASK_BUTTON):  # not the places themselves yet
            return reply
        return replace(reply, text=f"That's all I know of. Here they are again.\n\n{reply.text}")

    def which_one(self, message: str, asked: str, shown: str) -> str | None:
        """ "Which one is closest to TT1", with "one" replaced by what the last list was of.
        None if the message isn't like that, or if what was `shown` for `asked` wasn't a list."""
        text = plain(message)
        if AROUND.search(text) and PRONOUN.search(text) and self.list_again(asked, shown):
            return PRONOUN.sub(lambda found: f"{found[1]} {asked}", text)
        return None

    def _matches(self, message: str, places: tuple[Place, ...]) -> Reply:
        """Every match, each with a button. If that is too many, a button for each building or
        level comes first, so that none is ever left out."""
        text = f"I found {len(places)} matches. Which"
        known = self.search.known_answer(message)
        if known and any(known.place in p.codes for p in places):
            text = f"{known.answer}\n\n{text}"
        if len(places) > MAX_LIST:
            for word, sizes in (
                ("building", Counter(p.building for p in places)),
                ("level", Counter(str(floor) for p in places for floor in p.floors)),
            ):
                asks = {n: f"{message} {word} {n}" for n in sorted(sizes, key=lambda n: n.zfill(3))}
                if len(asks) > 1 and all(
                    len(f"{ASK_BUTTON}{ask}".encode()) <= 64
                    and len(self.search.search(ask).places) == sizes[n]
                    for n, ask in asks.items()
                ):
                    choices = tuple(
                        Choice(f"{word.title()} {n} ({sizes[n]})", f"{ASK_BUTTON}{ask}")
                        for n, ask in asks.items()
                    )
                    return Reply(f"{text} {word}?", choices=choices)
            text = (
                f"I found {len(places)} matches; here are the first {MAX_LIST}. Add a number, "
                "building or level to narrow it down. Which"
            )
            places = tuple(in_name_order(places)[:MAX_LIST])
        elif len(places) > MAX_BUTTONS:
            places = tuple(in_name_order(places))
        return Reply(f"{text} one?", choices=place_choices(places))

    def _asks_hours_of(self, message: str) -> list[Service]:
        text = plain(message)
        if not OPENING.search(text) or re.search(r"\bclose to\b", text):
            return []
        return self._services.mentioned(OPENING_WORDS.sub(" ", text))

    def _group(self, name: str) -> Reply:
        """What a group of similar places is for, and all of them by building and level."""
        places = self.search.groups[name]
        lines = [f"{name}\n\n{places[0].about}\n"]
        same_name = Counter(p.name for p in places)
        by_level: dict[str, list[Place]] = {}
        for place in sorted(places, key=lambda p: (int(p.building), p.floor)):
            by_level.setdefault(place.where, []).append(place)
        for where, here in by_level.items():
            names = [p.name if same_name[p.name] == 1 else p.label for p in here]
            lines.append(f"• {where}: {name_all(names)}")
        lines.append("\nTap one, or send me its name.")
        choices = place_choices(in_name_order(places))
        return Reply("\n".join(lines), choices=choices, title=name)

    def building(self, building: WholeBuilding) -> Reply:
        """A whole building, with a button for each level to find a place inside it."""
        text = (
            f"{building.name}\n{building.where}\n\n{building.about}\n\n"
            f"Which place in {building.short} are you looking for? Tap a level, or send me its "
            "name or room code."
        )
        middle = self.around.starts(f"building {building.number}")[0]
        pin = Pin(building.name, building.where, middle.lat, middle.lng)
        return Reply(text, pin=pin, choices=self._level_choices(building))

    def _level(self, building: WholeBuilding, level: int) -> Reply:
        """Every place on one level, each with a button."""
        inside = self._inside(building.number).get(level, [])
        title = f"{building.short}, Level {level}"
        if not inside:
            text = (
                f"I don't know of any places there. {building.short} has {building.floors} levels."
            )
            choices = self._level_choices(building)
            return Reply(f"{title}\n\n{text} Try one of these:", choices=choices, title=title)
        count = "I know one place here" if len(inside) == 1 else f"I know {len(inside)} places here"
        text = f"{title}\n\n{count}. Which one are you looking for?"
        if len(inside) == 1:
            text = f"{title}\n\n{count}. Tap it to see where it is."
        return Reply(text, choices=tuple(inside), title=title)

    def _level_choices(self, building: WholeBuilding) -> tuple[Choice, ...]:
        levels = sorted(self._inside(building.number))
        return tuple(Choice(f"Level {n}", f"in:{building.number}:{n}") for n in levels)

    def _inside(self, number: str) -> dict[int, list[Choice]]:
        """The places on each level of a building, food outlets and the cash machine included."""
        levels: dict[int, list[Choice]] = {}
        places = [p for p in self.search.places if p.building == number]
        for place in sorted(places, key=lambda p: (not p.has_room_code, p.code)):
            for floor in place.floors:
                levels.setdefault(floor, []).append(Choice(place.label, place.code))
        for service in self._services.services:
            spot = ON_LEVEL.match(service.location)
            # Cheers and the printers' rooms are campus places already.
            listed = any(f"{p.name} ".startswith(f"{service.name} ") for p in places)
            if spot and spot[1] == number and service.lat is not None and not listed:
                choice = Choice(service.name, f"food:{service.name}")
                levels.setdefault(int(spot[2]), []).append(choice)
        return levels

    def _outlets(self, message: str = "") -> list[Service]:
        """Food outlets with a map position, narrowed by the message if it names a dish."""
        return [s for s in self._services.of_kind("food", message) if s.lat is not None]

    def _service_reply(
        self, services: list[Service], message: str, places: Iterable[Place] = ()
    ) -> Reply:
        """The list, with a pin for a single outlet or a button for each of several."""
        places = tuple(places)
        if len(services) == 1:
            text = describe_service(services[0])
            if "halal" in plain(message).split():
                text += "\n" + HALAL_NOTE
        else:
            text = self._list_services(services, message)
        mapped = [s for s in services if s.lat is not None]
        pin, choices = None, ()
        if len(services) == 1 and mapped:
            pin = service_pin(services[0])
        elif mapped:
            choices = tuple(Choice(s.name, f"food:{s.name}") for s in mapped)
            one = mapped[0].name if len(mapped) == 1 else "one"
            text += f"\n\nTap {one} to see where it is."
        if places:
            text += "\n\nYou also mentioned: " + ", ".join(p.name for p in places) + "."
        choices = (*choices, *place_choices(places))[:MAX_BUTTONS]
        return Reply(text, pin=pin, choices=choices)

    def _food_or_stop_nearby(self, message: str) -> Reply | None:
        """ "food near the library", "nearest bus stop"."""
        text = plain(message)
        if not AROUND.search(text):
            return None
        if re.search(r"\bbus stops?\b", text):
            kind = BUS_STOP
        elif set(tokenize(message)) & set(SERVICES["food"]):
            kind = FOOD
        else:
            return None
        start = self.search.mentioned(message)
        if len(start) == 1:
            return self._extras_near(kind, start[0].lat, start[0].lng, start[0].name, message)
        if not self._wants_near_me(message):
            return None
        text = f"Share your location, then tap {kind}, to see the closest first. "
        text += "I use it for that reply and don't store it."
        if kind == FOOD:
            text += "\n\n" + self._list_services(self._outlets(message), message)
        return Reply(text, ask_location=True)

    def _near_place(self, chat_id: int, message: str) -> Reply | None:
        """ "nearest think tank to TT1". None if the message names no place to look around."""
        if HOW_FAR.search(plain(message)):
            return self._how_far(message)
        saved_at, last = self._last.get(chat_id, (0.0, None))
        if self._clock() - saved_at > MEMORY_SECONDS:
            last = None
        question = self.around.read(message, last)
        if not question:
            return None
        if len(question.starts) == 1:
            return self._closest(chat_id, question.starts[0], question.wanted, question.asked)
        choices = tuple(
            Choice(s.name, f"from:{s.place.code}:{question.asked}") for s in question.starts
        )
        if not question.wanted or any(len(c.data.encode()) > 64 for c in choices):
            return None
        return Reply("More than one place has that name. Which one do you mean?", choices=choices)

    def _closest(self, chat_id: int, start: Start, wanted: Wanted | None, asked: str) -> Reply:
        self._last.pop(chat_id, None)
        if start.place:
            self._found(chat_id, start.place)  # so "nearest lab to it" works next
        kind = wanted.kind if wanted else ""
        if kind == LIFT:
            lift = start.place.lift_lobby if start.place else None
            if lift:
                return Reply(f"The nearest lift to {start.name} is {lift}.")
            return Reply(f"I don't know which lift is nearest to {start.name}.", sure=False)
        if kind == STATION_KIND:
            t = self._trains
            metres = max(10, round(distance(start.lat, start.lng, t), -1))
            text = f"Upper Changi MRT is about {metres:.0f} m from {start.name}.\n{STRAIGHT_LINES}"
            return Reply(text, pin=Pin("Upper Changi MRT", t.address, t.lat, t.lng))
        if kind in EXTRA_TYPES:
            return self._extras_near(kind, start.lat, start.lng, start.name, asked)
        places = wanted.places if wanted else self.search.places
        close = nearest_to(start, places)
        if not close:
            return Reply(f"I don't know of another one near {start.name}.", sure=False)
        where = "" if start.where == start.name else f", {start.where}"
        lines = [f"Closest to {start.name}{where}{f' ({kind})' if kind else ''}:"]
        if not wanted:
            lines.insert(0, f'I don\'t have "{asked}" in my records, but these places are close.\n')
        lines += self._numbered(close, start)
        lines.append(STRAIGHT_LINES)
        if start.floors and any(p.floors_from(start.floors) for _, p in close):
            lines[-1] += " Places on other floors are listed as if they were further away."
        return Reply(
            "\n".join(lines), choices=place_choices(p for _, p in close), sure=wanted is not None
        )

    def _how_far(self, message: str) -> Reply | None:
        places = self.search.mentioned(message)
        if len(places) != 2:
            return None
        one, two = places
        metres = max(10, round(distance(one.lat, one.lng, two), -1))
        lines = [f"{one.label} and {two.label} are about {metres:.0f} m apart.\n"]
        lines += [f"{p.name}: {p.where}" for p in places]
        lines.append(STRAIGHT_LINES)
        if one.floors_from(two.floors):
            lines[-1] += " It doesn't count the floors between them."
        return Reply("\n".join(lines), choices=place_choices(places))

    @staticmethod
    def _numbered(found: list[tuple[float, Place]], start: Start | None = None) -> list[str]:
        def floors(place: Place) -> str:
            if not start or not start.floors or start.building != place.building:
                return ""
            if not (apart := place.floors_from(start.floors)):
                return ""
            plural = "" if abs(apart) == 1 else "s"
            return f" ({abs(apart)} floor{plural} {'up' if apart > 0 else 'down'})"

        return [
            f"{number}. {place.label}: {place.where}{floors(place)}, "
            f"about {max(10, round(metres, -1)):.0f} m"
            + (", position approximate" if place.approximate else "")
            for number, (metres, place) in enumerate(found, 1)
        ]

    def extras_by_distance(
        self, kind: str, lat: float, lng: float, message: str = ""
    ) -> list[tuple[float, Service | BusStop]]:
        """Food outlets or bus stops as (metres, record), closest first."""
        records = self._outlets(message) if kind == FOOD else self._stops
        return sorted(((distance(lat, lng, r), r) for r in records), key=lambda pair: pair[0])

    def _extras_near(
        self, kind: str, lat: float, lng: float, start: str = "you", message: str = ""
    ) -> Reply:
        lines, choices = [f"Closest to {start} ({kind}):"], []
        found = self.extras_by_distance(kind, lat, lng, message)
        if kind == FOOD:  # not the outlet they are at
            found = [pair for pair in found if not f"{start} ".startswith(f"{pair[1].name} ")]
        for number, (metres, item) in enumerate(found, 1):
            if kind == FOOD:
                where = item.location + (", position approximate" if item.approximate else "")
                choices.append(Choice(item.name, f"food:{item.name}"))
            else:
                where = f"{item.road}, bus {', '.join(item.services)}"
                choices.append(Choice(item.name, f"stop:{item.code}"))
            lines.append(
                f"{number}. {item.name}: about {max(10, round(metres, -1)):.0f} m. {where}"
            )
        lines.append(
            "\nDistances are straight lines, so the walk is longer. Tap one to see where it is."
        )
        if "halal" in plain(message).split():
            lines.append(HALAL_NOTE)
        return Reply("\n".join(lines), choices=tuple(choices))

    @staticmethod
    def _list_services(services: list[Service], message: str, details: bool = False) -> str:
        several = len({s.kind for s in services}) > 1
        heading = PRINTING_AND_CASH if several else HEADINGS.get(services[0].kind)
        lines = [heading] if len(services) > 1 else []
        for service in services:
            lines.append(f"\n{ICONS[service.kind]} {service.name}\n📍 {service.location}")
            if service.about:
                lines.append(service.about[0].upper() + service.about[1:])
            if details and service.details:
                lines.append(service.details)
            if details and service.stalls:
                lines.append(service.stall_list)
            if service.hours:
                lines.append(f"🕒 Hours: {service.hours}")
        if "halal" in plain(message).split():
            lines.append(HALAL_NOTE)
        if any(s.hours_vary for s in services):
            lines.append(f"\n{HOURS_NOTE}")
        oldest = date.fromisoformat(min(s.checked_on for s in services))
        changing = "outlets" if services[0].kind == "food" else "services"
        lines.append(f"\nListed on {oldest.day} {oldest:%b %Y}; {changing} can change.")
        return "\n".join([*lines, *dict.fromkeys(s.source for s in services if s.source)]).lstrip()

    def _live_answer(self, message: str) -> Reply | None:
        text = plain(message)
        if BUS.search(text):
            known = {n for s in self._stops for n in (s.code, *s.services)}
            asked = next((w for w in text.split() if w in known), "")
            other = re.search(r"\bbus(?:es)?(?: service| number| no)? (\d{1,3}[a-z]?)\b", text)
            if other and not asked:
                return Reply(f"I don't have bus {other[1].upper()} at the stops beside SUTD.")
            reply = self._bus_times(asked)
            if RAIN.search(text):  # "bus 24, and will it rain?"
                reply = replace(reply, text=f"{reply.text}\n\n{self._rain_text()}")
            return reply
        about_trains = TRAIN.search(text) and (
            set(TRAIN_NAMES.sub(" ", text).split()) <= TRAIN_WORDS
        )
        if about_trains or STATION_NAME.fullmatch(text):
            wants_hours = FIRST_LAST.search(text)
            reply = Reply(self._train_hours() if wants_hours else self._next_trains())
            where = re.search(r"\b(?:wheres?|get|go|near|nearest|closest)\b", text)
            if where or STATION_NAME.fullmatch(text):
                t = self._trains
                text = f"{self._station_about}\n\n{reply.text}".lstrip()
                pin = Pin("Upper Changi MRT", t.address, t.lat, t.lng)
                reply = replace(reply, text=text, pin=pin)
            return reply
        if RAIN.search(text):
            return Reply(self._rain_text())
        return None

    def _next_trains(self) -> str:
        now = self._now()
        lines = [f"🚇 {self._trains.station}, at {clock_time(now)}\n"]
        directions = self._trains.next_trains(now)
        for trains in directions:
            first = trains.times[0]
            if first - now > timedelta(hours=1):  # between the last train and the first
                day = "" if first.date() == now.date() else f"{first:%A}, "
                lines.append(
                    f"➡️ To {trains.to}: no trains now. The next is {day}{clock_time(first)}"
                )
            else:
                times = ", ".join(clock_time(t) for t in trains.times)
                lines.append(f"➡️ To {trains.to}: {times} (last train {clock_time(trains.last)})")
        if not directions:
            lines.append("I don't have a train timetable for today.")
        return "\n".join([*lines, self._train_note()])

    def _train_hours(self) -> str:
        lines = [f"🚇 First and last trains, {self._trains.station}"]
        for name, directions in self._trains.first_and_last(self._now().date()).items():
            lines.append(f"\n📅 {name}")
            for to, first, last in directions:
                lines.append(f"To {to}: {clock_time(first)} to {clock_time(last)}")
        if len(lines) == 1:
            lines.append("\nI don't have a current train timetable.")
        return "\n".join([*lines, self._train_note()])

    def _train_note(self) -> str:
        try:
            notice = self._alerts.current()
            status = (
                f"⚠️ LTA notice: {notice}"
                if notice
                else "✅ LTA reports no Downtown Line disruption."
            )
        except FeedError:
            status = "⚠️ I couldn't check for disruptions."
        if self._trains.may_run_later(self._now()):
            status += "\nTomorrow is a public holiday, so trains may run later than this tonight."
        day = self._trains.published
        return (
            f"\n{status}\n\nThese are planned times, not live ones. "
            f"Source: LTA timetable, {day.day} {day:%b %Y}."
        )

    def _rain_text(self) -> str:
        try:
            forecast = self._rain.current()
        except FeedError:
            return "I can't get the rain forecast right now, so I won't guess."
        advice = "☂️ Bring an umbrella." if forecast.is_wet else "No rain is forecast."
        return (
            f"{weather_icon(forecast)} {forecast.text}, {clock_time(forecast.start)} to "
            f"{clock_time(forecast.end)}.\n{advice}\n\n"
            f"This is for {FORECAST_AREA}, the forecast area closest to SUTD. "
            f"NEA updated it at {clock_time(forecast.updated)}."
        )

    def bus_stops(self) -> Reply:
        """One button per stop; pressing it shows that stop's times and map."""
        choices = tuple(
            Choice(f"{s.name} (bus {', '.join(s.services)})", f"stop:{s.code}") for s in self._stops
        )
        return Reply("🚏 Which bus stop?", choices=choices)

    def _bus_times(self, asked: str) -> Reply:
        """`asked` is a service number, a stop code, or empty for everything."""
        stops = [s for s in self._stops if not asked or asked == s.code or asked in s.services]
        if not stops:
            return Reply("That option has expired. Please ask again.")

        def times(stop: BusStop) -> StopTimes | None:
            try:
                return self._buses.at_stop(stop.code)
            except FeedError:
                return None

        with ThreadPoolExecutor(len(stops)) as pool:
            found = list(pool.map(times, stops))

        service = asked if any(asked in s.services for s in stops) else ""
        now = self._now()
        lines, notes = [], []
        for stop, result in zip(stops, found, strict=True):
            lines.append(f"🚏 {stop.name}, {stop.road} ({stop.code})")
            if result is None:
                lines += [
                    f"  {number} to {heading}"
                    for number, heading in stop.services.items()
                    if service in ("", number)
                ]
            else:
                lines += self._stop_lines(stop, result, service, now) or ["  No buses reported."]
            lines.append("")
        live = [r for r in found if r]
        if live:
            lines.insert(0, f"🚌 Bus times at {clock_time(min(r.fetched for r in live))}\n")
            notes.append("Source: LTA.")
            if not any(r.services for r in live):
                notes.append("Buses may not be running at this hour.")
            if any(line.endswith("*") or "*," in line for line in lines):
                notes.append("* From the timetable, not the bus's position.")
        else:
            lines.insert(0, "⚠️ I can't get live bus times right now. These are the stops:\n")
            if not self._buses.is_set_up:
                lines[0] = "Live bus times aren't set up yet. These are the stops:\n"
        if live and len(live) < len(found):
            notes.append("Some stops didn't answer, so they have no times.")
        refresh = (Choice("🔄 Refresh", f"bus:{asked}"),) if self._buses.is_set_up else ()
        return Reply("\n".join([*lines, *notes]).rstrip(), choices=refresh)

    @staticmethod
    def _stop_lines(stop: BusStop, result: StopTimes, service: str, now: datetime) -> list[str]:
        lines = []
        for number, arrivals in sorted(
            result.services.items(), key=lambda item: (len(item[0]), item[0])
        ):
            waits = [w for w in (wait_text(a, now) for a in arrivals) if w]
            if waits and service in ("", number):
                heading = f" to {stop.services[number]}" if number in stop.services else ""
                lines.append(f"  {number}{heading}: {', '.join(waits)}")
        return lines

    @staticmethod
    def _wants_near_me(message: str) -> bool:
        text = plain(message)
        return bool(NEAR_ME.search(text)) and not NEGATION.search(text)

    def locate(self, lat: float, lng: float) -> Reply:
        """The user shared a location. It travels in the buttons, so nothing is stored here."""
        metres = nearest(self.search.places, lat, lng, limit=1)[0][0]
        if metres > OFF_CAMPUS_METRES:
            return Reply(
                f"You're about {metres / 1000:.1f} km from campus, so nothing is close yet. "
                "Share your location again when you're there."
            )
        choices = tuple(
            Choice(name, f"near:{name}:{lat:.5f},{lng:.5f}")
            for name in [*EXTRA_TYPES, *self._types, ANY_TYPE]
        )
        return Reply("What are you looking for?", choices=choices)

    def _near(self, kind: str, lat: float, lng: float) -> Reply:
        if kind in EXTRA_TYPES:
            return self._extras_near(kind, lat, lng)
        found = nearest(self.search.places, lat, lng, None if kind == ANY_TYPE else kind)
        if not found:
            return Reply("That option has expired. Please share your location again.")
        lines = [f"Closest to you ({kind}):" if kind != ANY_TYPE else "Closest to you:"]
        lines += self._numbered(found)
        lines.append(
            "\nDistances are straight lines, so the walk is longer. I can't tell which floor "
            "you're on."
        )
        return Reply("\n".join(lines), choices=place_choices(p for _, p in found))

    def _find_professor(self, chat_id: int, message: str) -> Reply:
        self._last.pop(chat_id, None)  # "it" must not mean an earlier room
        if not self._professors.people:
            return self._faculty_page(message)
        result = self._professors.search(message)
        if result.kind is Kind.NEGATED:
            return Reply("Who do you want to find? Send me just their name.")
        if result.kind is Kind.FOUND:
            return self._person(result.people[0])
        note = "Sample data: these people are invented.\n\n" if self._professors.is_sample else ""
        if not result.asked_for:
            return Reply(f"{note}Send me a professor's name, or a pillar: {', '.join(PILLARS)}.")
        if result.kind is Kind.NOT_FOUND:
            text = f"{note}I don't have a professor matching {result.asked_for}."
            if not self._professors.is_sample:
                text += f" Try SUTD's own search:\n{directory_link(message)[1]}"
            return Reply(text)
        text = f"I found {len(result.people)} for {result.asked_for}. Which one?"
        if result.kind is Kind.SUGGESTIONS:
            text = f"I don't have a professor matching {result.asked_for}. Did you mean:"
        elif len(result.people) > MAX_BUTTONS:
            text += f" Here are the first {MAX_BUTTONS}; add a name to narrow it down."
            if not self._professors.is_sample:
                text += f"\n\nSUTD's full list:\n{directory_link(message)[1]}"
        choices = tuple(Choice(p.label, f"prof:{p.key}") for p in result.people[:MAX_BUTTONS])
        return Reply(note + text, choices=choices)

    @staticmethod
    def _faculty_page(message: str) -> Reply:
        if NEGATION.search(plain(message)):
            return Reply("Who do you want to find? Send me just their name.")
        asked_for, url = directory_link(message)
        about = f" for {asked_for}" if asked_for else ""
        return Reply(
            f"I don't keep professors' details myself. SUTD's site has them{about}:\n{url}\n\n"
            "Open a person's page for their office, then send me the room code and I'll show you "
            "where it is."
        )

    def _person(self, person: Professor) -> Reply:
        lines = ["Sample data: this person is invented.\n"] if person.is_sample else []
        lines += [person.name, f"{person.title}, {', '.join(person.pillars)}"]
        # 1.402.02 is in area 1.402, on level 4 of building 1.
        code = re.match(r"(\d{1,2})\.(\d)\d\d", person.office or "")
        where = f" (Building {code[1]}, Level {code[2]})" if code else ""
        lines.append(f"Office: {person.office or 'not listed'}{where}")
        if person.email:
            lines.append(f"Email: {person.email}")
        if not person.is_sample:
            checked = date.fromisoformat(person.checked_on)
            lines.append(f"\nFrom SUTD's site on {checked.day} {checked:%b %Y}:\n{person.source}")
        place = self.search.get(person.office) if person.office else None
        # Professors from several pillars share an area, though the campus data names it after
        # one of them, so the pin uses only the area's number.
        area, pin = self.search.get(code[0]) if code and not place else None, None
        if area:
            level = f"Building {code[1]}, Level {code[2]}"
            pin = Pin(f"Office area {code[0]}", level, area.lat, area.lng)
            lines.append(f"\nThe map shows office area {code[0]}, not the exact room.")
        return Reply("\n".join(lines), place=place, pin=pin)

    # Plain-text answers for the LLM agent's tools.

    def service_text(self, kind: str, query: str) -> str:
        """The same list with every stall, for the LLM."""
        return self._list_services(self._services.of_kind(kind, query), query, details=True)

    def bus_text(self, service: str) -> str:
        service = service.upper().removeprefix("BUS").strip()
        if service and not any(service in s.services for s in self._stops):
            return f"Bus {service} does not stop beside SUTD."
        return self._bus_times(service).text

    def train_text(self) -> str:
        return f"{self._next_trains()}\n\n{self._train_hours()}"

    def rain_text(self) -> str:
        return self._rain_text()

    def remember_place(self, chat_id: int, place: Place) -> None:
        self._found(chat_id, place)

    def last_place(self, chat_id: int) -> list | None:
        saved_at, place = self._last.get(chat_id, (0.0, None))
        return [saved_at, place.code] if place else None

    def set_last_place(self, chat_id: int, saved: list | None) -> None:
        place = self.search.get(saved[1]) if saved else None
        self._last.pop(chat_id, None)
        if place:
            self._last[chat_id] = (saved[0], place)

    def _found(self, chat_id: int, place: Place) -> Reply:
        now = self._clock()
        # Changed in place, because on a server several chats are answered at the same time.
        for other, saved in list(self._last.items()):
            if now - saved[0] > MEMORY_SECONDS:
                self._last.pop(other, None)
        self._last[chat_id] = (now, place)
        return Reply(describe(place), place=place)

    def _follow_up_topic(self, message: str) -> str | None:
        text = plain(message)
        # "Which ..." / "What ..." or a pronoun: otherwise "building" alone would qualify.
        if not re.search(r"\b(it|its|that|there|which|what|whats|how|nearest|closest)\b", text):
            return None
        if not FOLLOW_UP.match(text):
            return None
        return next((name for name, pattern in TOPICS.items() if re.search(pattern, text)), None)

    def _follow_up(self, chat_id: int, topic: str) -> Reply:
        saved_at, place = self._last.get(chat_id, (0.0, None))
        if place is None or self._clock() - saved_at > MEMORY_SECONDS:
            return Reply(
                "Which place do you mean? Send me its name or room code first.", sure=False
            )
        if topic in ("floor", "building") and place.note:
            return Reply(f"{place.name} is {place.note[0].lower()}{place.note[1:]}.")
        if topic == "floor":
            return Reply(f"{place.name} is on {place.levels} of Building {place.building}.")
        if topic == "building":
            return Reply(f"{place.name} is in Building {place.building}.")
        if topic == "code" and place.has_room_code:
            rooms = f"room{'s' if place.more_codes else ''} {join(place.codes)}"
            return Reply(f"{place.name} is {rooms}.")
        if topic == "lift" and place.lift_lobby:
            return Reply(f"The nearest lift to {place.name} is {place.lift_lobby}.")
        return Reply(f"I don't have that detail for {place.name}.")


def build_dialog(lta_key: str | None, clock: Callable[[], float] = time.monotonic) -> Dialog:
    return Dialog(
        CampusSearch(load_places()),
        ProfessorSearch(real_professors()),
        ServiceSearch(load_services()),
        load_bus_stops(),
        RainForecast(),
        BusArrivals(lta_key),
        TrainTimes(),
        TrainAlerts(lta_key),
        clock=clock,
    )
