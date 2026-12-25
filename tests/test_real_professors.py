"""Professor search on records shaped like SUTD's, and the script that collects them.

The people here are invented, so these tests also run where the collected file is absent.
"""

import sys
from pathlib import Path

import pytest
from fakes import make_dialog

from sam.professors import Professor, ProfessorSearch

sys.path.append(str(Path(__file__).resolve().parents[1] / "scripts"))
from fetch_professors import read_card, read_cards, read_office, tidy_name  # noqa: E402

PAGE = "https://www.sutd.edu.sg/profile/someone/"


def person(name, office, *pillars, title="Associate Professor"):
    return Professor(name, title, pillars, "someone@sutd.edu.sg", office, PAGE, "2026-12-24")


PEOPLE = [
    person("Quux Mei Ling", "1.402.02", "ISTD"),
    person("Quux Boon Wah", "9.999.01", "SMT"),
    person("Zorblat Ashraf A.", None, "HASS"),
    *(person(f"Teacher{chr(97 + n)} Example", None, "SMT") for n in range(9)),
]


@pytest.fixture
def dialog():
    return make_dialog(ProfessorSearch(PEOPLE))


@pytest.mark.parametrize(
    "message",
    [
        "prof mei ling",
        "Where is Prof Quux Mei Ling's office?",
        "how do I email prof mei ling about my exam",
        "Quux Mei Ling",
        "istd prof quux",
    ],
)
def test_finds_the_office_email_and_area(dialog, message):
    reply = dialog.answer(1, message)
    assert "Office: 1.402.02 (Building 1, Level 4)" in reply.text
    assert "someone@sutd.edu.sg" in reply.text
    assert f"From SUTD's site on 24 Dec 2026:\n{PAGE}" in reply.text
    # The campus data calls this area the HASS office, but other pillars sit there too.
    assert reply.pin.name == "Office area 1.402" and "not the exact room" in reply.text
    assert reply.place is None and "Humanities" not in reply.text


def test_unknown_area_or_missing_office_has_no_pin(dialog):
    far = dialog.answer(1, "prof boon wah")
    assert "Office: 9.999.01" in far.text and far.pin is None and "The map shows" not in far.text
    none = dialog.answer(1, "prof zorblat")
    assert "Office: not listed\n" in none.text and none.pin is None


def test_shared_names_are_a_choice(dialog):
    reply = dialog.answer(1, "prof quux")
    assert [c.label for c in reply.choices] == ["Quux Mei Ling (ISTD)", "Quux Boon Wah (SMT)"]
    assert "9.999.01" in dialog.pick(1, reply.choices[1].data).text


def test_a_full_name_beats_one_that_only_overlaps():
    people = [person("Quux U-Xuan", None, "EPD"), person("Quux Mei Xuan", None, "SMT")]
    text = make_dialog(ProfessorSearch(people)).answer(1, "prof Quux U-Xuan").text
    assert text.startswith("Quux U-Xuan\n")


def test_a_long_pillar_list_links_to_the_rest(dialog):
    reply = dialog.answer(1, "SMT professors")
    assert len(reply.choices) == 8 and "I found 10 for SMT" in reply.text
    assert "?pillar-cluster=45" in reply.text


def test_someone_missing_gets_sutds_own_search(dialog):
    text = dialog.answer(1, "prof wxyzzy").text
    assert "I don't have a professor matching Wxyzzy" in text and "keyword=wxyzzy" in text


# The collecting script

CARD = "hover:bg-global-surface-active-light w-full"
LISTING_PAGE = f"""
<a class="{CARD}" href="{PAGE}" target="_blank"><h6>Prof QUUX Mei Ling</h6><p>Professor</p>
<div>mei_quux <div><svg><path d="M1"></path></svg></div> sutd.edu.sg</div>
<span>ISTD</span><span>ITRUST</span></a>
<a class="{CARD}" href="https://elsewhere.example/x"><h6>GONE Person</h6><p>Former Head</p></a>
<div class="{CARD}"><h6>ADJUNCT Person (Pat)</h6><p>Adjunct Lecturer</p>
<div>pat <div><svg></svg></div> sutd.edu.sg</div><span>ASD</span></div>
<nav><span>1</span><span>…</span><span>16</span></nav>
"""


def test_cards_are_read_with_and_without_a_profile():
    cards = read_cards(LISTING_PAGE)
    assert [url for url, _ in cards] == [PAGE, "https://elsewhere.example/x", ""]
    first, adjunct = read_card(*cards[0]), read_card(*cards[2])
    assert first["name"] == "Quux Mei Ling" and first["title"] == "Professor"
    assert first["pillars"] == ["ISTD"] and first["email"] == "mei_quux@sutd.edu.sg"
    assert adjunct["pillars"] == ["ASD"] and adjunct["source"].endswith("/faculty/")


def test_office_is_read_only_from_its_label():
    page = "<div><div>OFFICE</div> </div> <div class='x'><div><div>1.402.02</div></div></div>"
    assert read_office(page) == "1.402.02"
    assert read_office("<p>Published in vol 1.402.02</p>") is None


@pytest.mark.parametrize(
    "raw, name",
    [
        ("Prof LOW Hong Yee", "Low Hong Yee"),
        ("KASSIM Ashraf A.", "Kassim Ashraf A."),
        ("NG Wei", "Ng Wei"),
    ],
)
def test_names_are_tidied(raw, name):
    assert tidy_name(raw) == name
