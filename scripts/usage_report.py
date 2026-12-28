"""Puts this month's usage in README.md: Azure's bill and awake time, what Gemini was used for, and
how many people used SAM.

    python scripts/usage_report.py

GitHub runs this every 2 days (.github/workflows/usage.yml). To run it yourself, sign in first with
`az login`. It only reads from Azure, and counts every copy of SAM there.
"""

import re
from datetime import UTC, datetime, timedelta, timezone
from pathlib import Path

import httpx
from azure.identity import AzureCliCredential

# Both bots write to this log.
LOG = "/resourceGroups/sam-test/providers/Microsoft.OperationalInsights/workspaces/sam-test-logs"
README = Path(__file__).resolve().parents[1] / "README.md"
START, END = "<!-- usage:start -->", "<!-- usage:end -->"
AZURE, LOGS = "https://management.azure.com", "https://api.loganalytics.io"

FREE_HOURS = 100  # Container Apps' free month, for 0.5 CPU and 1 GB
PRICE_IN, PRICE_OUT = 0.30, 2.50  # US$ per million tokens, Gemini 3.5 Flash-Lite's paid tier

# The lines SAM writes to its log.
SIMPLE = "INFO sam.assistant Answered by the simple search"
AGENT = "INFO sam.assistant Answered by the agent"
TOKENS = r"^INFO sam.agent LLM call: (\d+) tokens in, (\d+) out"
PEOPLE = r"^INFO sam.server People: (\d+) in (\d{4}-\d\d), (\d+) ever"
PEOPLE_ROW = re.compile(r"\| People on the main bot \| [\d,]+ \| ([\d,]+) ever \|")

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

# Only the main bot, because the test bot is for its developer.
PEOPLE_QUERY = f"""
ContainerAppConsoleLogs_CL
| where TimeGenerated > ago(35d) and ContainerAppName_s == "sam-live"
| extend people = extract(@"{PEOPLE}", 1, Log_s, typeof(long)),
    month = extract(@"{PEOPLE}", 2, Log_s),
    ever = extract(@"{PEOPLE}", 3, Log_s, typeof(long))
| summarize maxif(people, month == "MONTH"), max(ever)
"""


def collect(now: datetime) -> dict:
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

    def ask(query: str) -> list:
        found = call("POST", LOGS, f"/v1{root}{LOG}/query", json={"query": query})
        return [value or 0 for value in found["tables"][0]["rows"][0]]

    seconds, simple, agent, tokens_in, tokens_out = ask(QUERY)
    people, people_ever = ask(PEOPLE_QUERY.replace("MONTH", f"{now:%Y-%m}"))
    return {
        "bill": budget["currentSpend"]["amount"],
        "alert": budget["amount"],
        "hours": seconds / 3600,
        "simple": int(simple),
        "agent": int(agent),
        "tokens_in": int(tokens_in),
        "tokens_out": int(tokens_out),
        "people": int(people),
        "people_ever": int(people_ever),
    }


def last_total(page: str) -> int:
    """The all-time number of people already on the page. The log forgets after 30 days, so this
    keeps the total if nobody has used SAM since."""
    found = PEOPLE_ROW.search(page)
    return int(found[1].replace(",", "")) if found else 0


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
| People on the main bot | {usage["people"]:,} | {usage["people_ever"]:,} ever | |
| Azure bill | US${usage["bill"]:.2f} | US${usage["alert"]:.0f} alert | \
{bar(usage["bill"], usage["alert"])} |
| Azure hours awake | {usage["hours"]:.1f} | {FREE_HOURS} free | \
{bar(usage["hours"], FREE_HOURS)} |
| Questions that needed Gemini | {usage["agent"]:,} | {questions:,} asked | \
{bar(usage["agent"], questions)} |
| Gemini tokens | {usage["tokens_in"]:,} in, {usage["tokens_out"]:,} out | Free tier | \
Would be US${paid:.4f} if paid |

*Updated {now.day} {now:%B %Y, %H:%M}, Singapore time. \
Except for people, it covers both the main and test bots.*"""


def insert(page: str, table: str) -> str:
    before, rest = page.split(START)
    return f"{before}{START}\n{table}\n{END}{rest.split(END)[1]}"


if __name__ == "__main__":
    now = datetime.now(UTC).astimezone(timezone(timedelta(hours=8)))
    page = README.read_bytes().decode()
    usage = collect(now)
    usage["people_ever"] = max(usage["people_ever"], last_total(page))
    table = render(usage, now)
    README.write_bytes(insert(page, table).encode())
    print(table.encode("ascii", "replace").decode())
