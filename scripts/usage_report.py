"""Puts this month's usage in README.md: Azure's bill and awake time, and what Gemini was used for.

    python scripts/usage_report.py

Sign in first with `az login`. It only reads from Azure, and counts every copy of SAM there.
"""

import re
from datetime import UTC, datetime, timedelta, timezone
from pathlib import Path

import httpx
from azure.identity import AzureCliCredential

README = Path(__file__).resolve().parents[1] / "README.md"
START, END = "<!-- usage:start -->", "<!-- usage:end -->"
AZURE, LOGS = "https://management.azure.com", "https://api.loganalytics.io"

FREE_HOURS = 100  # Container Apps' free month, for 0.5 CPU and 1 GB
PRICE_IN, PRICE_OUT = 0.30, 2.50  # US$ per million tokens, Gemini 3.5 Flash-Lite's paid tier

# The lines SAM writes to its log.
SIMPLE = "INFO sam.assistant Answered by the simple search"
AGENT = "INFO sam.assistant Answered by the agent"
TOKENS = r"^INFO sam.agent LLM call: (\d+) tokens in, (\d+) out"

QUERY = f"""
ContainerAppConsoleLogs_CL
| where TimeGenerated >= startofmonth(now())
| summarize seconds = (max(TimeGenerated) - min(TimeGenerated)) / 1s,
    by_search = countif(Log_s startswith "{SIMPLE}"),
    by_agent = countif(Log_s startswith "{AGENT}"),
    tokens_in = sum(extract(@"{TOKENS}", 1, Log_s, typeof(long))),
    tokens_out = sum(extract(@"{TOKENS}", 2, Log_s, typeof(long)))
    by ContainerGroupId_g
| summarize sum(seconds), sum(by_search), sum(by_agent), sum(tokens_in), sum(tokens_out)
"""


def collect() -> dict:
    credential = AzureCliCredential(process_timeout=30)

    def call(method: str, site: str, path: str, **options) -> dict:
        token = credential.get_token(f"{site}/.default").token
        headers = {"Authorization": f"Bearer {token}"}
        reply = httpx.request(method, site + path, headers=headers, timeout=60, **options)
        reply.raise_for_status()
        return reply.json()

    subscriptions = call("GET", AZURE, "/subscriptions?api-version=2022-12-01")["value"]
    if len(subscriptions) != 1:
        raise SystemExit(f"Expected one Azure subscription, found {len(subscriptions)}.")
    root = subscriptions[0]["id"]

    budget = "/providers/Microsoft.Consumption/budgets/sam-spending?api-version=2024-08-01"
    budget = call("GET", AZURE, root + budget)["properties"]
    totals = [0.0] * 5
    found = "/providers/Microsoft.OperationalInsights/workspaces?api-version=2023-09-01"
    for workspace in call("GET", AZURE, root + found)["value"]:
        if re.fullmatch(r"sam-\w+-logs", workspace["name"]):
            path = f"/v1/workspaces/{workspace['properties']['customerId']}/query"
            row = call("POST", LOGS, path, json={"query": QUERY})["tables"][0]["rows"][0]
            totals = [total + (value or 0) for total, value in zip(totals, row, strict=True)]
    seconds, simple, agent, tokens_in, tokens_out = totals
    return {
        "bill": budget["currentSpend"]["amount"],
        "alert": budget["amount"],
        "hours": seconds / 3600,
        "simple": int(simple),
        "agent": int(agent),
        "tokens_in": int(tokens_in),
        "tokens_out": int(tokens_out),
    }


def bar(part: float, whole: float) -> str:
    share = part / whole if whole else 0
    filled = min(10, round(share * 10))
    percent = "under 1%" if 0 < share < 0.01 else f"{share:.0%}"
    return f"`{'█' * filled}{'░' * (10 - filled)}` {percent}"


def render(usage: dict, now: datetime) -> str:
    questions = usage["simple"] + usage["agent"]
    paid = (usage["tokens_in"] * PRICE_IN + usage["tokens_out"] * PRICE_OUT) / 1_000_000
    return f"""\
| {now:%B %Y} so far | Used | Out of | |
|---|---|---|---|
| Azure bill | US${usage["bill"]:.2f} | US${usage["alert"]:.0f} alert | \
{bar(usage["bill"], usage["alert"])} |
| Azure hours awake | {usage["hours"]:.1f} | {FREE_HOURS} free | \
{bar(usage["hours"], FREE_HOURS)} |
| Questions that needed Gemini | {usage["agent"]:,} | {questions:,} asked | \
{bar(usage["agent"], questions)} |
| Gemini tokens | {usage["tokens_in"]:,} in, {usage["tokens_out"]:,} out | Free tier | \
Would be US${paid:.4f} if paid |

*Updated {now.day} {now:%B %Y, %H:%M}, Singapore time. Covers the main and test bots on Azure.*"""


def insert(page: str, table: str) -> str:
    before, rest = page.split(START)
    return f"{before}{START}\n{table}\n{END}{rest.split(END)[1]}"


if __name__ == "__main__":
    table = render(collect(), datetime.now(UTC).astimezone(timezone(timedelta(hours=8))))
    page = README.read_bytes().decode()
    README.write_bytes(insert(page, table).encode())
    print(table.encode("ascii", "replace").decode())
