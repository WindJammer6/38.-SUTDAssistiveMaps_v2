"""Questions in other languages go to the LLM; the simple search only knows English."""

import pytest
from fakes import bus, bus_feed, make_dialog
from langchain_core.messages import AIMessage
from test_stage4 import call, make_agent

from sam.agent import AgentError, unsupported
from sam.assistant import ENGLISH_ONLY, Assistant, is_english
from sam.search import CampusSearch


class Agent:
    def __init__(self, failing=False):
        self.failing, self.asked = failing, []

    def answer(self, question, background=""):
        from sam.agent import AgentAnswer

        self.asked.append(question)
        if self.failing:
            raise AgentError("429")
        return AgentAnswer("图书馆在1号楼", (), ("search_places",))


OTHER = ["图书馆在哪里", "நூலகம் எங்கே", "perpustakaan di mana", "¿Dónde está el gimnasio?"]


@pytest.mark.parametrize("message", [*OTHER, "bus 24 kapan datang", "TT20 在哪里", "도서관"])
def test_other_languages_are_noticed(message):
    assert not is_english(message)


@pytest.mark.parametrize(
    "message", ["library", "where's TT20?", "café near me", "bus 24", "makan where", "👍", "2.305"]
)
def test_english_is_left_to_the_simple_search(message):
    assert is_english(message)


def test_every_place_name_counts_as_english():
    search: CampusSearch = make_dialog().search
    names = {name for p in search.places for name in (p.name, *p.alt_names)}
    assert [name for name in names if not is_english(name)] == []


def test_the_llm_answers_even_if_the_simple_search_knows_a_word():
    agent = Agent()
    sam = Assistant(make_dialog(buses=bus_feed({"96049": {"24": [bus(300)]}})), agent)
    assert sam.answer(1, "bus 24 什么时候到").text == "图书馆在1号楼"
    assert len(agent.asked) == 1
    sam.answer(1, "bus 24")
    assert len(agent.asked) == 1


@pytest.mark.parametrize("message", ["图书馆在哪里", "cuaca"])
def test_when_the_llm_is_unavailable_it_says_so(message):
    for agent in (Agent(failing=True), None):
        assert Assistant(make_dialog(), agent).answer(1, message).text == ENGLISH_ONLY


def test_when_the_llm_is_unavailable_a_room_code_still_works():
    sam = Assistant(make_dialog(), Agent(failing=True))
    assert sam.answer(1, "2.305 在哪里").place.code == "2.305"


def test_a_room_code_inside_chinese_still_brings_its_photo():
    agent, model = make_agent(
        call("search_places", query="Think Tank 20"), AIMessage("Think Tank 20在2.305室,2号楼3层。")
    )
    answer = agent.answer("TT20在哪里")
    assert [p.code for p in answer.places] == ["2.305"]
    assert "Reply in the language of the question" in model.seen[0][0].text


def test_a_link_followed_by_chinese_is_still_known():
    assert unsupported("请看https://sutd.edu.sg/a。谢谢", "https://sutd.edu.sg/a", []) == []
    assert unsupported("请看https://sutd.edu.sg/b。谢谢", "https://sutd.edu.sg/a", [])


def test_the_halal_warning_is_added_in_other_languages():
    agent, _ = make_agent(call("find_services", kind="food"), AIMessage("Gomgom 有清真食品。"))
    assert "can't confirm halal certification" in agent.answer("哪里有清真食物").text
