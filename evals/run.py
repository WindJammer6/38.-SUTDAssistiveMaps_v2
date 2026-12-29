"""Scores SAM on evals/questions.json.

    python evals/run.py            simple search only: free, no network
    python evals/run.py --agent    with the LLM in LLM_MODEL: costs money or free-tier quota

Bus, rain and train disruption data are faked, so the right answers never change. Each reply is
one of:
  correct   has what the question needs
  unsure    didn't answer, but didn't mislead either
  WRONG     gave a place, time or number that isn't the answer

A question can need a number of "options", as buttons, or "one" place.

With --agent it also reports every question where the LLM failed and SAM fell back to the simple
reply. Rate limits are waited out, so they don't count against the model.
"""

import argparse
import json
import os
import re
import sys
import time
from collections import Counter, defaultdict
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path += [str(ROOT / "src"), str(ROOT / "tests")]

from fakes import NOW, alerts_feed, bus, bus_feed, forecast_feed, make_dialog  # noqa: E402

from sam.assistant import Assistant  # noqa: E402
from sam.professors import ProfessorSearch  # noqa: E402

QUESTIONS = ROOT / "evals" / "questions.json"
BUSES = {
    "96449": {"20": [bus(240)]},
    "96441": {"20": [bus(480)]},
    "96049": {"2": [bus(720)], "5": [bus(300)], "24": [bus(600)]},
    "96041": {"2": [bus(720)], "5": [bus(300)], "24": [bus(600)]},
}
FACT = re.compile(r"\b\d{1,2}\.\d{3}|\blevel \d|\bbuilding \d|\d+ min\b", re.I)


def load_questions(path: Path = QUESTIONS) -> list[dict]:
    return json.loads(path.read_text(encoding="utf-8"))


class Recorder:
    """Passes questions to the agent, waits out rate limits, and notes what happened."""

    def __init__(self, agent):
        self._agent = agent
        self.note = ""
        self.seconds = 0.0

    def answer(self, question: str, background: str = ""):
        from sam.agent import AgentError

        for wait in (20, 40, None):
            started = time.perf_counter()
            try:
                found = self._agent.answer(question, background)
            except AgentError as error:
                detail = f"{error}: {error.__cause__ or ''}"
                limited = "429" in detail or "RESOURCE_EXHAUSTED" in detail
                if limited and wait and "PerDay" not in detail:
                    time.sleep(wait)
                    continue
                quota = " ".join(re.findall(r"quota(?:Id|Value)\W+([\w-]+)", detail))
                self.note = f"FAILED {' '.join(detail.split())[:150]} {quota}"
                raise
            self.seconds = time.perf_counter() - started
            self.note = "used " + (", ".join(found.tools_used) or "no tools")
            return found


def make_assistant(model_name: str | None, limiter=None) -> Assistant:
    dialog = make_dialog(
        ProfessorSearch([]),
        rain=forecast_feed("Light Rain"),
        buses=bus_feed(BUSES),
        alerts=alerts_feed(),
    )
    if not model_name:
        return Assistant(dialog)
    from sam.agent import CampusAgent, load_model

    agent = CampusAgent(load_model(model_name, rate_limiter=limiter), dialog, dialog.search)
    return Assistant(dialog, Recorder(agent), now=lambda: NOW)  # the fake forecast's afternoon


def grade(case: dict, reply) -> str:
    said = "\n".join([reply.text, *(c.label for c in reply.choices)]).lower()
    # Repeating a detail from the question isn't a claim.
    facts = set(FACT.findall(said)) - set(FACT.findall(case["q"].lower()))
    states_fact = bool(facts) or bool(reply.place)
    if any(bad.lower() in said for bad in case.get("none", [])):
        return "WRONG"
    if case.get("admit"):
        # Offering "did you mean" is fine; asserting a fact is not.
        return "WRONG" if states_fact and reply.sure else "correct"
    if len(reply.choices) < case.get("options", 0) or (case.get("one") and not reply.place):
        return "WRONG" if states_fact and reply.sure else "unsure"
    has_all = all(want.lower() in said for want in case.get("all", []))
    has_any = not case.get("any") or any(want.lower() in said for want in case["any"])
    if has_all and has_any:
        return "correct"
    return "WRONG" if states_fact and reply.sure else "unsure"


def ask(case: dict, model_name: str | None, limiter=None) -> dict:
    sam = make_assistant(model_name, limiter)  # a fresh one, so questions can't affect each other
    if case.get("before"):
        sam.answer(1, case["before"])
    reply = sam.answer(1, case["q"])
    recorder = sam._agent
    return {
        "q": case["q"],
        "group": case["group"],
        "outcome": grade(case, reply),
        "reply": "\n".join([reply.text, *(c.label for c in reply.choices)]),
        "agent": recorder.note if recorder else "",
        "seconds": round(recorder.seconds, 1) if recorder else 0.0,
    }


def main() -> None:
    sys.stdout.reconfigure(encoding="utf-8")
    parser = argparse.ArgumentParser()
    parser.add_argument("--agent", action="store_true", help="use the LLM in LLM_MODEL")
    parser.add_argument("--show", action="store_true", help="print replies that weren't correct")
    parser.add_argument("--workers", type=int, default=4, help="lower this if you hit rate limits")
    parser.add_argument("--file", type=Path, default=QUESTIONS, help="another question file")
    parser.add_argument("--rpm", type=int, default=14, help="requests a minute; Gemini free: 15")
    parser.add_argument("--save", type=Path, help="write every reply to this JSON file")
    args = parser.parse_args()
    model_name = os.environ.get("LLM_MODEL") if args.agent else None
    if args.agent and not model_name:
        raise SystemExit("Set LLM_MODEL first. See README.md.")

    limiter = None
    if model_name:
        from langchain_core.rate_limiters import InMemoryRateLimiter

        limiter = InMemoryRateLimiter(requests_per_second=args.rpm / 60, max_bucket_size=1)
    cases = load_questions(args.file)
    with ThreadPoolExecutor(args.workers) as pool:
        results = list(pool.map(lambda case: ask(case, model_name, limiter), cases))

    groups: dict[str, Counter] = defaultdict(Counter)
    for r in results:
        groups[r["group"]][r["outcome"]] += 1
        if r["outcome"] == "WRONG" or (args.show and r["outcome"] != "correct"):
            print(f"{r['outcome']}: {r['q']}  [{r['agent']}]")
            print(f"    {' / '.join(r['reply'].splitlines())[:300]}")
    if args.save:
        args.save.write_text(json.dumps(results, ensure_ascii=False, indent=1), encoding="utf-8")
    print(f"\n{'':20}correct  unsure  WRONG")
    total = Counter()
    for name, counts in groups.items():
        total += counts
        print(f"{name:20}{counts['correct']:7}{counts['unsure']:8}{counts['WRONG']:7}")
    print(f"{'TOTAL of ' + str(len(cases)):20}{total['correct']:7}{total['unsure']:8}", end="")
    print(f"{total['WRONG']:7}")
    if model_name:
        times = sorted(r["seconds"] for r in results if r["agent"].startswith("used"))
        failed = [r for r in results if r["agent"].startswith("FAILED")]
        print(f"LLM answered {len(times)}, failed on {len(failed)}")
        for r in failed:
            print(f"  {r['q']}: {r['agent']}")
        if times:
            print(f"Including waits: median {times[len(times) // 2]} s, slowest {times[-1]} s")


if __name__ == "__main__":
    main()
