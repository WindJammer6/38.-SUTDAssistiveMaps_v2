# 38.-SUTDAssistiveMaps_v2 🗺️🤖🚌

**Short description of SAM v2**:
SUTD Assistive Maps, or SAM, is a Telegram bot that helps students and visitors find their way around the Singapore University of Technology and Design (SUTD). Ask it the way you'd ask a friend, such as "where is TT20?" or "I need a room for a group discussion". It is a rebuild of the original SAM bot, with a Large Language Model (LLM) agent added for questions that a simple search can't answer.

Key features include finding rooms by name, code, nickname or typo, map pins, the places closest to you, food and printing on campus, live bus times, a rain forecast, and professors' offices.

SAM follows one rule: **facts come from a data source, never from the LLM**. A simple search answers first, which is free and instant. Only when it isn't sure does a LangGraph agent running on Google Gemini take over. The agent can only look things up with SAM's own tools, and a final check rejects any room number, link or place name that no tool returned.

On SAM's own 100 test questions, the simple search alone answers 60 correctly and says it isn't sure about the other 40. With the agent, the best run answered 98 correctly. That is optimistic, because fixes were made after reading earlier mistakes. On 25 separate questions it got 20. See [PLAN.md](PLAN.md) for the details.

**Personal thoughts for this project:**
The new wave of AI engineers is expected to know more than how to apply AI. The role now also calls for agentic AI, cloud engineering (DevOps), backend development, version control and more. I built this project to teach myself all of that.

The original SAM chatbot was also overdue for an update. Much of its information is outdated, and it was built before the LLM era, so I wanted to enhance it with agentic capabilities.

<br>

