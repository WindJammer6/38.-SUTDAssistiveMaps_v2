"""The LLM agent, driven by a scripted fake model: no network, no cost.

These test the wiring and safety rules. How well a real LLM does is measured by evals/run.py.
"""

import json
import re
from types import SimpleNamespace

import pytest
from fakes import NOW, bus, bus_feed, forecast_feed, make_dialog
from langchain_core.language_models import BaseChatModel
from langchain_core.messages import AIMessage
from langchain_core.outputs import ChatGeneration, ChatResult

from sam.agent import (
    AgentError,
    CampusAgent,
    NoReplyError,
    in_wrong_language,
    load_model,
    make_tools,
    phrases,
    unsupported,
)
from sam.assistant import (
    CHAT_LIMIT,
    DAILY_LIMIT,
    LAST_QUESTION,
    LIMIT_REACHED,
    OUT_FOR_A_MINUTE,
    Assistant,
    LazyAgent,
)


class ScriptedModel(BaseChatModel):
    script: list
    seen: list = []

    @property
    def _llm_type(self):
        return "scripted"

    def bind_tools(self, tools, **kwargs):
        return self

    def _generate(self, messages, stop=None, run_manager=None, **kwargs):
        self.seen.append(messages)
        step = self.script[min(len(self.seen), len(self.script)) - 1]
        if isinstance(step, Exception):
            raise step
        return ChatResult(generations=[ChatGeneration(message=step.model_copy())])


def call(name, **args):
    return AIMessage("", tool_calls=[{"name": name, "args": args, "id": "1"}])


def make_agent(*script, dialog=None):
    dialog = dialog or make_dialog()
    model = ScriptedModel(script=list(script), seen=[])
    return CampusAgent(model, dialog, dialog.search), model


def tools(dialog=None):
    dialog = dialog or make_dialog()
    return {t.name: t for t in make_tools(dialog, dialog.search)}


# Tools


def test_search_tool_filters():
    result = json.loads(
        tools()["search_places"].invoke({"type": "think tank", "building": "2", "level": 3})
    )
    assert {p["code"] for p in result["places"]} == {"2.304", "2.305", "2.310", "2.311"}


def test_a_place_on_two_levels_is_found_on_both():
    for level in (1, 3):
        result = json.loads(tools()["search_places"].invoke({"building": "2", "level": level}))
        if level == 1:
            assert "2.101 and 2.302" in {p.get("code") for p in result["places"]}
        found = [p for p in make_dialog().search.places if p.name == "Auditorium"]
        assert level in found[0].floors
    record = json.loads(tools()["search_places"].invoke({"query": "auditorium"}))["places"][0]
    assert record["code"] == "2.101 and 2.302" and record["level"] == [1, 3]


def test_an_answer_naming_the_second_room_still_brings_the_place():
    agent, _ = make_agent(
        call("search_places", query="auditorium"),
        AIMessage("The Auditorium's upper door is 2.302."),
    )
    assert [p.code for p in agent.answer("way in upstairs?").places] == ["2.101"]


def test_similar_rooms_are_one_result():
    search = tools()["search_places"]

    def names(**args):
        places = json.loads(search.invoke(args))["places"]
        return [p.get("group") or p["name"] for p in places]

    assert {"Cohort classrooms", "Library"} <= set(names(query="study with friends"))
    assert "Think tanks" in names(query="group discussion")
    # Particular rooms are still listed one by one.
    assert "Think Tank 27" in names(type="Think Tank", building="1", level=6)
    assert "Think Tank 20" in names(query="think tanks in building 2 level 3")


def test_options_are_of_different_kinds():
    needs = ["self-study", "group discussion", "lounge"]
    found = json.loads(tools()["suggest_options"].invoke({"needs": needs}))["options"]
    names = [o["option"] for o in found]
    assert {"Cohort classrooms", "Think tanks", "Library", "Root Cove"} <= set(names)
    assert not any(re.search(r"\d", name) for name in names)  # no single rooms from a group
    assert len(names) == len(set(names)) <= 8 and all(o["about"] for o in found)
    assert json.loads(tools()["suggest_options"].invoke({"needs": ["zzz"]}))["options"] == []


