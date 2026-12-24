"""Copies faculty names, titles, pillars, offices and work emails from SUTD's public directory.

    python scripts/fetch_professors.py

Writes data/professors.json, which stays out of git: SUTD's website terms ask for written
permission before its content is republished. Run it by hand to refresh the records. It stops
without changing the file if the pages no longer look the way it expects.
"""

import html
import itertools
import json
import re
import sys
from concurrent.futures import ThreadPoolExecutor
from datetime import date
from pathlib import Path

import httpx

ROOT = Path(__file__).resolve().parents[1]
OUTPUT = ROOT / "data" / "professors.json"
LISTING = "https://www.sutd.edu.sg/about/people/faculty/"
PILLARS = {"ASD", "DAI", "EPD", "ESD", "HASS", "ISTD", "SMT"}
HONORIFIC = re.compile(r"^(?:(?:prof|professor|assoc|asst|dr|mr|ms|mrs|ar|er)\.? +)+", re.I)
PROFILE = "https://www.sutd.edu.sg/profile/"
# A card is a link, or a plain block for adjuncts who have no profile page.
CARD = re.compile(r"<(?:a|div) [^>]*hover:bg-global-surface-active-light w-full[^>]*>")
WORKERS = 4  # be gentle with their server


def lines(fragment: str) -> list[str]:
    fragment = re.sub(r"<(script|style|svg)\b.*?</\1>", " ", fragment, flags=re.S)
    text = re.sub(r"<[^>]+>", "\n", fragment)
    parts = (" ".join(html.unescape(part).split()) for part in text.split("\n"))
    return [part for part in parts if part]


def tidy_name(name: str) -> str:
    """ "Prof LOW Hong Yee" becomes "Low Hong Yee"."""
    words = HONORIFIC.sub("", name).split()
    return " ".join(w.title() if len(w) > 1 and w.isupper() else w for w in words)


def read_cards(page: str) -> list[tuple[str, str]]:
    """Each card's link (empty if none) and its contents."""
    found = list(CARD.finditer(page))
    cards = []
    for i, card in enumerate(found):
        end = found[i + 1].start() if i + 1 < len(found) else len(page)
        body = page[card.end() : end].split("</a>")[0]
        link = re.search(r'href="([^"]*)"', card[0])
        cards.append((link[1] if link else "", body))
    return cards


def read_card(url: str, body: str) -> dict:
    name, *rest = lines(body)
    at = next((i for i, line in enumerate(rest) if line == "sutd.edu.sg"), None)
    if at:
        email, titles, tags = f"{rest[at - 1]}@sutd.edu.sg", rest[: at - 1], rest[at + 1 :]
        # The last card on a page is followed by the page numbers.
        tags = list(itertools.takewhile(lambda t: t.isupper(), tags))
    else:
        email = None
        titles = [line for line in rest if not line.isupper()]
        tags = [line for line in rest if line.isupper()]
    return {
        "name": tidy_name(name),
        "title": ", ".join(titles),
        "pillars": [t for t in tags if t in PILLARS] or tags,
        "email": email,
        "office": None,
        "source": url or LISTING,
        "checked_on": date.today().isoformat(),
    }


def read_office(page: str) -> str | None:
    """The value under the profile's OFFICE label, if it has one."""
    label = re.search(r">\s*OFFICE\s*</div>\s*</div>\s*(<div.*?</div>\s*</div>)", page, re.S)
    return ", ".join(lines(label[1])) or None if label else None


def main() -> None:
    sys.stdout.reconfigure(encoding="utf-8")
    headers = {"User-Agent": "Mozilla/5.0 campus-map-check/1.0"}
    with (
        httpx.Client(headers=headers, timeout=40, follow_redirects=True) as web,
        ThreadPoolExecutor(WORKERS) as pool,
    ):

        def get(url: str) -> str:
            for attempt in range(3):
                try:
                    return web.get(url).raise_for_status().text
                except httpx.HTTPError:
                    if attempt == 2:
                        raise
            raise AssertionError

        first = get(LISTING)
        total = int(re.search(r"(\d+)\s*result\(s\)", first)[1])
        last = max(int(n) for n in re.findall(r"\?paged=(\d+)", first))
        pages = [first, *pool.map(get, (f"{LISTING}?paged={n}" for n in range(2, last + 1)))]
        cards = [card for page in pages for card in read_cards(page)]
        if len(cards) != total:
            raise SystemExit(f"Expected {total} people but read {len(cards)}. Nothing saved.")
        # People who have left SUTD link to their new university instead.
        people = [read_card(*card) for card in cards if not card[0] or card[0].startswith(PROFILE)]
        listed = [p for p in people if p["source"] != LISTING]
        for person, page in zip(listed, pool.map(get, (p["source"] for p in listed)), strict=True):
            person["office"] = read_office(page)

    rows = sorted(people, key=lambda p: p["name"].lower())
    if any(not r["name"] or not r["title"] for r in rows) or not any(r["office"] for r in rows):
        raise SystemExit(
            "Some records have no name or title, or none has an office. Nothing saved."
        )
    OUTPUT.write_text(json.dumps(rows, ensure_ascii=False, indent=1) + "\n", encoding="utf-8")
    print(f"Saved {len(rows)} people, {sum(bool(r['office']) for r in rows)} with an office.")
    print(f"Left out {total - len(rows)} who link to another university.")


if __name__ == "__main__":
    main()
