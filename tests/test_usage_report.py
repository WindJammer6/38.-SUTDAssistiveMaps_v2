"""The usage table in README.md, and the log lines it is counted from."""

import logging
import re
import sys
from datetime import datetime
from pathlib import Path

from fakes import make_dialog
from langchain_core.messages import AIMessage
from test_stage4 import call, make_agent

from sam.assistant import Assistant

sys.path.append(str(Path(__file__).resolve().parents[1] / "scripts"))
import usage_report as report  # noqa: E402

USAGE = {
    "bill": 0.0,
    "alert": 20.0,
    "hours": 25.0,
    "simple": 30,
    "agent": 10,
    "tokens_in": 1_000_000,
    "tokens_out": 100_000,
    "people": 12,
    "people_ever": 1_340,
}


def test_sam_writes_the_lines_the_report_counts(caplog, monkeypatch):
    caplog.set_level(logging.INFO)
    spent = {"input_tokens": 900, "output_tokens": 40, "total_tokens": 940}
    agent, _ = make_agent(
        call("search_places", query="library"),
        AIMessage("The library is what you need.", usage_metadata=spent),
    )
    sam = Assistant(make_dialog(), agent)
    sam.answer(1, "TT20")
    sam.answer(1, "somewhere calm for a group discussion please")
    lines = [f"{r.levelname} {r.name} {r.getMessage()}" for r in caplog.records]
    assert sum(line.startswith(report.SIMPLE) for line in lines) == 1
    assert sum(line.startswith(report.AGENT) for line in lines) == 1
    tokens = [m.groups() for line in lines if (m := re.search(report.TOKENS, line))]
    assert tokens == [("0", "0"), ("900", "40")]
    assert not any("calm" in line or "TT20" in line for line in lines)  # never what people asked


def test_table():
    table = report.render(USAGE, datetime(2027, 1, 5, 9, 30))
    assert "| January 2027 so far |" in table
    assert "| People on the main bot | 12 | 1,340 ever | |" in table
    assert report.last_total(table) == 1340 and report.last_total("a new page") == 0
    assert "| US$0.00 | US$20 alert | `░░░░░░░░░░` 0% |" in table
    assert "| 25.0 | 100 free | `██░░░░░░░░` 25% |" in table
    assert "| 10 | 40 asked | `██░░░░░░░░` 25% |" in table
    assert "US$0.5500 if paid" in table
    assert "0%" in report.render({**USAGE, "simple": 0, "agent": 0}, datetime(2027, 1, 5))


def test_only_the_marked_part_of_the_page_changes():
    page = f"top\n{report.START}\nold\n{report.END}\nbottom"
    assert report.insert(page, "new") == f"top\n{report.START}\nnew\n{report.END}\nbottom"