def test_options_become_buttons_in_the_order_of_the_answer():
    options = "It depends:\n• Library: cubicles\n• Cohort classrooms: tables\nWhich one?"
    dialog = make_dialog()
    agent, _ = make_agent(call("suggest_options", needs=["self-study"]), AIMessage(options))
    sam = Assistant(dialog, agent)
    reply = sam.answer(1, "somewhere for my friends and I")
    assert reply.place is None
    assert [c.data for c in reply.choices] == ["Library", "group:Cohort classrooms"]
    assert "Cohort Classroom 1" in sam.pick(1, reply.choices[1].data).text


@pytest.mark.parametrize(
    "question, said, codes",
    [
        (
            "where can I print a model",
            "The 3D Prototyping Section (5.101-08), in the Fab Lab.",
            "8",
        ),
        ("where can I cut steel", "The Fab Lab, main entrance 5.101, has waterjet cutters.", "F"),
        ("fab lab and 3D printers", "The Fab Lab, and 5.101-08 inside it.", "F8"),
    ],
)
def test_a_place_inside_the_fab_lab_is_one_place(question, said, codes):
    agent, _ = make_agent(call("search_places", query="3D printing"), AIMessage(said))
    wanted = {"8": "5.101-08", "F": "Fab Lab"}
    assert {p.code for p in agent.answer(question).places} == {wanted[c] for c in codes}


def test_a_numbered_room_is_not_an_offer_of_its_group():
    agent, _ = make_agent(
        call("search_places", query="group discussion"),
        call("search_places", type="Think Tank"),
        AIMessage("Try Think Tank 1 (1.308)."),
    )
    answer = agent.answer("somewhere to talk")
    assert answer.groups == () and [p.code for p in answer.places] == ["1.308"]


def test_the_llm_can_look_up_a_whole_building():
    search = tools()["search_places"]
    for args in ({"query": "Building 1"}, {"building": "1"}, {"query": "block 1"}):
        found = json.loads(search.invoke(args))
        assert found["match"] == "building" and "Library" in found["about"] and found["levels"] == 7
    inside = json.loads(search.invoke({"building": "1", "level": 1}))
    assert "Library" in [p["name"] for p in inside["places"]]


def test_a_building_in_another_language_brings_its_photo_and_levels():
    said = "1号楼里有 Library。您要找哪个地方？"
    agent, _ = make_agent(call("search_places", query="Building 1"), AIMessage(said))
    reply = Assistant(make_dialog(), agent).answer(1, "1号楼在哪里？")
    assert reply.text == said and reply.pin.name == "Building 1" and reply.place is None
    assert [c.label for c in reply.choices][0] == "Level 1"
    agent, _ = make_agent(
        call("search_places", query="Building 1"),
        call("search_places", building="1", type="Think Tank", level=6),
        AIMessage("Try 1.603."),
    )
    reply = Assistant(make_dialog(), agent).answer(1, "哪里可以讨论？")
    assert reply.place.code == "1.603"  # it went on to look for a place inside


def test_nearby_tool():
    result = json.loads(tools()["find_nearby"].invoke({"place": "2.403", "type": "Think Tank"}))
    assert len(result["places"]) == 5
    assert {p["type"] for p in result["places"]} == {"Think Tank"}
    assert "error" in json.loads(tools()["find_nearby"].invoke({"place": "office of housing"}))


def test_search_tool_accepts_the_word_building():
    for building in ("2", "Building 2"):
        result = json.loads(
            tools()["search_places"].invoke({"type": "Studio", "building": building, "level": 5})
        )
        assert {p["code"] for p in result["places"]} >= {"2.518", "2.519"}


