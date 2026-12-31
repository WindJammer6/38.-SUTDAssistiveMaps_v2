"""Campus search.

A place is returned as FOUND only when every meaningful word in the query is
explained by it. Anything weaker is offered as a suggestion, never as the answer.
"""

import re
import unicodedata
from collections import Counter, defaultdict
from collections.abc import Iterable
from dataclasses import dataclass
from enum import Enum

from rapidfuzz.distance import OSA

from sam.campus import WholeBuilding, load_whole_buildings
from sam.directory import ROOM_CODE, KnownAnswer, Place, join, load_answers


class Kind(Enum):
    FOUND = "found"  # exactly one place
    CHOICES = "choices"  # several places fit equally well
    SUGGESTIONS = "suggestions"  # weak match: ask, don't assert
    NOT_FOUND = "not_found"
    NEGATED = "negated"  # "I do not want the library"
    SERVICE = "service"  # food, printing or cash: answered from the service records


@dataclass(frozen=True)
class Result:
    kind: Kind
    places: tuple[Place, ...] = ()
    detail: str = ""


# Sentence glue that says nothing about which place is meant.
STOPWORDS = set(
    """a an the of and or to at in on for is are am was be i im me my we you u it its this that
    where wheres what whats which how do does can could would should will go get getting find
    finding locate location look looking show tell give take bring want need know please pls thanks
    thank hi hello hey there here sam sutd place directions direction way up off about inside
    used""".split()
)
ABBREVIATIONS = {
    "tt": "think tank",
    "thinktank": "think tank",
    "fablab": "fab lab",
    "makerspace": "maker space",
    "boardroom": "board room",
    "startup": "start",  # as "start-up" is, because "up" is a stopword
    "lt": "lecture theatre",
    "cc": "cohort classroom",
    "mph": "multipurpose hall",
    "blk": "building",
    "block": "building",
    "bldg": "building",
    "lvl": "level",
    "floor": "level",
    "center": "centre",
    "theater": "theatre",
    "laboratory": "lab",
    "laboratorie": "lab",
    "characterisation": "characterization",
    "behavioural": "behavioral",
}
# "Makerspace Two" is Makerspace 2.
NUMBERS = "one two three four five six seven eight nine".split()
ABBREVIATIONS |= {word: str(number) for number, word in enumerate(NUMBERS, 1)}
# In "which one is closest", "one" isn't a number. It is in "the One Stop Centre".
PRONOUN = re.compile(
    r"\b(which|another|any|other|this|that|the|nearest|closest|there) ones?\b(?![ -]stop\b)", re.I
)
SERVICES = {
    "food": "food eat eating canteen lunch dinner breakfast hungry cafe coffee makan drink".split(),
    "printing": "print printing printer photocopy photocopier".split(),
    "cash": "cash atm bank banking dbs posb withdraw withdrawal deposit".split(),
}
# Says nothing about what a place is for, so "with friends" doesn't match "with tables".
FILLER = {"with", "from", "by", "as", "or", "other", "such", "also", "not", "only", "out"}
NEGATION = re.compile(r"\b(not|dont|doesnt|never|except|isnt)\b")
COMMON_WORD_LIMIT = 8  # a word in more places than this can't justify a suggestion
MAX_SUGGESTIONS = 5


def simplify(text: str) -> str:
    text = unicodedata.normalize("NFKD", text.lower())
    text = "".join(c for c in text if not unicodedata.combining(c))
    return re.sub(r"['’`]", "", text)


def tokenize(text: str) -> list[str]:
    text = PRONOUN.sub(r"\1", simplify(text))
    text = re.sub(
        r"\b(tt|thinktank|lt|cc|mph|blk|block|bldg|building|level|makerspace)(\d+)\b",
        r"\1 \2",
        text,
    )
    tokens = []
    for word in re.findall(r"[^\W_]+", text):
        if word in STOPWORDS:
            continue
        # Same crude singular on both sides, so "Think Tanks" matches "Think Tank".
        if len(word) > 3 and word.endswith("s") and not word.endswith("ss"):
            word = word[:-1]
        tokens.extend(ABBREVIATIONS.get(word, word).split())
    return tokens


