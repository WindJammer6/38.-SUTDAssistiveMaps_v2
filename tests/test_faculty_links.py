"""Without real records, professor questions link to SUTD's own pages."""

import pytest
from fakes import make_dialog
from test_stage4 import call, make_agent

from sam import dialog as dialog_module
from sam.professors import FACULTY_URL, ProfessorSearch, directory_link, real_professors


@pytest.fixture
def dialog():
    return make_dialog(ProfessorSearch([]))


@pytest.mark.parametrize(
    "message, name",
    [
        ("prof tan", "tan"),
        ("where is Professor Tan's office?", "tan"),
        ("how do I email prof tan about my exam", "tan"),
        ("Dr Mei Ling Tan", "mei+ling+tan"),
        ("istd prof tan", "tan"),
    ],
)
def test_a_name_opens_the_people_search(dialog, message, name):
    text = dialog.answer(1, message).text
    assert f"/search-result/?keyword={name}&search-type=people#tabs\n" in text
    assert "Sample" not in text


@pytest.mark.parametrize(
    "message, number", [("istd professors", 11), ("list the HASS faculty", 56)]
)
def test_a_pillar_opens_its_faculty_list(dialog, message, number):
    assert f"{FACULTY_URL}?pillar-cluster={number}\n" in dialog.answer(1, message).text


def test_no_name_or_an_odd_one_opens_the_whole_list():
    assert directory_link("professors") == ("", FACULTY_URL)
    assert directory_link("prof one two three four five")[1] == FACULTY_URL


def test_names_cannot_change_the_link():
    url = directory_link("prof tan&search-type=x#y https://evil.example")[1]
    assert url.startswith("https://www.sutd.edu.sg/") and "evil.example" not in url


def test_declined_names_get_no_link(dialog):
    assert "https" not in dialog.answer(1, "I don't want prof tan").text


def test_places_named_after_a_pillar_still_win(dialog):
    assert dialog.answer(1, "ISTD").place.code == "1.502"


def test_without_the_collected_file_the_bot_links_instead(tmp_path, monkeypatch):
    nobody = real_professors(tmp_path / "missing.json")
    assert nobody == []
    monkeypatch.setattr(dialog_module, "real_professors", lambda: nobody)
    text = dialog_module.build_dialog(None).answer(1, "prof ada").text
    assert text.count("https://www.sutd.edu.sg/") == 1 and "Sample" not in text


def test_the_agent_passes_the_link_on(dialog):
    url = directory_link("prof tan")[1]
    from langchain_core.messages import AIMessage

    agent, _ = make_agent(call("find_professor", query="prof tan"), AIMessage(url), dialog=dialog)
    assert agent.answer("who is tan").text == url