def test_outdoor_places_are_not_given_a_level():
    found = json.loads(tools()["search_places"].invoke({"query": "antique houses at the pond"}))
    assert found["places"][0]["where"] == "At the pond between Blocks 51 and 53"
    assert not {"building", "level"} & set(found["places"][0])


def test_the_auditorium_is_found_by_type():
    result = json.loads(tools()["search_places"].invoke({"type": "Auditorium"}))
    assert [p["code"] for p in result["places"]] == ["2.101 and 2.302"]


def test_other_limits_never_return_unrelated_places():
    result = json.loads(
        tools()["search_places"].invoke({"query": "swimming pool", "building": "2"})
    )
    assert result["places"] == []


def test_llm_is_told_every_named_place():
    agent, model = make_agent(AIMessage("I only help with SUTD."))
    agent.answer("hi there")
    prompt = model.seen[0][0].text
    for place in make_dialog().search.places:
        assert place.type in ("Think Tank", "Cohort Classroom") or place.name in prompt


def test_distances_are_whole_numbers():
    text = tools()["find_nearby"].invoke({"place": "2.403", "type": "Think Tank"})
    assert all(isinstance(p["metres"], int) for p in json.loads(text)["places"])


def test_text_tools():
    dialog = make_dialog(
        rain=forecast_feed("Showers"), buses=bus_feed({"96449": {"20": [bus(240)]}})
    )
    named = tools(dialog)
    assert "4 min" in named["get_bus_times"].invoke({"service": "bus 20"})
    assert "does not stop" in named["get_bus_times"].invoke({"service": "999"})
    assert "Showers" in named["get_rain_forecast"].invoke({})
    trains = named["get_train_times"].invoke({})
    assert "To Bukit Panjang: 2:" in trains and "Sun and public holidays" in trains
    assert "Gomgom" in named["find_services"].invoke({"kind": "food", "query": "halal"})
    assert not any("prof" in name for name in named)  # those questions get a link instead


# The graph


def test_agent_uses_a_tool_then_answers():
    agent, model = make_agent(
        call("search_places", query="it care"),
        AIMessage("Try IT Care, 2.204, Building 2, Level 2."),
    )
    answer = agent.answer("my laptop is broken")
    assert [p.code for p in answer.places] == ["2.204"]
    assert answer.tools_used == ("search_places",)
    assert model.seen[0][0].type == "system"


def test_invented_details_are_sent_back_once():
    agent, model = make_agent(
        call("search_places", query="it care"),
        AIMessage("IT Care is in 2.777."),
        AIMessage("IT Care is in 2.204."),
    )
    assert agent.answer("laptop").text == "IT Care is in 2.204."
    assert "2.777" in model.seen[-1][-1].text


@pytest.mark.parametrize(
    "script",
    [
        [AIMessage("It's in 2.777.")],  # keeps inventing
        [AIMessage("")],  # empty, such as a refusal
        [call("get_rain_forecast")],  # never stops calling tools
        [ConnectionError("down")],
    ],
)
def test_bad_runs_raise_instead_of_answering(script):
    agent, _ = make_agent(*script)
    with pytest.raises(AgentError):
        agent.answer("laptop")


def test_only_a_failure_of_the_llm_itself_is_free():
    failed, _ = make_agent(ConnectionError("down"))
    with pytest.raises(NoReplyError):
        failed.answer("laptop")
    rejected, _ = make_agent(AIMessage("It's in 2.777."))
    with pytest.raises(AgentError) as error:
        rejected.answer("laptop")
    assert not isinstance(error.value, NoReplyError)
    with pytest.raises(NoReplyError):
        LazyAgent(lambda: 1 / 0).answer("laptop")  # such as a missing key