**Credits:**
The original SAM bot was created by **Cherdon** ([GitHub](https://github.com/cherdon), [LinkedIn](https://sg.linkedin.com/in/cherdon)). Its code isn't publicly available, so SAM v2 was written from scratch, inspired by how the original works. Thank you for the original idea!

SAM v2 also relies on open data from [modSUTD](https://github.com/modsutd-community/modsutd) and [OpenStreetMap](https://www.openstreetmap.org/copyright) contributors.

**Disclaimers:**
- SAM v2 is a student project. It is not affiliated with SUTD.
- The main bot still runs on a laptop, so it is sometimes offline. A test copy runs on Azure, and the main bot will move there next.
- Most records have not been checked in person.
- "Closest" means a straight line on the map, not a walking route.
- Food information can't confirm halal certification. Please ask the outlet.

<br>

Programming language used:

![Python](https://img.shields.io/badge/Python-3776AB?logo=python&logoColor=white&style=for-the-badge)

Frameworks and tools used:

![LangGraph](https://img.shields.io/badge/LangGraph-1C3C3C?logo=langgraph&logoColor=white&style=for-the-badge)
![LangChain](https://img.shields.io/badge/LangChain-1C3C3C?logo=langchain&logoColor=white&style=for-the-badge)
![Google Gemini](https://img.shields.io/badge/Google_Gemini-4285F4?logo=googlegemini&logoColor=white&style=for-the-badge)
![Telegram Bot API](https://img.shields.io/badge/Telegram_Bot_API-26A5E4?logo=telegram&logoColor=white&style=for-the-badge)
![FastAPI](https://img.shields.io/badge/FastAPI-009688?logo=fastapi&logoColor=white&style=for-the-badge)
![Docker](https://img.shields.io/badge/Docker-2496ED?logo=docker&logoColor=white&style=for-the-badge)
![Microsoft Azure](https://img.shields.io/badge/Microsoft_Azure-0078D4?style=for-the-badge)
![GitHub Actions](https://img.shields.io/badge/GitHub_Actions-2088FF?logo=githubactions&logoColor=white&style=for-the-badge)
![pytest](https://img.shields.io/badge/pytest-0A9EDC?logo=pytest&logoColor=white&style=for-the-badge)

<br>

## Table of Contents
+ [Architecture](#architecture)
+ [The LangGraph agent and its tools](#agent)
+ [Where the information comes from](#data)
+ [Testing, CI/CD and Azure](#cicd)
+ [Usage and spending](#usage)
+ [Directory](#directory)
+ [Settings and API keys](#keys)
+ [For developers: run your own copy](#run)

<br>

## Architecture <a name="architecture"></a>

Solid lines are the main bot today. Dashed lines are the test copy on Azure, which the main bot will move to next.

```mermaid
%%{init: {"flowchart": {"subGraphTitleMargin": {"top": 6, "bottom": 28}}}}%%
flowchart TB
    user(["Student on Telegram"]) <--> telegram["Telegram Bot API"]

    subgraph hosting[" "]
        laptop["<b>Laptop, today</b><br/>telegram_bot.py<br/>Long polling: SAM asks for new messages"]
        azure["<b>Azure Container Apps, test copy</b><br/>FastAPI in a Docker image, server.py<br/>Webhook: Telegram sends each message"]
    end

    telegram <-->|polling| laptop
    telegram <-.->|webhook + secret| azure

    subgraph brain["SAM's logic"]
        assistant["<b>assistant.py</b><br/>Decides who answers, and keeps the daily limits"]
        simple["<b>Simple search</b><br/>dialog.py and search.py<br/>Free, no LLM"]
        agent["<b>LangGraph agent</b><br/>agent.py, with Google Gemini"]
        assistant -->|1. always first| simple
        assistant -->|2. only if not sure| agent
        agent -->|looks facts up with tools| simple
    end

    laptop --> assistant
    azure -.-> assistant

    simple --> records[("<b>Records in data/</b><br/>Rooms, hostel, food, printing, bus stops, professors")]
    simple --> live["<b>Live feeds</b><br/>LTA bus times<br/>NEA rain forecast"]
    agent <--> gemini["Google Gemini API"]
    assistant -.-> table[("<b>Azure Table Storage</b><br/>Recent chat, daily limits, handled messages<br/>In memory on a laptop")]

    subgraph delivery["How a change reaches users (CI/CD)"]
        direction LR
        github["Code on GitHub"] -->|CI| actions["<b>GitHub Actions</b><br/>Ruff and pytest"]
        actions -->|if the tests pass| image["Docker image in<br/>GitHub's registry"]
        image -.->|by hand for now| release["Release to Azure<br/>infra/main.bicep"]
    end

    release -.-> azure
```

What happens to a message:

1. Telegram passes it to SAM, by polling on a laptop or by webhook on Azure.
2. The simple search tries to answer it from the records or a live feed.
3. If the simple search isn't sure and today's limit isn't used up, the question goes to the agent.
4. If the agent fails, or its answer doesn't pass the check, SAM sends the simple reply instead.
5. SAM replies, with a map pin when it knows the place.

<br>

## The LangGraph agent and its tools <a name="agent"></a>

```mermaid
flowchart TB
    question(["Question the simple search wasn't sure about"]) --> think

    subgraph graph1["LangGraph"]
        think["<b>agent</b><br/>Gemini reads the question and picks tools"]
        run["<b>tools</b><br/>Runs them, for up to 5 rounds"]
        check{"<b>check</b><br/>Did a tool return every<br/>number, link and place name?"}
        think -->|needs facts| run
        run -->|results| think
        think -->|has an answer| check
        check -->|no: try again| think
    end

    check -->|yes| reply(["Reply"])
    check -->|still no| fallback(["The simple reply"])

    run --> search_places & find_nearby & find_professor & find_services & get_bus_times & get_rain_forecast

    search_places --> places[("modSUTD venues<br/>+ hostel blocks")]
    find_nearby --> places
    find_nearby --> services[("Food, printing<br/>and bus stops")]
    find_services --> services
    find_professor --> professors[("SUTD faculty<br/>directory")]
    get_bus_times --> services
    get_bus_times --> lta["LTA DataMall"]
    get_rain_forecast --> nea["NEA, through<br/>data.gov.sg"]
```

| Tool | Answers |
|---|---|
| `search_places` | Where is it, and which room fits what I need? |
| `find_nearby` | What is close to this place? |
| `find_professor` | Who is this professor, and where is their office? |
| `find_services` | Where can I eat or print? |
| `get_bus_times` | When is the next bus? |
| `get_rain_forecast` | Will it rain in the next two hours? |

**Is the Model Context Protocol (MCP) used?** No. The tools are ordinary Python functions in `agent.py` that LangChain describes to Gemini. MCP is useful for sharing tools between separate programs, but only SAM uses these. All of them only read data.

<br>

## Where the information comes from <a name="data"></a>

| Information | Source | Kept in |
|---|---|---|
| 225 rooms and places | [modSUTD](https://modsutd.tech/data/venues.json) (Apache 2.0), copied on 22 December 2026. Room positions © OpenStreetMap contributors (ODbL) | `data/modsutd/venues.json` |
| Hostel blocks 51, 53, 55, 57 and 59 | © OpenStreetMap contributors (ODbL). They replace modSUTD's single "Hostel" | `data/hostel_blocks.json` |
| Food and printing | [SUTD's website](https://www.sutd.edu.sg/campus-life/fnb-and-services), with a source link and checked date for each. Food positions © OpenStreetMap contributors (ODbL) | `data/services.json` |
| Bus stops and headings | [SUTD's website](https://www.sutd.edu.sg/contact-us/directions-to-sutd/), [BusRouter SG](https://busrouter.sg) and LTA DataMall | `data/bus_stops.json` |
| Bus times | [LTA DataMall](https://datamall.lta.gov.sg), live | Not saved |
| Rain forecast | NEA, through [data.gov.sg](https://data.gov.sg), live. It uses Tampines, the forecast area closest to SUTD | Not saved |
| Professors' offices and emails | [SUTD's public faculty directory](https://www.sutd.edu.sg/about/people/faculty/) | `data/professors.json`, **not in this repository** |

SUTD's website terms ask for written permission before its content is republished, so the professor records stay out of this repository. Without them, SAM links to SUTD's own pages instead. `data/professors.sample.json` holds invented people, used only in tests.

**What SAM keeps about you:** on Azure, a chat's last three exchanges and its last place are used for 10 minutes, and deleted the next time SAM is awake. Shared locations are never saved or sent to the LLM. Questions that go to the agent are sent to Google, which may use them to improve its products while SAM is on Gemini's free tier.

<br>

## Testing, CI/CD and Azure <a name="cicd"></a>

| Step | What it does | Status |
|---|---|---|
| CI | GitHub Actions checks the code with Ruff and runs about 300 tests on every push, including against Microsoft's table emulator | Working |
| Docker | `Dockerfile` packages SAM, its libraries and its data into one 438 MB image. GitHub Actions builds it after the tests pass and keeps it in GitHub's registry | Working |
| Infrastructure as code | `infra/main.bicep` describes everything SAM needs on Azure, so it can be recreated with one command. `infra/alerts.bicep` emails a warning when a month's spending passes US$5 and US$20 | Running a test copy |
| CD | Automatic release and rollback from GitHub | Planned |

On Azure, SAM sleeps about five minutes after the last message, takes about six seconds to wake, and never runs more than one copy. That is meant to keep it within the free monthly allowance.

<br>

## Usage and spending <a name="usage"></a>

[![CI](https://github.com/WindJammer6/38.-SUTDAssistiveMaps_v2/actions/workflows/ci.yml/badge.svg)](https://github.com/WindJammer6/38.-SUTDAssistiveMaps_v2/actions/workflows/ci.yml)

<!-- usage:start -->
| December 2026 so far | Used | Out of | |
|---|---|---|---|
| Azure bill | US$0.00 | US$20 alert | `░░░░░░░░░░` 0% |
| Azure hours awake | 1.2 | 100 free | `░░░░░░░░░░` 1% |
| Questions that needed Gemini | 1 | 4 asked | `██░░░░░░░░` 25% |
| Gemini tokens | 8,503 in, 123 out | Free tier | Would be US$0.0029 if paid |

*Updated 24 December 2026, 18:42, Singapore time. Covers Azure only, not the laptop.*
<!-- usage:end -->

`python scripts/usage_report.py` updates this table, after signing in with `az login`. The live numbers are on these pages, which only the project's owner can open:

| Service | Where to look | What keeps it free |
|---|---|---|
| Gemini | [Usage](https://aistudio.google.com/usage), [spending](https://aistudio.google.com/spend) and [rate limits](https://aistudio.google.com/rate-limit) | The free tier. SAM also stops at 200 agent questions a day, and 30 for one chat |
| Azure | [Cost analysis](https://portal.azure.com/#view/Microsoft_Azure_CostManagement/Menu/~/costanalysis) and [SAM's container](https://portal.azure.com/#browse/Microsoft.App%2FcontainerApps) | About 100 free hours awake a month, emails at US$5 and US$20, and the student spending limit |
| GitHub Actions (CI/CD) | [Every run](https://github.com/WindJammer6/38.-SUTDAssistiveMaps_v2/actions) and [billing](https://github.com/settings/billing) | US$12 of free running time a month, about 2,000 minutes. Without a payment card, it stops there |

LangGraph itself costs nothing. It is a library that runs inside SAM, so the only LLM cost is Gemini's tokens. SAM logs how many each call used and whether the simple search or the agent answered, but never the question itself.

<br>
## Directory <a name="directory"></a>

```text
38.-SUTDAssistiveMaps_v2/
├── .github/
│   └── workflows/
│       └── ci.yml                  Tests every change, then builds the Docker image
├── data/                           The facts SAM answers from
│   ├── modsutd/
│   │   ├── LICENSE                 Apache 2.0, modSUTD's licence
│   │   ├── NOTICE                  modSUTD's credits and conditions
│   │   └── venues.json             225 rooms and places
│   ├── bus_stops.json              Bus stops beside SUTD, and where each bus goes
│   ├── hostel_blocks.json          The five hostel blocks
│   ├── professors.json             Real professor records (not uploaded)
│   ├── professors.sample.json      Invented professors, for tests
│   └── services.json               Food and printing
├── evals/                          Measures how well SAM answers
│   ├── holdout.json                25 separate questions
│   ├── questions.json              The 100 main questions
│   └── run.py                      Scores SAM, with or without the LLM
├── infra/                          The Azure setup
│   ├── alerts.bicep                Emails a warning about spending
│   ├── main.bicep                  Everything to create on Azure
│   └── test.bicepparam             Settings for the test copy
├── scripts/                        Run by hand when needed
│   ├── fetch_professors.py         Collects professors from SUTD's public directory
│   ├── set_webhook.py              Tells Telegram where SAM runs
│   └── usage_report.py             Updates the usage table in this page
├── src/
│   └── sam/                        SAM itself
│       ├── __init__.py             Marks this folder as a Python package
│       ├── agent.py                The LangGraph agent, its tools and its fact check
│       ├── assistant.py            Chooses between the simple search and the agent
│       ├── cli.py                  Chat with SAM in a terminal
│       ├── dialog.py               Turns a message into a reply
│       ├── directory.py            Loads the rooms and places
│       ├── live.py                 Fetches bus times and the rain forecast
│       ├── nearby.py               Finds the places closest to a point
│       ├── professors.py           Finds professors by name or pillar
│       ├── search.py               Decides which place a message means
│       ├── server.py               The FastAPI web server, for Azure
│       ├── services.py             Loads food, printing and bus stops
│       ├── store.py                Remembers recent chat and daily limits
│       └── telegram_bot.py         Telegram commands, buttons and map pins
├── tests/                          All run without the internet or an LLM
│   ├── fakes.py                    Pretend bus and rain feeds
│   ├── test_connection.py          Trying again when Telegram or Gemini fails
│   ├── test_faculty_links.py       Links used when professor records are missing
│   ├── test_hostel.py              Hostel blocks
│   ├── test_menu.py                Telegram's command menu
│   ├── test_pins.py                Map pins for food and bus stops
│   ├── test_real_professors.py     Professor search and collection
│   ├── test_sam.py                 Room search and follow-up questions
│   ├── test_server.py              The web server, storage and limits
│   ├── test_stage2.py              Near me and professor search
│   ├── test_stage3.py              Rain, buses, food and printing
│   ├── test_stage4.py              The agent's wiring and safety rules
│   └── test_usage_report.py        The usage table
├── .dockerignore                   Keeps everything else, such as keys, out of the image
├── .env                            Your keys (not uploaded)
├── .env.example                    An empty version of .env to copy
├── .gitattributes                  Same line endings on Windows and Linux
├── .gitignore                      Files that must not be uploaded
├── Dockerfile                      How to build SAM's Docker image
├── PLAN.md                         Stages, decisions, results and known problems
├── pyproject.toml                  The libraries SAM uses, and tool settings
├── README.md                       This page
└── uv.lock                         The exact version of every library
```

<br>

## Settings and API keys <a name="keys"></a>

Keys live in `.env`, which is never uploaded.

| Setting | What it is for | Where it comes from | Needed? |
|---|---|---|---|
| `TELEGRAM_BOT_TOKEN` | Controls the Telegram bot | [@BotFather](https://t.me/BotFather) | Yes |
| `LTA_ACCOUNT_KEY` | Live bus times | [LTA DataMall](https://datamall.lta.gov.sg), free | Optional |
| `LLM_MODEL` | Chooses the LLM. This is a name, not a key | Such as `google_genai:gemini-3.5-flash-lite` | Optional |
| `GOOGLE_API_KEY` | The agent, on Gemini | [Google AI Studio](https://aistudio.google.com), free tier | With Gemini |
| `ANTHROPIC_API_KEY` | The agent, on Claude instead | Claude Console | Not used now |
| `TEST_TELEGRAM_BOT_TOKEN` | A second bot, for testing releases | @BotFather | For Azure |
| `TEST_WEBHOOK_SECRET` | Proves that a message really came from Telegram | A long random text you make up | For Azure |
| `REGISTRY_USER`, `REGISTRY_TOKEN` | Let Azure download the Docker image | GitHub, read-only | For Azure |

The rain forecast needs no key.

<br>

## For developers: run your own copy <a name="run"></a>

You don't need any of this to use SAM. It is for anyone who wants to try or change the code, using their own bot and keys. You need [uv](https://docs.astral.sh/uv/).

1. Chat with SAM in a terminal, without Telegram or any keys:
```text
uv run python -m sam.cli
```

2. Run it as your own Telegram bot. Copy `.env.example` to `.env`, and add a token from @BotFather first:
```text
uv run --env-file .env python -m sam.telegram_bot
```

3. Run the tests, then score SAM on the 100 questions:
```text
uv run python -m pytest
uv run python evals/run.py
```

4. Build the Docker image:
```text
docker build --platform linux/amd64 -t sam-bot .
```

**On Windows:** keep the project in a short path such as `C:\Users\you\sam-bot`, because very long paths break the Telegram library's install. If you see "An Application Control policy has blocked this file", run `py -3.12 -m venv --clear .venv` once with Python from python.org, then try again.