def _stem(word: str) -> str:
    """The same for "print", "printer" and "printing"."""
    return re.sub(r"(?:ing|er|ed)$", "", word) if len(word) > 5 else word


def _drop_bare_filters(tokens: list[str]) -> tuple[str, ...]:
    """In "which floor is the gym on", "floor" asks a question; it does not narrow the search."""
    following = [*tokens[1:], ""]
    return tuple(
        word
        for word, after in zip(tokens, following, strict=False)
        if word not in ("building", "level") or after.isdigit()
    )


def _names_of(place: Place) -> set[str]:
    """The official name and its natural short forms."""
    names = {place.name, *place.name.split(" / ")}
    for name in list(names):
        inside = re.findall(r"\(([^)]*)\)", name)
        if inside:
            names.add(re.sub(r"\([^)]*\)", " ", name))
            names.update(inside)
    return names


def _contains(haystack: tuple[str, ...], needle: tuple[str, ...]) -> bool:
    n = len(needle)
    return any(haystack[i : i + n] == needle for i in range(len(haystack) - n + 1))


def _ranges(numbers: list[int]) -> str:
    """ "14, 22 and 26 to 29"."""
    runs = []
    for n in numbers:
        if runs and runs[-1][-1] == n - 1:
            runs[-1].append(n)
        else:
            runs.append([n])
    parts = [[f"{run[0]} to {run[-1]}"] if len(run) > 2 else run for run in runs]
    return join(n for part in parts for n in part)


def in_name_order(places: Iterable[Place]) -> list[Place]:
    """Lab 2 before Lab 10."""

    def key(place: Place) -> list[tuple[int, str]]:
        parts = re.findall(r"\d+|\D+", place.label.lower())
        return [(int(part), "") if part.isdigit() else (-1, part) for part in parts]

    return sorted(places, key=key)


def name_all(names: list[str]) -> str:
    """ "Think Tank 7, 8 and 12 to 14", if they differ only in their number."""
    numbered = [re.fullmatch(r"(.*) (\d+)(?: \([^)]*\))?", name) for name in names]
    if len(names) > 1 and all(numbered) and len({m[1] for m in numbered}) == 1:
        return f"{numbered[0][1]} {_ranges(sorted(int(m[2]) for m in numbered))}"
    return join(names)