def test_answers_without_a_tool_are_nudged_once():
    agent, model = make_agent(
        AIMessage("Ask the hostel team."),
        call("search_places", query="office of housing"),
        AIMessage("Office of Housing, 61.208."),
    )
    assert [p.code for p in agent.answer("hostel application").places] == ["61.208"]
    agent, model = make_agent(AIMessage("I only help with SUTD."))
    answer = agent.answer("capital of France")
    assert len(model.seen) == 2 and answer.places == ()


def test_an_english_answer_to_a_chinese_question_is_sent_back_once():
    english = "The Library is in Building 1, Level 1. It is a place for reading."
    lookup = call("search_places", query="library")
    agent, model = make_agent(lookup, AIMessage(english), AIMessage("图书馆 (Library) 在1号楼。"))
    assert agent.answer("图书馆在哪里？").text == "图书馆 (Library) 在1号楼。"
    assert "some of your answer is in English" in model.seen[-1][-1].text
    agent, model = make_agent(lookup, AIMessage(english))
    assert agent.answer("图书馆在哪里？").text == english  # still better than no answer
    assert len(model.seen) == 3
    agent, model = make_agent(lookup, AIMessage(english))
    assert agent.answer("where is it").text == english and len(model.seen) == 2


@pytest.mark.parametrize(
    "question, answer, wrong",
    [
        ("TT20在几楼？", "Think Tank 20 is on Level 3.", True),
        ("TT20在几楼？", "Think Tank 20 (2.305) 在 Building 2 的三楼。", False),
        ("¿Dónde está el gimnasio?", "Gym (61.103). A gym with exercise equipment.", True),
        ("¿Dónde está el gimnasio?", "El Fitness Centre / Gym está en Building 61.", False),
        ("Où imprimer ?", "À la Library. It has rooms to book and desks for study.", True),
        ("Perpustakaan di mana?", "Di Office of Housing, Building 1, Level 1.", False),
        ("where is the gym", "Gym (61.103). A gym with exercise equipment.", False),
        ("where is 图书馆 in the campus please", "Library, Building 1", False),
    ],
)
def test_the_language_check(question, answer, wrong):
    descriptions = phrases("A gym with exercise equipment.")
    assert in_wrong_language(question, answer, descriptions) is wrong


def test_the_halal_warning_is_added_by_code():
    agent, _ = make_agent(
        call("find_services", kind="food", query="halal"), AIMessage("Gomgom has halal food.")
    )
    assert "check with the stall" in agent.answer("halal?").text


@pytest.mark.parametrize(
    "answer, problems",
    [
        ("Think Tank 20 is 2.305, Level 3.", []),
        ("1. Think Tank 20 (2.305)", []),
        ("Think Tank 20 is 2.306.", ["2.306"]),
        ("Think Tank 20 is on Level 4.", ["4"]),
        ("Try the Swimming Pool.", ["Swimming Pool"]),
        ("Email help@sutd.edu.sg", ["help@sutd.edu.sg"]),
        ("I don't know.", []),
    ],
)
def test_fact_check(answer, problems):
    evidence = '{"code": "2.305", "name": "Think Tank 20", "level": 3}'
    assert unsupported(answer, evidence, make_dialog().search.places) == problems


# Who answers


class FakeAgent:
    def __init__(self, text="Try 2.204.", error=None):
        self.calls, self.text, self.error = [], text, error

    def answer(self, question, background=""):
        self.calls.append((question, background))
        if self.error:
            raise self.error
        return SimpleNamespace(text=self.text, places=(), tools_used=(), groups=(), building=None)


def make_assistant(agent, clock=lambda: 1000.0, now=lambda: NOW):
    return Assistant(make_dialog(), agent, clock=clock, now=now)


@pytest.mark.parametrize(
    "message", ["TT20", "food", "prof ada", "near me", "hi", "auditorium", "think tanks"]
)
def test_clear_questions_never_reach_the_llm(message):
    agent = FakeAgent()
    make_assistant(agent).answer(1, message)
    assert not agent.calls


