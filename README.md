# 38.-SUTDAssistiveMaps_v2 🗺️🤖🚌
<p align="center">
  <img src="docs/poster.png" width="500" alt="SAM v2 poster: Lost in SUTD? Ask SAM, a free Telegram bot at @sam_version2_bot. It shows six example replies.">
</p>

SUTD Assistive Maps, or SAM, is a Telegram bot that helps students and visitors find their way around the Singapore University of Technology and Design (SUTD). Ask it the way you'd ask a friend, such as "where is TT20?". It is a rebuild of the original SAM bot, created by **Cherdon** ([GitHub](https://github.com/cherdon), [LinkedIn](https://sg.linkedin.com/in/cherdon)). Its code isn't publicly available, so SAM v2 was written from scratch and left public, inspired by how the original works.

**Features:**
- Location finder in SUTD: rooms, labs, lecture theatres, hostel blocks, sports courts and music rooms, with photos and a map link. [Every place it knows](data/README.md)
- Whole buildings: ask for "Building 1", or the Sports and Recreation Centre (Block 61), then tap a level and a place
- Campus map, with an explanation of the buildings and room codes
- Find nearest location to your current location, or to another room
- Professor finder in SUTD
- Bus timings for bus stops near SUTD
- Train timing for Upper Changi MRT (the closest MRT to SUTD)
- Food stores, with their opening hours, and vending machines
- Printing locations, and the cash machine
- Weather forecast for the next two hours
- Understands other languages and replies in them. Chinese, Malay, Tamil, Spanish, French and Japanese have been tested. Others may work too
  - **How it works:** `assistant.py` checks the language of each message. The simple search only knows English, so other languages go to the agent in `agent.py`. There, Gemini looks the answer up in English with SAM's tools, then replies in the user's language
  - **At the daily limit:** without Gemini, SAM goes back to English until midnight. It can still find a room code such as 2.305, but otherwise asks for the question in English. See [Daily limits](#limits)

**Commands:** `/about`, `/buses`, `/busstops`, `/trains`, `/weather`, `/food` and `/printing`, or just ask in your own words. `/help` shows examples, and `/suggest` says how to send the author an idea or report a mistake.

Link to original SAM: https://t.me/SUTDMapBot  
Link to SAM v2: https://t.me/sam_version2_bot  
Link to SAM v2 (for testing): https://t.me/sam_version2_test_bot

**Disclaimers:**
- Each chat can ask 30 harder questions a day, the ones that need Gemini. After that, SAM gives simpler answers, in English only, until midnight. See [Daily limits](#limits).
- SAM v2 is a student project. It is not affiliated with SUTD (though it is built by me, a student of SUTD).
- SAM runs on Azure and sleeps when nobody is using it, so the first reply after a quiet spell takes a few seconds longer.
- Not every record has been checked in person. Building 3's rooms on Levels 4 to 7 have no exact positions on the map yet.
- "Closest" means a straight line on the map, not a walking route.
- Train times come from LTA's timetable, not from live trains. LTA doesn't publish live train arrivals, so SAM can only add its disruption notices.
- Halal details were checked by the author on 28 December 2026, and Gomgom's are from its door on 30 December 2026. Stalls can change, so please check with the stall.

<br>

## Usage and spending monitoring <a name="usage"></a>
**Daily limits:** <a name="limits"></a> SAM can ask Gemini **30 questions a day for each chat**, and 200 a day for everyone together. Everyone shares one free quota, so this stops one person from using it all, and limits the damage from spam.

- **Counts:** questions the simple search isn't sure about, and every question in another language.
- **Doesn't count:** questions the simple search can answer, such as "TT20" or "next bus", buttons and `/` commands, and questions where Gemini fails.
- **At the limit:** SAM tells a chat when it uses its last question. After that, it says so and gives its simple answer, in English. The count starts again at midnight, Singapore time.
- **Google's own limit:** the free quota is 500 questions a day for the whole project, tests included, and starts again at 3 or 4 pm, Singapore time. If it runs out, SAM says so, gives its simple answer and says when the AI will be back.

Links here are only accessible to the author of this project.

[![CI](https://github.com/WindJammer6/38.-SUTDAssistiveMaps_v2/actions/workflows/ci.yml/badge.svg)](https://github.com/WindJammer6/38.-SUTDAssistiveMaps_v2/actions/workflows/ci.yml)

<!-- usage:start -->
| December 2026 so far | Used | Out of | |
|---|---|---|---|
| People on the main bot | 1 | 1 ever | |
| Azure bill | US$0.00 | US$20 alert | `░░░░░░░░░░` 0% |
| Azure hours awake | 23.1 | 100 free | `██░░░░░░░░` 23% |
| Questions that needed Gemini | 113 | 721 asked | `██░░░░░░░░` 16% |
| Gemini tokens | 700,919 in, 9,020 out | Free tier | Would be US$0.2328 if paid |

*Updated 30 December 2026, 05:54, Singapore time. Except for people, it covers both the main and test bots.*
<!-- usage:end -->

GitHub Actions updates this table every 2 days, on odd dates (the 1st, 3rd, 5th and so on), at about 11:37 pm, Singapore time, using `scripts/usage_report.py`.

**Where these numbers come from:**

| Row | Source |
|---|---|
| People on the main bot | SAM's log, which notes the totals each time someone new writes or taps a button. It counts Telegram accounts, from 25 December 2026. The test bot isn't included |
| Azure bill | Azure's own spending figure for the month, read from the budget that sends the alerts. Azure can take about a day to add new spending |
| Azure hours awake | SAM's log on Azure: the time from the first to the last log line of each spell awake, for both bots. This is an estimate, not Azure's own count |
| Questions that needed Gemini | SAM's log, which notes whether the simple search or the agent answered |
| Gemini tokens | The counts Gemini returns with each reply, saved in SAM's log. Use on a laptop isn't included |

The limits and prices are typed into the script, not fetched: 100 free hours a month, and Gemini's paid price of US$0.30 per million tokens in and US$2.50 out.

The live numbers are on these pages, which only the project's owner can open:

| Service | Where to look | What keeps it free |
|---|---|---|
| Gemini | [Usage](https://aistudio.google.com/usage), [spending](https://aistudio.google.com/spend) and [rate limits](https://aistudio.google.com/rate-limit) | The free tier. SAM also stops at 200 agent questions a day, and 30 for one chat |
| Azure | [Cost analysis](https://portal.azure.com/#view/Microsoft_Azure_CostManagement/Menu/~/costanalysis) and [SAM's container](https://portal.azure.com/#browse/Microsoft.App%2FcontainerApps) | About 100 free hours awake a month, emails at US$5 and US$20, and the student spending limit |
| LangSmith | [Every agent run](https://aws.smith.langchain.com), step by step, in the projects `sam-live` and `sam-test` | 5,000 free records a month. Without a payment card, it stops there |
| GitHub Actions (CI/CD) | [Every run](https://github.com/WindJammer6/38.-SUTDAssistiveMaps_v2/actions) and [billing](https://github.com/settings/billing) | US$12 of free running time a month, about 2,000 minutes. Without a payment card, it stops there |

LangGraph itself costs nothing. It is a library that runs inside SAM, so the only LLM cost is Gemini's tokens. SAM logs how many each call used and whether the simple search or the agent answered, but never the question itself.

**What SAM keeps about people:** to count each person once, SAM turns their Telegram ID into a code using a secret key, and keeps the code. It isn't stored with a name, username or message, and it can't be turned back into an ID without the key. The log has only the totals. Recent chat and daily limits are stored separately under the chat's Telegram ID. SAM ignores chat older than 10 minutes and limits older than a day, and deletes them the next time it cleans up.

<br>

## Why is this Project Built?
This project is built for mainly personal learning.

The new wave of AI engineers is expected to know more than how to apply AI. The role now also calls for agentic AI, cloud engineering (DevOps), backend development, version control, CI/CD, and more. I built this project using these technologies to teach myself about them.

Anyways, the original SAM chatbot was also overdue for an update. Much of its information is outdated, and it was built before the LLM era, so I wanted to enhance it with agentic capabilities.

<br>

Programming language used:

![Python](https://img.shields.io/badge/Python-3776AB?logo=python&logoColor=white&style=for-the-badge)

Frameworks and tools used:

![LangGraph](https://img.shields.io/badge/LangGraph-1C3C3C?logo=langgraph&logoColor=white&style=for-the-badge)
![LangChain](https://img.shields.io/badge/LangChain-1C3C3C?logo=langchain&logoColor=white&style=for-the-badge)
![LangSmith](https://img.shields.io/badge/LangSmith-1C3C3C?logo=langchain&logoColor=white&style=for-the-badge)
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
+ [How the agent is controlled, scored and tracked](#engineering)
+ [Where the information comes from](#data)
+ [Testing, CI/CD and Azure](#cicd)
+ [Directory](#directory)
+ [Settings and API keys](#keys)
+ [For developers: run your own copy](#run)
+ [Learning notes](#learning)

<br>

## Architecture <a name="architecture"></a>

Both bots, the main one and a test one, run on Azure in the same way. Dashed lines are only used while developing.

```mermaid
%%{init: {"flowchart": {"subGraphTitleMargin": {"top": 6, "bottom": 28}}}}%%
flowchart TB
    user(["Student on Telegram"]) <--> telegram["Telegram Bot API"]

    subgraph hosting[" "]
        laptop["<b>Laptop, for development</b><br/>telegram_bot.py<br/>Long polling: SAM asks for new messages"]
        azure["<b>Azure Container Apps</b><br/>FastAPI in a Docker image, server.py<br/>Webhook: Telegram sends each message"]
    end

    telegram <-.->|polling| laptop
    telegram <-->|webhook + secret| azure

    subgraph brain["SAM's logic"]
        assistant["<b>assistant.py</b><br/>Decides who answers, and keeps the daily limits"]
        simple["<b>Simple search</b><br/>dialog.py and search.py<br/>Free, no LLM"]
        agent["<b>LangGraph agent</b><br/>agent.py, with Google Gemini"]
        assistant -->|1. always first| simple
        assistant -->|2. if not sure, or not in English| agent
        agent -->|looks facts up with tools| simple
    end

    laptop -.-> assistant
    azure --> assistant

    simple --> records[("<b>Records in data/</b><br/>Rooms, hostel, courts, music rooms,<br/>food, printing, cash, bus stops and photos")]
    simple --> trains["<b>Trains at Upper Changi MRT</b><br/>LTA's timetable, plus<br/>live disruption notices"]
    simple --> live["<b>Live feeds</b><br/>LTA bus times<br/>NEA weather forecast"]
    agent <--> gemini["Google Gemini API"]
    agent --> langsmith["<b>LangSmith</b><br/>A record of each step the agent took"]
    assistant --> table[("<b>Azure Table Storage</b><br/>Recent chat, daily limits, handled messages<br/>In memory on a laptop")]

    subgraph delivery["How a change reaches users (CI/CD)"]
        direction LR
        github["Code on GitHub"] -->|CI| actions["<b>GitHub Actions</b><br/>Ruff and pytest"]
        actions -->|if the tests pass| image["Docker image in<br/>GitHub's registry"]
        image -->|CD| release["<b>release.py</b><br/>Test bot first, then the main bot.<br/>Goes back if a version doesn't start"]
    end

    release --> azure
```

What happens to a message:

1. Telegram passes it to SAM, by polling on a laptop or by webhook on Azure.
2. The simple search tries to answer it from the records or a live feed.
3. If the simple search isn't sure, or the message isn't in English, the question goes to the agent, as long as today's limit isn't used up. Only the agent understands other languages. The buttons, `/` commands and photo captions are always in English.
4. If the agent fails, or its answer doesn't pass the check, SAM sends the simple reply instead.
5. SAM replies. For a place, it sends up to five photos with the address as a link to Google Maps, or a map pin if it has no photo. If several places match, it lists them all with a button for each. More than 40 are split by building or level first.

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

    run --> search_places & suggest_options & find_nearby & find_services & get_bus_times & get_train_times & get_rain_forecast

    search_places --> places[("modSUTD venues<br/>+ hostel blocks<br/>+ courts and music rooms")]
    suggest_options --> places
    find_nearby --> places
    find_nearby --> services[("Food, printing,<br/>cash and bus stops")]
    find_services --> services
    get_bus_times --> services
    get_bus_times --> lta["LTA DataMall"]
    get_train_times -->|disruptions| lta
    get_train_times -->|planned times| timetable[("Train timetable")]
    get_rain_forecast --> nea["NEA, through<br/>data.gov.sg"]
```

| Tool | Answers |
|---|---|
| `search_places` | Where is it, and which room fits what I need? It searches names, room codes and [descriptions](#descriptions) |
| `suggest_options` | Where could I study, meet or relax? For open questions, it returns a few different kinds of place, so SAM can offer 2 to 4 with a button for each |
| `find_nearby` | What is close to this place? The simple search answers plain ones, such as "nearest think tank to TT1" |
| `find_services` | Where can I eat or print? |
| `get_bus_times` | When is the next bus? |
| `get_train_times` | When is the next train, and the last one tonight? |
| `get_rain_forecast` | Will it rain in the next two hours? |

<br>

## How the agent is controlled, scored and tracked <a name="engineering"></a>

An LLM on its own can invent a room, repeat itself forever or use up the free quota. This is what SAM has around Gemini to prevent that, and to show how well it works.

### Harness: the code around the LLM
Gemini never talks to the user directly. `assistant.py` and `agent.py` decide what it sees, what it can do and whether its answer is sent.

| Part | What it does |
|---|---|
| Simple search first | Gemini is only asked when the simple search isn't sure, or the message isn't in English |
| Tools | Gemini gets the seven tools above. They can only look things up, not change anything |
| Limited input | It sees the question, the time and the chat's last three exchanges. Questions over 400 characters aren't sent |
| Fact check | Plain code, not another LLM, looks for every number, link and known place name in what the tools returned. It can miss a real room paired with the wrong detail |
| Fallback | If Gemini fails, or its answer doesn't pass the check, SAM sends the simple reply |
| Daily limits | 30 Gemini questions for one chat and 200 in total. See [Daily limits](#limits) |

### Loop engineering: when to try again, and when to stop
There are two loops. The first runs inside SAM for each question, and is drawn in the section above:

1. Gemini reads the question and picks tools. SAM runs them and hands back the results. This can repeat for up to 5 rounds.
2. When Gemini answers, the check decides what happens next. If it used no tool, it is told once to look the answer up. If a detail came from nowhere, it is told which one and gets one more try. If the question isn't in English but part of the answer is, it is told to translate it.
3. If it still fails, or asks for a sixth round, the loop stops and SAM sends the simple reply.

The second loop is how SAM was improved: score it, read every wrong answer, fix the cause, then score it again. On the 100 questions, this took it from about 82 correct to 98 on 23 December 2026.

### Evals: how well it answers
`evals/run.py` asks SAM a fixed set of questions and marks each reply **correct**, **unsure** (no answer, but nothing misleading) or **wrong**. The marking is done by code that looks for the expected facts, such as a room code. The live feeds are faked, so the right answers never change.

| Questions | Correct | Unsure | Wrong |
|---|---|---|---|
| 100 main questions, simple search only | 83 | 17 | 0 |
| 100 main questions, with Gemini | 97 | 0 | 3 |
| 9 questions about trains, with Gemini | 9 | 0 | 0 |
| 12 questions about what a place is for, with Gemini | 12 | 0 | 0 |
| 15 open questions, such as "where can I study?", and precise ones to compare, with Gemini | 14 | 0 | 1 |

The scores with Gemini are from 29 December 2026, except the trains one, from 25 December. The 100 main questions were scored just before SAM learned to offer options. Of the three wrong ones, two passed when asked again, after a small change to Gemini's instructions. The third asks for the Wi-Fi password: SAM said it doesn't know, but then suggested an unrelated place. The wrong open question was fixed, and passed when asked again. Scores vary a little between runs. They are also optimistic, because the fixes were made after reading earlier mistakes on the same questions. On 25 questions kept aside for a fairer test, SAM got 22 right, 1 unsure and 2 wrong, although one mistake on those has also been read and fixed.

### Tracing: what happened inside one answer
LangSmith records each step the agent took: every call to Gemini, the tools it picked, how long each step took and the tokens used. When an answer is wrong, this shows whether Gemini picked the wrong tool or misread the result. The main bot's records leave out what people wrote and what SAM replied.

### LLMOps: running it after release
- **Prompt and model:** the prompt is in `agent.py`, so Git keeps every version. The model is a setting, `LLM_MODEL`, so another one can be scored on the same questions.
- **Release:** a change to the prompt or code goes through the same tests, test bot and rollback as everything else. See [Testing, CI/CD and Azure](#cicd).
- **Cost:** SAM logs the tokens each call used, and the [usage table](#usage) adds them up every 2 days.

**Not done yet:** the evals with Gemini are run by hand, not before every release, because one full run uses about 150 of the 500 free requests a day. Nothing scores the live bot's real answers either.

<br>

## Where the information comes from <a name="data"></a>

Bus times, train disruptions and the weather are fetched live when someone asks. SAM reuses each answer for a short while, so that many questions at once don't flood those services. Professors are links to SUTD's pages. Everything else is a copy, which changes only when someone updates it.

| Information | Source | Kept in |
|---|---|---|
| 225 rooms and places | [modSUTD](https://modsutd.tech/data/venues.json) (Apache 2.0), copied on 22 December 2026. Room positions © OpenStreetMap contributors (ODbL) | `data/modsutd/venues.json` |
| Floors in each building | Checked by the author, a student of SUTD | `data/buildings.json` |
| What is in Buildings 1, 2, 3 and 5 and Block 61, for when someone asks for the building itself | Summed up from the places in this table | `data/whole_buildings.json` |
| 73 more places, such as Upper Changi MRT, Cheers, the One Stop Centre, the tennis courts, the playground, the drop-off points, the three car parks, the vending machines and the antique buildings | Door signs, photographed from 27 to 30 December 2026, and the author. The preschool is from [SUTD's website](https://www.sutd.edu.sg/campus-life/fnb-and-services/childcare-preschool-services/). Some positions © OpenStreetMap contributors (ODbL), and the rest are approximate | `data/more_places.json` |
| Other names for 21 rooms, mostly from their doors | Door signs, photographed from 27 to 30 December 2026, and the author | `data/sign_names.json` |
| Things that aren't rooms, such as the toilets and the climbing wall, and a few jokes. See [below](#not-rooms) | The author. NAMIC's room is from [SUTD's website](https://www.sutd.edu.sg/namic) | `data/common_questions.json` |
| Rooms to combine, correct or leave out. A place with several doors, such as the Auditorium (2.101 and 2.302), is one record | Door signs, and the author | `data/room_fixes.json` |
| What each place is for: a short description of every room and place, shown in replies and used by Gemini to pick the right one. See [below](#descriptions) | SUTD's web pages, door signs and the author, on 28 December 2026. [Every description and its source](data/README.md#descriptions) | `data/descriptions.json` |
| Hostel blocks 51, 53, 55, 57 and 59 | © OpenStreetMap contributors (ODbL). They replace modSUTD's single "Hostel" | `data/hostel_blocks.json` |
| Music rooms, squash courts, outdoor basketball court and street soccer (futsal) court | © OpenStreetMap contributors (ODbL), copied on 25 December 2026. SUTD's [sports centre page](https://www.sutd.edu.sg/Campus-Life/Sports-and-Recreation-Centre) confirms that it has them. The music rooms' numbers are from their doors. OpenStreetMap doesn't name the soccer court's sport, so that was checked against photos | `data/sports_and_music.json` |
| Food, printing and the cash machine | [SUTD's website](https://www.sutd.edu.sg/campus-life/fnb-and-services), with a source link and checked date for each. The Pi Lab, the hostel printers and most halal details are from the author. SUTD gives opening hours only for the canteen. Gomgom's, Luckin Coffee's and Hafu's are from their doors, and the others are from [Cheers](https://cheers.com.sg/store/cheers-sutd/) and Google Maps ([which is which](data/README.md#food-printing-and-cash)). Positions © OpenStreetMap contributors (ODbL) | `data/services.json` |
| Photos | 320 photos from the author, made smaller, without location data, and with faces and number plates blurred or people cropped out. Four more are from [Wikimedia Commons](https://commons.wikimedia.org/wiki/Category:Singapore_University_of_Technology_and_Design), by Smuconlaw and zhenkang ([CC BY-SA 4.0](https://creativecommons.org/licenses/by-sa/4.0/)), two of the bus stops are from [KartaView](https://kartaview.org), taken in 2023 ([CC BY-SA 4.0](https://creativecommons.org/licenses/by-sa/4.0/)), and 16 were found online, so their owners aren't known. [Photo credits](data/README.md#photo-credits) lists them. A place without its own photo gets one of its building, and the caption says so | `data/photos/`, listed in `data/photos.json` |
| Campus map | Drawn by `scripts/draw_map.py`, after the directory board on campus. It is a sketch, not to scale | `data/photos/campus_map.png` |
| Bus stops and headings | [SUTD's website](https://www.sutd.edu.sg/contact-us/directions-to-sutd/), [BusRouter SG](https://busrouter.sg) and LTA DataMall | `data/bus_stops.json` |
| Bus times | [LTA DataMall](https://datamall.lta.gov.sg), live, reused for up to 20 seconds | Not saved |
| Train times at Upper Changi MRT | [LTA DataMall](https://datamall.lta.gov.sg)'s train timetable, copied on 25 December 2026. It covers the extension to Sungei Bedok, and ends on 31 December 2027 | `data/train_times.json` |
| Train disruptions | LTA DataMall, live, reused for up to 1 minute | Not saved |
| Public holidays, when trains follow the Sunday timetable | [Ministry of Manpower](https://www.mom.gov.sg/employment-practices/public-holidays), up to the end of 2027 | `data/public_holidays.json` |
| Weather forecast, for the next two hours | NEA, through [data.gov.sg](https://data.gov.sg), live, reused for up to 5 minutes. It uses Tampines, the forecast area closest to SUTD | Not saved |
| Professors | Links to [SUTD's faculty directory](https://www.sutd.edu.sg/about/people/faculty/) | Not saved |

### What each place is for <a name="descriptions"></a>
A room's name often doesn't say what it is for. "Fab Lab" doesn't mention laser cutting, and "LEET Lab" says nothing about security classes. So every place has a short description, such as:

| Place | Description |
|---|---|
| Fab Lab | The SUTD Fab Lab is a prototyping facility equipped with laser cutters, 3D printers, CNC machines, and waterjet cutters that supports interdisciplinary design teaching and helps users turn ideas into tangible products |
| Fab Lab Satellites 4 and 5 (2.502 and 2.602) | A small branch of the Fab Lab for project work. It isn't known to offer 3D printing |
| Think Tanks 1 to 29 | A small classroom, mainly for lessons and tutorials. Also used for group discussions, project work, meetings and seminars |

- **Similar places share one.** All the think tanks have the same description, and so do the cohort classrooms, capstone rooms and studios. Larger sets also have a group name, such as "Think tanks", so that 29 of them count as one option instead of hiding every other kind of place.
- **Gemini uses them in two ways.** It can search by need, such as "3D printing" or "counselling", and it reads the description of each place it finds before answering. It is told not to say a place offers something unless the description does.
- **They are also a backup.** If Gemini can't answer, for example at the daily limit, SAM offers the places whose description fits best as "Did you mean".
- **People see them too.** When SAM finds a place, its reply ends with the description. If they ask "what's at the library", it comes first instead. In another language, or when Gemini answers, Gemini puts it in its own words. Lists of several places leave it out, and so do the few rooms nothing was found for.
- **Some are educated guesses.** Where no web page explains a room, its description comes from its name, its door sign or the author. For a few rooms nothing was found, and the description says so.

SUTD's website terms ask for written permission before its content is republished, so the descriptions are not copied word for word, and SAM links to SUTD's pages for professors instead of copying them. `data/professors.sample.json` holds invented people, used only in tests.

### Toilets, lockers and other things that aren't rooms <a name="not-rooms"></a>
SAM has a short answer ready for these, with or without Gemini:

| If you ask for | SAM says |
|---|---|
| Toilets | They are all around campus, so just follow the signs. SAM doesn't have a list of their exact locations |
| Rubbish bins | "Come on man... Do you really expect me to know where each rubbish bin is on campus?" |
| Building 4, the campus cats and a few others | More jokes. [All of them](data/README.md#things-that-arent-rooms) |
| Lockers | They are all around campus too, and SAM doesn't have a list of their exact locations |
| A clinic or nursing room | SUTD doesn't have one |
| A prayer room or quiet room | SUTD doesn't have one |
| The rock climbing wall | It is in Sports Hall 2 |
| The 3D printers | They are in the Fab Lab |
| The running track, soccer field or sports field | It is in the Stadium |
| The taxi stand | It is the drop-off point at the library |
| Bicycle parking | There is some beside Lecture Theatre 1, and around the hostels |
| NAMIC (National Additive Manufacturing Innovation Cluster) | It is in room 1.706 |

### Rooms that may be missing <a name="missing"></a>
Room numbers on a level normally run on from 01, so a gap may be a room that SAM doesn't know yet. It could also be a store, a plant room, a toilet or a number that was never used. Rooms after the last known number can't be spotted this way, and the hostels are left out because most rooms there are people's homes.

<!-- missing-rooms:start -->
| Building | Level | Numbers |
| --- | --- | --- |
| 1 | 2 | 1.201, 1.202 |
| 1 | 3 | 1.301, 1.303, 1.305 to 1.307, 1.316, 1.317 |
| 1 | 4 | 1.403, 1.405, 1.406 |
| 1 | 5 | 1.501, 1.516, 1.520 |
| 1 | 6 | 1.601, 1.613 |
| 1 | 7 | 1.701, 1.711 |
| 2 | 1 | 2.102, 2.104, 2.106 to 2.115 |
| 2 | 3 | 2.309, 2.315 |
| 2 | 4 | 2.407, 2.416 |
| 2 | 5 | 2.508, 2.516, 2.517 |
| 2 | 6 | 2.604, 2.608, 2.618 |
| 2 | 7 | 2.718 |
| 5 | 1 | 5.102, 5.104, 5.105, 5.107 |
| 5 | 3 | 5.304 |
| 61 | 1 | 61.104 |
| 61 | 2 | 61.207 |
<!-- missing-rooms:end -->

Some names also suggest rooms that SAM doesn't know:

| Name | What SAM knows | Not found yet |
|---|---|---|
| Meeting Rooms | 14, 22 and 26 to 29 | 1 to 13, 15 to 21, and 23 to 25 |
| Graduate Studies Clusters | 1 to 4, 6 and 7 | 5 |
| Fab Lab Satellites | 4 and 5 | 1 to 3 |
| TL/iTrust Labs | 1 to 6 and 8 to 12 | 7 |
| Information Systems Lab | SUTD's website mentions it | Its room number |
| DesignZ | SUTD's website mentions it | Its room number |

These numbers may never have been used. If you ask for one, SAM says it doesn't know that room and lists the numbers it does know.

### When something on campus changes <a name="changes"></a>
SAM answers from its own copy of the records, so a change on campus doesn't make it fail. It keeps giving the old answer until someone updates the record.

| What changes | What SAM does |
|---|---|
| Bus times, train disruptions, weather | Always up to date, because SAM fetches them when asked. If a feed is down, SAM says so |
| A room is renamed, moved or closed, or a food stall changes or has new hours | Gives the old details until the record is updated |
| A new room opens | Says it can't find it, and may suggest places with similar names |
| modSUTD changes its list | Nothing, until the new list is copied in |
| Train times | Copied from LTA's timetable, so `scripts/fetch_train_times.py` has to be run again when LTA changes it |

To update a record, edit the file in `data/`, run `scripts/list_places.py` and push to `main`. The tests stop the release if a record is broken, such as two places with the same code, a place without a description or a photo of a place that no longer exists. The live bot then keeps running its last good version.

**What SAM keeps about you:** on Azure, a chat's last three exchanges and its last place are used for 10 minutes, and deleted the next time SAM is awake. Shared locations are never saved or sent to the LLM. Questions that go to the agent are sent to Google with the person's Telegram username, so that SAM can use it in a reply. Google may use them to improve its products while SAM is on Gemini's free tier. LangSmith gets a record of the steps the agent took: the main bot sends times, tools and token counts but not what anyone wrote, while the test bot sends the text too.

<br>

## Testing, CI/CD and Azure <a name="cicd"></a>

CI/CD is set up in one file, `.github/workflows/ci.yml`. Every push to `main` runs three jobs, and each one starts only if the one before it passed: **test**, then **image**, then **release**. This includes edits to this page. The regular update of the usage table is the exception, and doesn't release SAM.

| Step | What it does | Status |
|---|---|---|
| CI | GitHub Actions checks the code with Ruff and runs about 600 pytest tests on every push, including against Microsoft's table emulator. The tests use pretend versions of Telegram, Gemini and the live feeds | Working |
| Docker | `Dockerfile` packages SAM, its libraries and its data into one image of about 470 MB. GitHub Actions builds it after the tests pass and keeps it in GitHub's registry | Working |
| Infrastructure as code | `infra/main.bicep` describes everything SAM needs on Azure, so it can be recreated with one command. `infra/alerts.bicep` emails a warning when a month's spending passes US$5 and US$20 | Working |
| CD | After the tests pass, GitHub Actions releases the new image to the test bot. If it starts, the main bot gets it too. If it doesn't, `scripts/release.py` puts the old version back and stops there | Working |

GitHub signs in to Azure without a password. Azure trusts only runs from this repository's `main` branch, and lets them change only SAM's two copies. They can also read SAM's log and the bill, for the usage table. Anyone who can push to `main` can therefore release SAM.

On Azure, SAM sleeps about five minutes after the last message, takes about six seconds to wake, and never runs more than one copy of each bot. That is meant to keep it within the free monthly allowance.

<br>

## Directory <a name="directory"></a>

```text
38.-SUTDAssistiveMaps_v2/
├── .github/
│   └── workflows/
│       ├── ci.yml                  Tests every change, builds the Docker image and releases it
│       └── usage.yml               Updates the usage table in this page every 2 days
├── data/                           The facts SAM answers from
│   ├── modsutd/
│   │   ├── LICENSE                 Apache 2.0, modSUTD's licence
│   │   ├── NOTICE                  modSUTD's credits and conditions
│   │   └── venues.json             225 rooms and places
│   ├── photos/                     Photos of places and buildings
│   ├── buildings.json              How many floors each building has
│   ├── bus_stops.json              Bus stops beside SUTD, and where each bus goes
│   ├── common_questions.json       Answers about things that aren't rooms, such as toilets
│   ├── descriptions.json           What each place is for, for replies and Gemini
│   ├── hostel_blocks.json          The five hostel blocks
│   ├── more_places.json            Places added from door signs and directory boards
│   ├── photos.json                 What each photo shows, and who took it
│   ├── professors.sample.json      Invented professors, for tests
│   ├── public_holidays.json        Days when trains follow the Sunday timetable
│   ├── README.md                   Every place SAM knows, room numbers not seen yet, and photo credits
│   ├── room_fixes.json             Rooms to combine, correct or leave out
│   ├── services.json               Food, printing and the cash machine
│   ├── sign_names.json             Other names for rooms, as on their doors
│   ├── sports_and_music.json       Sports courts and music rooms
│   ├── train_times.json            Every train at Upper Changi MRT
│   └── whole_buildings.json        Buildings as places of their own, and what is in them
├── docs/
│   └── poster.png                  The poster at the top of this page
├── evals/                          Measures how well SAM answers
│   ├── holdout.json                25 separate questions
│   ├── languages.json              11 questions in other languages
│   ├── options.json                15 open and precise questions, such as "where can I study?"
│   ├── purpose.json                12 questions about what a place is for
│   ├── questions.json              The 100 main questions
│   ├── run.py                      Scores SAM, with or without the LLM
│   └── trains.json                 9 questions about trains
├── infra/                          The Azure setup
│   ├── alerts.bicep                Emails a warning about spending, and lets GitHub read the bill
│   ├── live.bicepparam             Settings for the main bot
│   ├── main.bicep                  Everything to create on Azure
│   ├── test.bicepparam             Settings for the test bot
│   └── usage.bicep                 Lets GitHub read SAM's log, for the usage table
├── scripts/
│   ├── draw_map.py                 Draws the campus map
│   ├── fetch_professors.py         Collects professors from SUTD's public directory
│   ├── fetch_train_times.py        Copies the train timetable from LTA
│   ├── list_places.py              Writes data/README.md
│   ├── release.py                  Releases a version to Azure, or goes back to the old one
│   ├── set_webhook.py              Tells Telegram where SAM runs
│   └── usage_report.py             Updates the usage table in this page
├── src/
│   └── sam/                        SAM itself
│       ├── __init__.py             Marks this folder as a Python package
│       ├── agent.py                The LangGraph agent, its tools and its fact check
│       ├── assistant.py            Chooses between the simple search and the agent
│       ├── campus.py               The buildings, and how to read a room code
│       ├── cli.py                  Chat with SAM in a terminal
│       ├── dialog.py               Turns a message into a reply
│       ├── directory.py            Loads the rooms and places
│       ├── live.py                 Fetches bus times, train disruptions and the weather forecast
│       ├── around.py               Reads "nearest think tank to TT1": where from, and what for
│       ├── nearby.py               Finds the places closest to a point
│       ├── photos.py               Finds photos of a place or its building
│       ├── professors.py           Links to SUTD's page for a professor or pillar
│       ├── search.py               Decides which place a message means
│       ├── server.py               The FastAPI web server, for Azure
│       ├── services.py             Loads food, printing, cash and bus stops
│       ├── store.py                Remembers recent chat, daily limits and the number of people
│       ├── telegram_bot.py         Telegram commands, buttons, photos and maps
│       └── trains.py               Finds the next, first and last trains
├── tests/                          All run without the internet or an LLM
│   ├── fakes.py                    Pretend bus, train and rain feeds
│   ├── test_campus.py              Floors, added places and the list of places
│   ├── test_connection.py          Trying again when Telegram or Gemini fails
│   ├── test_faculty_links.py       Links to SUTD's pages for professors
│   ├── test_hostel.py              Hostel blocks, sports courts and music rooms
│   ├── test_languages.py           Questions in other languages
│   ├── test_menu.py                Telegram's command menu
│   ├── test_photos.py              Photos and map links
│   ├── test_pins.py                Map pins for food and bus stops
│   ├── test_real_professors.py     Professor search and collection
│   ├── test_release.py             Automatic release and rollback
│   ├── test_sam.py                 Room search and follow-up questions
│   ├── test_server.py              The web server, storage and limits
│   ├── test_stage2.py              Near me and professor search
│   ├── test_stage3.py              Rain, buses, food and printing
│   ├── test_stage4.py              The agent's wiring and safety rules
│   ├── test_trains.py              Train times and disruptions
│   └── test_usage_report.py        The usage table
├── .dockerignore                   Keeps everything else, such as keys, out of the image
├── .env                            Your keys (not uploaded)
├── .env.example                    An empty version of .env to copy
├── .gitattributes                  Same line endings on Windows and Linux
├── .gitignore                      Files that must not be uploaded
├── Dockerfile                      How to build SAM's Docker image
├── LICENSE                         MIT, for SAM's own code (not the data or photos)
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
| `LTA_ACCOUNT_KEY` | Live bus times and train disruptions | [LTA DataMall](https://datamall.lta.gov.sg), free | Optional |
| `LLM_MODEL` | Chooses the LLM. This is a name, not a key | Such as `google_genai:gemini-3.5-flash-lite` | Optional |
| `GOOGLE_API_KEY` | The agent, on Gemini | [Google AI Studio](https://aistudio.google.com), free tier | With Gemini |
| `LANGSMITH_API_KEY` | Records what the agent did | [LangSmith](https://smith.langchain.com), free plan | Optional |
| `LANGSMITH_TRACING`, `LANGSMITH_ENDPOINT`, `LANGSMITH_PROJECT` | Turn those records on, and say where they go. These are settings, not keys | See `.env.example` | With LangSmith |
| `TEST_TELEGRAM_BOT_TOKEN` | A second bot, for testing releases | @BotFather | For Azure |
| `WEBHOOK_SECRET`, `TEST_WEBHOOK_SECRET` | Prove that a message really came from Telegram, for each bot | A long random text you make up | For Azure |
| `REGISTRY_USER`, `REGISTRY_TOKEN` | Let Azure download the Docker image | GitHub, read-only | For Azure |

The weather forecast needs no key.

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

<br>

## Learning notes <a name="learning"></a>

What I learned about AI engineering from building SAM.

### 1. Most of an AI app isn't the AI
Gemini is one box in the [architecture](#architecture). Most of the work is around it: the data, the search, the tools, the checks, the limits and the server. Splitting these up also helped a lot. The part that answers questions knows nothing about Telegram, so I can test it on my laptop, score it with evals or put it behind another app.

An **agentic workflow** means the LLM decides the next step, instead of following a fixed script. In SAM, Gemini picks a tool, reads the result, then picks another tool or answers. That is flexible, but it can also go wrong in new ways, so the loop needs a maximum number of rounds, a check on the answer and a fallback. See [The LangGraph agent](#agent).

### 2. Not every question needs a smart answer
"TT20" only needs a lookup, not an LLM. So SAM **routes** each message: the free simple search goes first, and Gemini only gets what the search isn't sure about. The simple search alone gets 83 of the 100 test questions right, and gives no wrong answers. Up to 28 December 2026, only 47 of 461 real questions (10%) needed Gemini.

This saves tokens, and it is also faster and still works when Gemini is down. The hard part is knowing when the simple search *isn't* sure. A confident wrong answer is worse than passing the question on.

### 3. Open questions need a step in between
"Where can I study with friends?" has no single right room. SAM used to pick one, such as Cohort Classroom 1, which felt random. Now it takes a step in between:

1. Gemini turns the question into a few needs, such as "self-study" and "group discussion".
2. A tool finds different *kinds* of place for them. All 29 think tanks count as one option, or they would crowd out everything else.
3. SAM offers 2 to 4 options with a reason for each, and the user picks with a button.

Asking back is sometimes a better answer than answering.

### 4. A free quota has to be shared
Gemini's free plan allows 500 requests a day and 15 a minute, for everyone together. One question takes about two requests, because Gemini first picks a tool and then writes the answer. That forced me to think about how to split it between users:

- **A limit for each chat (30 a day),** so that one person can't use it all.
- **A limit for everyone (200 a day),** so that SAM stops before Google does. If each person asks two harder questions, that is enough for about 100 people a day.
- **Failed questions are given back,** since users shouldn't pay for Google's errors.
- **It gets simpler instead of breaking.** At the limit, SAM says so and still answers with the simple search.

The limit per minute matters too. A few people asking at once can reach it long before the daily one.

### 5. Better data can beat a better prompt
At first SAM only knew the names of places, and names say very little. After every place got a short [description](#descriptions), it could answer harder questions that never mention a place:

| Question | What SAM finds | Why the name isn't enough |
|---|---|---|
| "I feel stressed and want to talk to someone" | Wellbeing Services | The name doesn't mention counselling |
| "Where can I 3D print my model?" | Fab Lab | The name doesn't mention 3D printing |
| "Where do I practise hacking for security class?" | Leet Lab | The name doesn't mention security |

Giving an LLM your own facts to answer from is called **grounding**. Looking them up first and adding them to the prompt is the idea behind **RAG** (retrieval-augmented generation). SAM does it with a word search, not a vector database, which is enough for a few hundred places.

### 6. Making the photo dataset is exhausting lol
There are no online pictures for most places in SUTD, so I had to walk around campus and take them myself. I basically made the photo dataset from scratch: 320 photos, all sorted, named, made smaller, and with faces blurred or cropped out. Respect to everyone who collects data for a living.

### 7. Never trust the LLM's answer by default
An LLM can invent a room that sounds real. Asking it nicely in the prompt helps, but it isn't a guarantee. So plain code checks that every number, link and place name came from a tool, and sends the answer back if not. The rule I follow now: **if something must always be true, put it in code, not in the prompt.** The halal warning is added by code for the same reason.

### 8. Small models need simple jobs
When I first asked Gemini to offer options, I wrote more instructions. It still picked single rooms and pasted whole descriptions. What worked was a separate tool that returns a short list, with the instructions right beside it, while code makes the buttons. Changing what the model *sees* worked better than telling it more.

### 9. You can't improve what you don't measure
Trying a few questions by hand feels fine, but it hides mistakes. [Evals](#engineering) showed me things I would have missed:

- **A fix can break something else.** Adding descriptions to replies made some Spanish, French and Chinese answers switch to English.
- **The marking can be wrong too.** Read the failed answers, not just the score.
- **Scores on questions you have already fixed are too optimistic.** Keep some aside that you never look at.
- **LLM answers change between runs,** so one good answer proves little.

### 10. Plan for things to fail
Bus feeds go down, Telegram sends the same message twice, and Gemini runs out of quota. Each needs a plan: a timeout, one more try, a fallback, or an honest "I can't get that right now". Releases need one too, so a new version goes to the test bot first, and the old one comes back if it doesn't start.

### Words worth knowing
These come up often in AI engineering, and each one is in this project:

| Word | What it means | Where to see it |
|---|---|---|
| Tool calling | The LLM asks for a function to be run, and the code runs it | `agent.py` |
| Router | Decides which part of the system handles a question | `assistant.py` |
| Grounding | Answering from given facts, not from the LLM's memory | `agent.py`, `data/` |
| Guardrail | A check that stops a bad answer or too much use | `agent.py`, `assistant.py` |
| Graceful degradation | Getting simpler instead of breaking | `assistant.py` |
| Eval | A fixed set of questions that scores the system | `evals/` |
| Tracing | A record of each step the agent took | LangSmith |
| Idempotency | Handling the same message twice does no harm | `server.py`, `store.py` |
| Cold start | The wait while a sleeping server wakes up | `infra/main.bicep` |
| CI/CD | Testing and releasing each change automatically | `.github/workflows/ci.yml` |