class CampusSearch:
    def __init__(self, places: list[Place]):
        self.places = places
        self._by_code: dict[str, Place] = {}
        self._names: dict[tuple[str, ...], list[Place]] = defaultdict(list)
        self._alt_names: dict[tuple[str, ...], list[Place]] = defaultdict(list)
        self._words: dict[str, set[str]] = {}
        for place in places:
            for code in (*place.codes, *place.extra_codes):
                self._by_code.setdefault(code.lower(), place)
            words: set[str] = set()
            for index, names in (
                (self._names, _names_of(place)),
                (self._alt_names, place.alt_names),
            ):
                for key in {tuple(tokenize(name)) for name in names} - {()}:
                    index[key].append(place)
                    words.update(key)
            self._words[place.code] = words
        self._frequency = Counter(w for words in self._words.values() for w in words)
        # "A lab for studying materials" isn't somewhere to study.
        self._purposes = {p.about: self._needs(p.about.replace("studying", "")) for p in places}
        self._purpose_frequency = Counter(w for words in self._purposes.values() for w in words)
        self.groups: dict[str, list[Place]] = defaultdict(list)
        for place in places:
            if place.group:
                self.groups[place.group].append(place)
        self._buildings = {
            _drop_bare_filters(tokenize(name)): building
            for building in load_whole_buildings()
            for name in (building.name, f"Building {building.number}", *building.alt_names)
        }
        answers = load_answers()
        self._answers = [(tuple(tokenize(ask)), known) for known in answers for ask in known.asks]

    def get(self, code: str) -> Place | None:
        return self._by_code.get(code.lower())

    def known_answer(self, query: str) -> KnownAnswer | None:
        """For "where are the toilets", or "is there a climbing wall"."""
        tokens = tuple(tokenize(query))
        for ask, known in self._answers:
            if tokens == ask if known.whole else _contains(tokens, ask):
                return known
        return None

    def whole_building(self, query: str) -> tuple[WholeBuilding, int | None] | None:
        """For "where is building 1" or "building 1 level 3", if nothing else is asked."""
        tokens = _drop_bare_filters(tokenize(query))
        for words in (tokens, self._repair(tokens)):
            rest, level = list(words), None
            for i, (word, after) in enumerate(zip(words, words[1:], strict=False)):
                if word == "level" and after.isdigit():
                    level = int(after)
                    del rest[i : i + 2]
                    break
            if building := self._buildings.get(tuple(rest)):
                return building, level
        return None

    def mentioned(self, query: str) -> list[Place]:
        """Places a longer question names in full, or by room code."""
        codes = ROOM_CODE.findall(query)
        if codes:
            return [p for p in dict.fromkeys(map(self.get, codes)) if p]
        return self._mentions(_drop_bare_filters(tokenize(query)))[0]

    @staticmethod
    def _needs(text: str) -> set[str]:
        return set(map(_stem, tokenize(text))) - FILLER

    def by_purpose(self, query: str) -> tuple[Place, ...]:
        """Places whose description fits best: "3D printing", "counselling"."""
        if re.search(r"\b\d+\b", query):
            return ()  # "think tank 99" is a name, not a need
        wanted = self._needs(query)
        scores = {}
        for about, words in self._purposes.items():
            shared = wanted & words
            if any(self._purpose_frequency[w] <= COMMON_WORD_LIMIT for w in shared):
                scores[about] = len(shared)
        best = max(scores.values(), default=0)
        return tuple(p for p in self.places if scores.get(p.about) == best)

    def search(self, query: str) -> Result:
        tokens = _drop_bare_filters(tokenize(query))
        if NEGATION.search(simplify(query)):
            return Result(Kind.NEGATED)

        codes = list(dict.fromkeys(c.lower() for c in ROOM_CODE.findall(query)))
        if codes:
            return self._search_codes(codes)
        if not tokens:
            return Result(Kind.NOT_FOUND)

        exact = self._exact(tokens)
        if exact:
            return self._one_or_many(exact)

        service = next((s for s, words in SERVICES.items() if set(words) & set(tokens)), None)
        if service == "printing" and "3d" in tokens:
            service = None  # a lab, not the paper printers
        if service == "printing":  # "print" alone isn't about the 3D printers
            tokens = tuple(t for t in tokens if t not in SERVICES["printing"])
        if service == "food":  # "food court" isn't about the sports courts
            tokens = tuple(t for t in tokens if t != "court")
        if service:
            return Result(Kind.SERVICE, self._suggest(tokens), service)

        filtered = self._search_with_filters(tokens)
        if filtered:
            return filtered

        # "think tank 999": SAM knows rooms with that name, but not that number.
        if len(tokens) > 1 and tokens[-1].isdigit():
            family = self._family(tokens[:-1])
            if family and int(tokens[-1]) not in family:
                name = family[min(family)].rsplit(" ", 1)[0]
                ones = "one I know is" if len(family) == 1 else "ones I know are"
                detail = (
                    f"I don't know of a {name} {tokens[-1]}. The {ones} {_ranges(sorted(family))}."
                )
                return Result(Kind.NOT_FOUND, detail=detail)

        # "library and gym": several full names with nothing left over.
        mentioned, leftover = self._mentions(tokens)
        if mentioned and not leftover:
            return self._one_or_many(mentioned)

        partial = self._containing_all(set(tokens))
        if partial:
            return self._one_or_many(partial)

        # Typos. Trust the repair only if the whole query becomes a known name.
        repaired = self._repair(tokens)
        if repaired != tokens:
            exact = self._exact(repaired)
            if exact:
                return self._one_or_many(exact)

        # Short words are too easily "repaired" into unrelated ones ("bus stop" -> "shop").
        safe = tuple(r if len(t) >= 6 else t for t, r in zip(tokens, repaired, strict=True))
        suggestions = self._suggest(safe)
        return Result(Kind.SUGGESTIONS if suggestions else Kind.NOT_FOUND, suggestions)

    def _one_or_many(self, places: list[Place]) -> Result:
        return Result(Kind.FOUND if len(places) == 1 else Kind.CHOICES, tuple(places))

    def _search_codes(self, codes: list[str]) -> Result:
        found = list(dict.fromkeys(self._by_code[c] for c in codes if c in self._by_code))
        missing = [c for c in codes if c not in self._by_code]
        if not missing:
            return self._one_or_many(found)
        near = [
            p for c, p in self._by_code.items() if any(OSA.distance(c, m) == 1 for m in missing)
        ]
        places = tuple(dict.fromkeys(found + near))[:MAX_SUGGESTIONS]
        detail = f"I don't have a room {', '.join(m.upper() for m in missing)}."
        return Result(Kind.SUGGESTIONS if places else Kind.NOT_FOUND, places, detail)

    def _exact(self, tokens: tuple[str, ...]) -> list[Place]:
        # Official names win: the data lists "Sports Hall 2" as an alias of Sports Hall 1.
        return self._names.get(tokens) or self._alt_names.get(tokens) or []

    def _search_with_filters(self, tokens: tuple[str, ...]) -> Result | None:
        """Handles "think tanks in building 2 level 3"."""
        rest, wanted, i = [], {}, 0
        while i < len(tokens):
            if (
                tokens[i] in ("building", "level")
                and i + 1 < len(tokens)
                and tokens[i + 1].isdigit()
            ):
                wanted[tokens[i]] = tokens[i + 1]
                i += 2
            else:
                rest.append(tokens[i])
                i += 1
        if not wanted:
            return None
        matches = [
            p
            for p in self.places
            if wanted.get("building", p.building) in p.buildings
            and ("level" not in wanted or int(wanted["level"]) in p.floors)
            and set(rest) <= self._words[p.code]
        ]
        return self._one_or_many(matches) if matches else None

    def _family(self, base: tuple[str, ...]) -> dict[int, str]:
        """The numbers it does know, with a name for each."""
        numbered = [k for k in self._names if len(k) > 1 and k[-1].isdigit()]
        keys = [k for k in numbered if k[:-1] == base]
        if not keys and len(base) > 1:  # "iTrust Lab 7", for "TL/iTrust Lab"
            keys = [k for k in numbered if k[:-1][-len(base) :] == base]
        return {
            int(k[-1]): next(
                n.strip() for n in _names_of(self._names[k][0]) if tuple(tokenize(n)) == k
            )
            for k in keys
        }

    def _mentions(self, tokens: tuple[str, ...]) -> tuple[list[Place], set[str]]:
        keys = [k for k in {*self._names, *self._alt_names} if _contains(tokens, k)]
        longest = [k for k in keys if not any(k != o and _contains(o, k) for o in keys)]
        longest.sort(key=lambda k: (tokens.index(k[0]), k))
        places = list(dict.fromkeys(p for k in longest for p in self._exact(k)))
        return places, set(tokens) - {word for k in longest for word in k}

    def _containing_all(self, words: set[str]) -> list[Place]:
        return [p for p in self.places if words <= self._words[p.code]]

    def _repair(self, tokens: tuple[str, ...]) -> tuple[str, ...]:
        def fix(word: str) -> str:
            if word in self._frequency or len(word) < 4 or not word.isalpha():
                return word
            limit = 1 if len(word) < 8 else 2
            options = [
                (OSA.distance(word, w), -n, w) for w, n in self._frequency.items() if len(w) > 3
            ]
            distance, _, best = min(options)
            return best if distance <= limit else word

        return tuple(fix(t) for t in tokens)

    def _suggest(self, tokens: tuple[str, ...]) -> tuple[Place, ...]:
        mentioned, _ = self._mentions(tokens)
        scores = {}
        for place in self.places:
            shared = set(tokens) & self._words[place.code]
            if any(self._frequency[w] <= COMMON_WORD_LIMIT and not w.isdigit() for w in shared):
                scores[place] = sum(1 / self._frequency[w] for w in shared)
        ranked = sorted(scores, key=lambda p: -scores[p])
        return tuple(dict.fromkeys(mentioned + ranked))[:MAX_SUGGESTIONS]