def test_unclear_questions_reach_the_llm():
    agent = FakeAgent()
    assert make_assistant(agent).answer(1, "my laptop is broken").text == "Try 2.204."
    assert "Wednesday 23 December 2026, 2:00 pm" in agent.calls[0][1]


def test_the_llm_is_told_the_username():
    agent = FakeAgent()
    sam = make_assistant(agent)
    sam.answer(1, "my laptop is broken", "@tan_wei")
    assert "The user's Telegram username: @tan_wei" in agent.calls[0][1]
    sam.answer(2, "my laptop is broken")  # not everyone has one
    assert "username" not in agent.calls[1][1]


def test_falls_back_when_the_agent_fails():
    sam = make_assistant(FakeAgent(error=AgentError("quota")))
    assert "Did you mean" in sam.answer(1, "my laptop is broken").text


def test_agent_sees_recent_turns_of_that_chat_only():
    time = SimpleNamespace(now=1000.0)
    agent = FakeAgent()
    sam = make_assistant(agent, clock=lambda: time.now)
    sam.answer(1, "TT20")
    sam.answer(1, "how high up is it")
    assert "TT20" in agent.calls[-1][1] and "2.305" in agent.calls[-1][1]
    sam.answer(2, "how high up is it")
    assert "TT20" not in agent.calls[-1][1]
    time.now += 601
    sam.answer(1, "how high up is it")
    assert "TT20" not in agent.calls[-1][1]


def test_shared_locations_never_reach_the_llm():
    agent = FakeAgent()
    sam = make_assistant(agent)
    sam.pick(1, sam.locate(1.34123, 103.96345).choices[0].data)
    sam.answer(1, "how high up is it")
    assert "1.34123" not in agent.calls[0][1] and "103.96" not in agent.calls[0][1]


def test_limits():
    day = SimpleNamespace(now=NOW)
    agent = FakeAgent()
    sam = make_assistant(agent, now=lambda: day.now)
    for _ in range(CHAT_LIMIT + 5):
        sam.answer(1, "my laptop is broken")
    assert len(agent.calls) == CHAT_LIMIT
    for chat in range(2, 50):
        for _ in range(CHAT_LIMIT):
            sam.answer(chat, "my laptop is broken")
    assert len(agent.calls) == DAILY_LIMIT
    day.now = NOW.replace(day=24)
    sam.answer(1, "my laptop is broken")
    assert len(agent.calls) == DAILY_LIMIT + 1


def test_failed_questions_are_given_back():
    agent = FakeAgent(error=NoReplyError("GoogleRateLimitError"))
    sam = make_assistant(agent)
    for _ in range(CHAT_LIMIT + 5):
        assert LIMIT_REACHED not in sam.answer(1, "my laptop is broken").text
    agent.calls, agent.error = [], None
    for _ in range(CHAT_LIMIT + 5):
        sam.answer(1, "my laptop is broken")
    assert len(agent.calls) == CHAT_LIMIT


def test_rejected_answers_still_count():
    agent = FakeAgent(error=AgentError("Unsupported details"))
    sam = make_assistant(agent)
    for _ in range(CHAT_LIMIT + 5):
        sam.answer(1, "my laptop is broken")
    assert len(agent.calls) == CHAT_LIMIT


def test_people_are_told_about_the_limit():
    sam = make_assistant(FakeAgent())
    for _ in range(CHAT_LIMIT):
        assert LIMIT_REACHED not in sam.answer(1, "my laptop is broken").text
    assert LIMIT_REACHED in sam.answer(1, "my laptop is broken").text
    assert LIMIT_REACHED not in sam.answer(1, "TT20").text  # it never needed the LLM
    assert LIMIT_REACHED not in sam.answer(2, "my laptop is broken").text


def test_very_long_messages_stay_out_of_the_llm():
    agent = FakeAgent()
    make_assistant(agent).answer(1, "zzqxv " * 200)
    assert not agent.calls


