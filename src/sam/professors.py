"""Professor lookup.

Real records come from scripts/fetch_professors.py and stay out of git, because SUTD's terms ask
for written permission before its content is republished. Without that file, SAM links to SUTD's
own search instead. The bundled sample records are invented and only used in tests.
"""

import json
import re
from dataclasses import dataclass
from pathlib import Path
from urllib.parse import urlencode

from rapidfuzz.distance import OSA

from sam.search import NEGATION, STOPWORDS, Kind, simplify

DATA = Path(__file__).resolve().parents[2] / "data"
DATA_FILE = DATA / "professors.sample.json"
REAL_FILE = DATA / "professors.json"

PILLARS = ("ASD", "DAI", "EPD", "ESD", "HASS", "ISTD", "SMT")
FACULTY_URL = "https://www.sutd.edu.sg/about/people/faculty/"
PEOPLE_URL = "https://www.sutd.edu.sg/search-result/"
# The numbers SUTD's faculty page uses in its own filter links.
PILLAR_IDS = {
    "asd": 1167,
    "dai": 22,
    "epd": 44,
    "esd": 99,
    "hass": 56,
    "istd": 11,
    "smt": 45,
}
AFTER_NAME = {"about", "regarding", "teach", "teaches", "teaching", "sit", "sits", "work", "works"}
INTENT = re.compile(r"\b(prof|profs|professor|professors|dr|lecturer|lecturers|faculty)\b")
WHO_TEACHES = re.compile(r"\bwho\b.*\b(teach|teaches|teaching)\b")
# Words around a name that are not part of it.
FILLER = STOPWORDS | set(
    """prof profs professor professors dr lecturer lecturers faculty office offices room number
    email contact who whos whose name named called pillar from with list all any""".split()
)


@dataclass(frozen=True)
class Professor:
    name: str
    title: str
    pillars: tuple[str, ...]
    email: str | None
    office: str | None
    source: str
    checked_on: str | None

    @property
    def is_sample(self) -> bool:
        return self.source == "placeholder"

    @property
    def key(self) -> str:
        return "-".join(_words(self.name))

    @property
    def label(self) -> str:
        return f"{self.name} ({', '.join(self.pillars)})"


@dataclass(frozen=True)
class ProfessorResult:
    kind: Kind
    people: tuple[Professor, ...] = ()
    asked_for: str = ""


def load_professors(path: Path = DATA_FILE) -> list[Professor]:
    rows = json.loads(path.read_text(encoding="utf-8"))
    people = [Professor(**{**row, "pillars": tuple(row["pillars"])}) for row in rows]
    for person in people:
        if not person.source or not (person.is_sample or person.checked_on):
            raise ValueError(f"{person.name} needs a source and a checked_on date")
    if len({p.key for p in people}) != len(people):
        raise ValueError(f"Duplicate names in {path}")
    return people


def real_professors(path: Path = REAL_FILE) -> list[Professor]:
    """The collected records, or nobody if they haven't been collected."""
    return load_professors(path) if path.exists() else []


def _words(text: str) -> list[str]:
    text = re.sub(r"['’]s\b", "", text)
    return re.findall(r"[^\W_]+", simplify(text))


def _name_after_title(words: list[str]) -> list[str]:
    """A name follows its title: "prof tan about my exam" is about Tan."""
    title = next((i for i, w in enumerate(words) if INTENT.fullmatch(w)), -1)
    name = []
    for word in words[title + 1 :]:
        if word in FILLER or word in AFTER_NAME or word in PILLAR_IDS:
            if name:
                break
        else:
            name.append(word)
    return name


def directory_link(query: str) -> tuple[str, str]:
    """What was asked for, and the page of SUTD's site that lists it."""
    words = _words(query)
    pillar = next((w for w in words if w in PILLAR_IDS), None)
    name = _name_after_title(words) if INTENT.search(simplify(query)) else []
    if 1 <= len(name) <= 4:
        query = urlencode({"keyword": " ".join(name), "search-type": "people"})
        return " ".join(name).title(), f"{PEOPLE_URL}?{query}#tabs"
    if pillar:
        return pillar.upper(), f"{FACULTY_URL}?pillar-cluster={PILLAR_IDS[pillar]}"
    return "", FACULTY_URL


class ProfessorSearch:
    def __init__(self, people: list[Professor]):
        self.people = people
        self.is_sample = any(p.is_sample for p in people)
        self._names = {p: set(_words(p.name)) for p in people}
        self._vocabulary = {word for words in self._names.values() for word in words}

    def get(self, key: str) -> Professor | None:
        return next((p for p in self.people if p.key == key), None)

    @staticmethod
    def is_about_professors(query: str) -> bool:
        text = simplify(query)
        return bool(INTENT.search(text) or WHO_TEACHES.search(text))

    def is_named_in(self, query: str, min_words: int) -> bool:
        """Is the query just someone's name, even though it never says "professor"?"""
        words = {w for w in _words(query) if w not in FILLER}
        return len(words) >= min_words and bool(self._matching(words))

    def search(self, query: str) -> ProfessorResult:
        if NEGATION.search(simplify(query)):
            return ProfessorResult(Kind.NEGATED)
        words = [w for w in _words(query) if w not in FILLER]
        pillars = {w.upper() for w in words} & set(PILLARS)
        names = [w for w in words if w.upper() not in pillars]
        if self.is_about_professors(query):
            names = _name_after_title(_words(query)) or names
        asked_for = " ".join(names).title() or ", ".join(sorted(pillars))
        pool = [p for p in self.people if pillars <= set(p.pillars)]
        if not words:
            return ProfessorResult(Kind.NOT_FOUND)

        exact = self._matching(set(names), pool)
        # "Tan U-Xuan" loses its "u" as a filler word, so prefer a name given in full.
        in_full = tuple(p for p in exact if self._names[p] <= set(_words(query)))
        if len(in_full) == 1:
            exact = in_full
        if exact:
            # A pillar on its own describes a group, even if it has one member today.
            kind = Kind.FOUND if len(exact) == 1 and names else Kind.CHOICES
            return ProfessorResult(kind, exact, asked_for)

        # A near miss could be a different person, so always ask.
        repaired = {self._repair(w) for w in names}
        close = self._matching(repaired, pool) or tuple(
            p for p in pool if repaired & self._names[p]
        )
        return ProfessorResult(Kind.SUGGESTIONS if close else Kind.NOT_FOUND, close, asked_for)

    def _matching(self, words: set[str], pool: list[Professor] | None = None):
        return tuple(p for p in (self.people if pool is None else pool) if words <= self._names[p])

    def _repair(self, word: str) -> str:
        if word in self._vocabulary or len(word) < 4:
            return word
        limit = 1 if len(word) < 8 else 2
        options = [(OSA.distance(word, w), w) for w in self._vocabulary if len(w) > 3]
        distance, best = min(options, default=(limit + 1, word))
        if distance <= limit:
            return best
        return next((w for w in sorted(self._vocabulary) if w.startswith(word)), word)