@pytest.mark.parametrize(
    "name, variable",
    [
        ("anthropic:claude-haiku-5-5", "ANTHROPIC_API_KEY"),
        ("google_genai:gemini-3.5-flash-lite", "GOOGLE_API_KEY"),
    ],
)
def test_providers_load_and_accept_the_tools(monkeypatch, name, variable):
    monkeypatch.setenv(variable, "fake")
    dialog = make_dialog()
    CampusAgent(load_model(name), dialog, dialog.search)


def test_questions_about_surroundings_reach_the_llm():
    agent = FakeAgent()
    make_assistant(agent).answer(1, "which smoking area is closest to 2.403")
    assert agent.calls
    text = make_assistant(None).answer(1, "which smoking area is closest to 2.403").text
    assert text.startswith('I don\'t have "smoking area" in my records')


# The question set


@pytest.mark.parametrize(
    "name, size", [("questions.json", 100), ("holdout.json", 25), ("purpose.json", 12)]
)
def test_question_set_is_sound(name, size):
    from pathlib import Path

    cases = json.loads((Path(__file__).parents[1] / "evals" / name).read_text(encoding="utf-8"))
    assert len(cases) >= size
    assert len({(c.get("before"), c["q"]) for c in cases}) == len(cases)
    codes = {code for p in make_dialog().search.places for code in p.codes}
    for case in cases:
        assert {"all", "any", "none", "admit"} & set(case), case
        for want in [*case.get("all", []), *case.get("any", [])]:
            if want[0].isdigit() and "." in want[:-1]:
                assert want in codes, want


def test_people_are_told_as_they_use_their_last_question():
    agent = FakeAgent()
    sam = make_assistant(agent)
    replies = [sam.answer(1, "my laptop is broken").text for _ in range(CHAT_LIMIT)]
    assert [LAST_QUESTION in text for text in replies] == [False] * (CHAT_LIMIT - 1) + [True]
    assert LAST_QUESTION not in sam.answer(2, "my laptop is broken").text  # another chat has more


@pytest.mark.parametrize("hour, back", [(9, "by 4 pm today"), (18, "by 4 pm tomorrow")])
def test_people_are_told_when_googles_day_limit_is_reached(hour, back):
    agent = FakeAgent(error=NoReplyError("GoogleRateLimitError", "day"))
    sam = make_assistant(agent, now=lambda: NOW.replace(hour=hour))
    text = sam.answer(1, "my laptop is broken").text
    assert f"It will be back {back}." in text and text.endswith("Did you mean:")
    assert "4 pm" in sam.answer(1, "图书馆在哪里").text
    assert "4 pm" not in sam.answer(1, "TT20").text  # it never needed the LLM


def test_a_busy_minute_and_other_failures():
    agent = FakeAgent(error=NoReplyError("GoogleRateLimitError", "minute"))
    sam = make_assistant(agent)
    assert OUT_FOR_A_MINUTE in sam.answer(1, "my laptop is broken").text
    agent.error = NoReplyError("ConnectError")
    assert "harder questions" not in sam.answer(1, "my laptop is broken").text


@pytest.mark.parametrize(
    "message, limit",
    [
        ("429 RESOURCE_EXHAUSTED GenerateRequestsPerDayPerProjectPerModel-FreeTier", "day"),
        ("429 RESOURCE_EXHAUSTED GenerateRequestsPerMinutePerProjectPerModel-FreeTier", "minute"),
        ("500 INTERNAL", ""),
    ],
)
def test_the_agent_says_which_limit_was_reached(message, limit):
    class FailingGraph:
        def invoke(self, *_):
            raise RuntimeError(message)

    agent = CampusAgent.__new__(CampusAgent)
    agent.graph = FailingGraph()
    with pytest.raises(NoReplyError) as caught:
        agent.answer("hello")
    assert caught.value.limit == limit
