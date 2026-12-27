# SAM revamp: build plan

**Goal:** a campus assistant that is right or says it isn't sure. The old SAM's
worst habit is a confident wrong answer (`2.999` returns room 2.509).

**Rule for every stage:** facts come from a data source, such as the campus directory
or a live bus feed. An LLM may interpret a question, never supply a fact.

| Stage | What gets built | Done when |
|---|---|---|
| **1. Lookup bot** (built) | Search over modSUTD data, "did you mean" choices, simple follow-ups, Telegram bot, tests | SAM's known failures pass as tests |
| **2. Near me and professor search** (built) | Nearest places from a shared Telegram location; professor questions, which now link to SUTD's pages | Both work in Telegram |
| **3. Services, buses and rain** (built; live bus times need an LTA key) | Verified food and printing records, each with a source and a checked date; live bus times; rain warning | "Where can I print?" gives a sourced answer, and bus replies show when the data was fetched |
| **4. LLM agent** (built, running on Gemini) | LangGraph agent that calls the features above as tools, for questions the simple search can't resolve | It beats stage 1 on a ~100-question test set, with no new confident wrong answers |
| **5. Deployment** (built; the cost check is left) | Azure Container Apps, FastAPI, Docker, webhook, automatic release and rollback, usage caps | It runs with your laptop off |

## Feature details

### Counting people (added 25 Dec 2026)

- The usage table shows how many different people used the main bot this month and ever. There is no
  record from before this was added, so it starts from zero.
- SAM's table keeps one scrambled code per person: for good in the all-time list, and for 40 days
  in the month's list. SAM logs only the totals, so GitHub needs no access to the table.
- The code is made with `WEBHOOK_SECRET`. If that changes, everyone gets a new code and the all-time
  number counts them again. Moving away from Azure means copying the `people` rows.

### Nearest to a room (added 25 Dec 2026)

- `around.py` splits a question into where to start and what to look for. Both have to be clear.
  "Nearest think tank to TT1" and "I'm at TT1, where's the nearest think tank" are then answered by
  the simple search, so they work when Gemini's daily limit is used up.
- The start can be a room, a food outlet, a whole building, the MRT station, or "it" for the last
  place. The target can be a type of room, food, a bus stop, a lift or a name such as "gym".
- Questions with extra conditions, such as "quiet", go to Gemini. If it can't answer, SAM lists
  everything close by and says which words it didn't know.
- Each floor up or down counts as 25 m when ranking. That is a guess, so change
  `METRES_PER_FLOOR` in `nearby.py` if the order looks wrong. "Near me" doesn't use it, because a
  shared location has no floor.

### Near me (stage 2)

- You share a location in Telegram and pick a type of place. SAM lists the closest.
- Uses the coordinates already in the directory, so it needs no new data.
- Distances are straight lines, not walking routes, and the reply says so. Twelve
  places have only approximate coordinates and are marked.
- A GPS location doesn't reliably give the floor, so the reply always states it.
- The location is used for that one reply and not stored.

### Professor search (stage 2)

- **Since 24 Dec 2026 SAM links to SUTD's pages** for professors, and the agent has no professor
  tool. The rest of this section describes the search that is still in the code. It runs only
  where `data/professors.json` exists, which is never the case on Azure.
- `scripts/fetch_professors.py` collected 185 people on 24 Dec 2026; 82 list an office.
  Three who have left SUTD were skipped.
- **Permission is still open.** SUTD's website terms ask for written permission before its
  content is republished, so the records stay out of git.
- An office such as 1.402.02 has no position of its own, so the pin is for area 1.402 when
  the campus data has it (68 of the 82).

- Search by full or partial name, or by pillar (ASD, EPD, ESD, ISTD, DAI). If several
  people match, or the name is misspelt, SAM asks which one.
- One record per person; this is a sample one, used in tests:

  ```json
  {
    "name": "Ada Sample",
    "title": "Associate Professor",
    "pillars": ["ISTD"],
    "email": "ada.sample@example.com",
    "office": "SAMPLE-01",
    "source": "placeholder",
    "checked_on": null
  }
  ```

- The sample people are invented, and never mixed with real ones.
- Every reply from a placeholder record starts with "Sample data".
- Real records need a source and a checked date, and every reply shows both.

### Leaving campus (stage 3)

- Bus times from LTA DataMall, which needs a free account key. The key goes in
  `.env`, like the bot token.
- Rain warning from the data.gov.sg 2-hour forecast. Check its current access terms
  first.
- The forecast has no SUTD area, so SAM uses Tampines, the closest one, and says so.
- Covers the four stops beside SUTD. Without a key, SAM lists the stops and services.
- If a feed is down or old, SAM says so instead of guessing.
- Each answer says where the bus is heading, because the same service stops on both
  sides of the road.
- **Trains** (added 25 Dec 2026): next, first and last trains at Upper Changi MRT, both ways, from
  LTA's timetable, plus LTA's disruption notices. LTA doesn't publish live arrivals: the Ministry
  of Transport [said so in January 2026](https://www.mot.gov.sg/news-resources/newsroom/proposal-to-publish-real-time-train-arrival-data-on-lta-datamall/).
  Every reply says the times are planned.
- The timetable is copied into `data/` because the original is 29 MB for every line and changes
  rarely. It ends on 31 Dec 2027. Run `scripts/fetch_train_times.py` when LTA changes it, and add
  the 2028 public holidays by then. LTA adds late trains for some holiday eves, such as Christmas
  Eve 2026, so run it before those too. Until then SAM warns that trains may run later. Past its end date, SAM says it has no timetable.
- **Still to do:** check a reply while buses are running. The LTA key was accepted at
  3 am on 23 Dec 2026, when there were none.

### Music rooms and sports courts

- modSUTD's list doesn't have them, so they come from OpenStreetMap (read on 25 Dec 2026): Music
  Room 1 and 2 on Level 2 of Building 61, Squash Courts on Level 1, and two outdoor courts beside
  the pool. SUTD's sports centre page confirms it has all of these.
- OpenStreetMap doesn't say which sport the southern outdoor court is for. SUTD's photos and a
  satellite photo show it is the street soccer court.
- The music rooms' doors say 61.209 and 61.210 (seen on 27 Dec 2026).

### Photos (added 25 Dec 2026)

- A place's reply is a photo, with the address as a Google Maps link. Without a photo, SAM sends a
  map pin as before.
- The photos come from Wikimedia Commons. Each one was matched to a building by the position saved
  in the photo, and its caption says when it shows only the building.
- SUTD's website terms forbid copying its photos without written permission. Ask SUTD if more are
  needed, or take your own.
- To add your own: put it in `data/photos/` and add a line to `data/photos.json` with the room code
  under "places". Remove its location data first, and avoid faces.
- **28 Dec 2026:** 179 photos taken around campus were matched to places by their door signs, and
  replaced or joined the older ones. A place can now have up to five, sent together. People, faces
  and a number plate were blurred or cropped out, and the phone's hidden details were removed.
- The photos also showed 19 places that weren't in the records, now in `data/more_places.json`.
- modSUTD put the "Antique House" inside Building 2. SAM now has its three real spots, by the hostel:
  the pavilion, the opera stage and the houses at the pond. Their positions come from where Wikimedia
  Commons photos of them were taken, and from SUTD's campus map, so they are approximate.
- **Still to do:** photos of Building 3, and room numbers and positions for its Levels 4 to 7. Its
  directory board names 24 places there, so SAM has them as placeholders with the building's photo.
- **28 Dec 2026, later:** 85 more photos cover nearly all of Building 2. `data/README.md` lists every
  place that still has no photo of its own, and the room numbers that nobody has seen yet.
- Rooms that are one place are now one record, listed in `data/room_fixes.json`: for example, the
  Auditorium is 2.101 and 2.302. iTrust Lab 12 is 2.612A, and MARVL is only 2.301.09. The mini think tanks and all capacities were taken out.
- Captions no longer credit photos. The credits are in `data/README.md`, linked from `/about`,
  because the Wikimedia Commons licence asks for them.
- `/about` now sends one map, drawn by `scripts/draw_map.py` after the campus directory board.
- **To check:** the owners of five photos found online (the gym, the basketball court, the street
  soccer court, the One Stop Centre and the second one of the Aerial Arena).
- **Still to do:** SUTD's [virtual tour](https://virtualtour.sutd.edu.sg/) shows about 30 of these
  places, such as the pool and cohort classrooms. It was down on 25 Dec 2026. If it can open at one
  scene, SAM could link to it.

### Other languages (added 25 Dec 2026)

- A message that isn't in English skips the simple search and goes to Gemini, which looks things up
  in English and replies in the user's language. Room codes and place names stay in English.
- When Gemini's daily limit is used up, SAM says that it only understands English for now.
- `evals/languages.json` has 11 questions to check this. In the last run 10 were marked correct. The
  other was right too, in Chinese with "10 min", and the check now accepts that.

### Food and printing (stage 3)

- Records live in `data/services.json`, each with a source link and a checked date.
- Food outlets come from SUTD's website. Nobody has checked them in person yet.
- Printing replies no longer say "not confirmed yet", but nobody has checked these records with the
  library or the Pi Lab. The library's page blocked our request, so
  the details come from a search result. Check it with the library.

### LLM agent (stage 4)

- The simple search answers first. The agent only gets questions it isn't sure about.
- `agent <-> tools`, then `check`. The check rejects any number, link or place name that
  no tool returned, sends the answer back once, then falls back to the simple reply.
  It can't catch every mistake, such as pairing a real room with the wrong purpose.
- `LLM_MODEL` in `.env` picks the provider, so models can be compared on the same test.
- Caps: 5 rounds of tools a question, 30 questions a day per chat, 200 a day in total. A question
  isn't counted if Gemini fails, for example because Google's free limit was reached. It is counted
  if Gemini answered but SAM's check rejected the answer. At the limit, SAM says so.
- The LLM provider sees the question and up to three recent exchanges in that chat. It
  never sees a shared location.
- `evals/questions.json` has 100 questions. Before the agent, the simple search got 60
  right, was unsure on 38 and wrong on 2; both wrong ones asked what was near a room.
- **Check on 25 Dec 2026, after adding trains:** 96 correct, 2 unsure, 2 wrong. Gemini gave a route to
  Simei from memory, so the prompt now forbids that. In the rerun, 87 questions were all correct,
  but the other 13 hit Gemini's limit of 500 requests a day, so they weren't rechecked. Tests and
  both bots share that limit: a full run uses about 150.
- **Check on 25 Dec 2026, after adding languages and photos:** 97 correct, 1 unsure, 2 wrong, and
  all 9 train questions correct. Asked for a lab near the Physics Lab on level 4, it gave one on
  level 7, because "near" compared map positions only (fixed the same day, below). Asked for the Wi-Fi password, it sent the
  user to IT Care, which is sensible but isn't in the records.
- **Check on 28 Dec 2026, after adding 42 places and the new photos:** 98 correct, 0 unsure, 2 wrong. Both
  were wrong before: the lost wallet gets the Fire Command Centre, and the Wi-Fi password IT Care.
- **Check on 28 Dec 2026, after combining rooms and removing capacities:** 100 correct. Six of the 100
  questions were about capacity, so three now ask for something else and three check that SAM doesn't
  invent a number. On the 25 kept-aside questions (five changed the same way): 23 correct, 1 unsure,
  1 wrong. The wrong one sent 3D printing to the paper printers. That was fixed the same day.
- **Results, 23 Dec 2026**, `gemini-3.5-flash-lite` on the free tier:

  | | Correct | Unsure | Wrong |
  |---|---|---|---|
  | Simple search only | 60 | 40 | 0 |
  | With Gemini, first run (regraded, approximate) | 82 | 17 | 1 |
  | With Gemini, after the first fixes | 97 | 0 | 3 |
  | With Gemini, after the second fixes | 98 | 1 | 1 |
  | With Gemini, after removing the professor tool | 98 | 2 | 0 |

  The fixes were made after reading earlier failures, so 98 is optimistic. A fairer score
  is 20 of 25 on `evals/holdout.json`, questions written before the second fixes were
  tested (simple search: 8 of 25). Two of the other five were a rate limit and a network
  failure. One fix came from that set, so it is now used up too.
  Answers also vary between runs.
- "No new confident wrong answers" was met in the latest run, but one run doesn't settle it. The
  run before suggested the Tissue
  Culture Room, a lab room filed under Meeting Room, for a discussion.
- The fact check compares numbers, not pairs. It let through "2.302, Building 3" because
  a 3 appeared elsewhere in the tool result.
- "Closest" compares map positions only, so it can suggest a room on another floor.
- The free tier allows 15 requests a minute, about 5 to 7 questions, and Google sometimes returned 503.
  SAM then falls back to the simple reply. The median LLM reply took about 4 seconds.
- One slow LLM reply holds up the next user when SAM runs on a laptop. The web server
  answers several chats at once, so there it doesn't.

### Deployment (stage 5)

```
Telegram -> Azure Container Apps (FastAPI + SAM in a Docker image) -> Gemini, LTA, NEA
                  |
                  +-> Azure Table Storage: recent chat, daily limits, updates already handled
```

- [x] SAM runs as a web server, tested against Microsoft's table emulator and a simulated Telegram
- [x] Docker image (438 MB), built and stored by GitHub after the tests pass
- [x] Code on GitHub, private until SUTD replies about its content
- [x] First release with a separate test bot, on 24 Dec 2026; spending alerts at US$5 and US$20
- [x] Time real wake-ups: about 6 seconds (measured twice: 6.6 and 6.1)
- [x] Usage table in the README (`scripts/usage_report.py`), counted from SAM's own logs, because
  Express doesn't fill in Azure's usage graphs. GitHub updates it once a week
  (`.github/workflows/usage.yml`), and doing so doesn't release SAM.
- [x] LangSmith records each agent run. The main bot leaves out what people wrote. If LangSmith
  can't be reached, SAM still replies
- [ ] Check that Container Apps costs US$0 after a few days
- [x] Automatic test, release and rollback from GitHub (`scripts/release.py`)
- [x] Move @sam_version2_bot over and stop the laptop copy

Size and cost:

- Region: Malaysia West. This subscription allows only India South Central, Korea Central,
  Malaysia West, Japan East and Indonesia Central. Japan East is the fallback.
- Half a processor and 1 GB, at most one copy. The free monthly allowance is then about 100
  hours awake. Beyond it, an hour costs about 6.5 US cents from the US$100 yearly credit.
- SAM sleeps about 5 minutes after the last message, so the free hours cover about 1,000
  separate chats a month. Express, the kind of environment used, has no setting for this.
- The standard kind could sleep sooner but took about 46 seconds to wake (45.8 and 47.6), too
  long to wait for a reply. Express also needs a user-assigned identity.
- On a laptop at this size, SAM wakes in about 4.5 seconds. The first question that needs the
  LLM takes about 10 seconds more, because its libraries load only then. On Azure that first question took 16 seconds while
  SAM was already awake.
- Azure for Students can't be renewed after graduation, so SAM moves to another host first. See
  "Moving off Azure" below.

Decisions:

- Only requests carrying Telegram's secret header are handled.
- An update is marked as handled before SAM answers it. If SAM crashes halfway that
  message goes unanswered, which is better than answering it twice.
- Several chats are answered at once, but one message at a time within a chat.
- If a connection to Telegram can't be opened, SAM tries again up to 3 times. In the first real
  chat on Azure one reply was lost this way. Nothing was sent yet, so nobody gets it twice.
- If Gemini is busy, SAM tries once more before falling back to the simple reply. Google's library
  counts the first try, so the earlier setting of 1 meant it never tried again.
- Table Storage rather than Cosmos DB, because it is billed per use with no monthly fee. It
  can't delete old rows by itself, so SAM does when it wakes and every 10 minutes while awake.
- A chat's last three exchanges are ignored after 10 minutes, but the row stays in the table
  until SAM is next awake. Shared locations are never saved.
- If the table is down, SAM still answers but doesn't use the LLM, as it can't check limits.
- This subscription allows one Express environment in a region. Both bots therefore run in the
  one in the `sam-test` group, and share its log. Don't delete that group while the main bot runs.
- GitHub signs in to Azure without a stored password, only from the `main` branch. It can change
  SAM's two copies and nothing else. Whoever can push to `main` can release SAM.
- Don't try images from another registry on these copies. It removed the test copy's sign-in to
  GitHub's registry, so the next release was refused and rolled back. Running `infra/main.bicep`
  again restores it. Azure also remembers the refusal for that image, so release a new commit.
- A release counts as working when `/health` reports the new commit. That shows SAM started, not
  that its answers are good. The tests cover the answers.
- Azure downloads the image with a GitHub token that can only read packages. It expires on
  24 Dec 2027, and SAM can't start on Azure without it.
- A chat's messages join its queue as they arrive. SAM first looked up repeats before queueing,
  so of two quick messages the second could be answered first. Found while checking
  why a GitHub test run failed.

### Moving off Azure (planned 25 Dec 2026)

Graduation is in May 2027. The move to Vercel's free Hobby plan should be finished in April.

Why then:

- Microsoft's pages say Azure for Students is for students and can be renewed only while you are
  one. They don't say what happens to a year that has already started, so it may run on until about
  December 2027. Don't count on it.
- The Azure account signs in with an SUTD email. If that login stops working, nobody can manage
  SAM on Azure. SUTD's alumni FAQ says graduates keep their SUTD email, but the page is old, so ask
  SUTD IT.
- Azure also stops when the credit runs out, and its token for GitHub's images expires on
  24 Dec 2027.

Hosts compared, from their own pages on 25 Dec 2026:

| | Vercel Hobby (the pick) | Render free (the backup) |
|---|---|---|
| Free each month | 4 processor hours, 360 GB-hours of memory, 1 million requests | 750 hours |
| Waking up | Not measured yet | About a minute |
| Runs SAM's Docker image | Not stated, so SAM would run as plain Python | Yes |
| Singapore | Yes (`sin1`) | Not stated |
| Over the limit | SAM is paused, not billed. It may need restarting by hand | SAM is suspended until next month |

Vercel's pages don't say whether Hobby needs a payment card. If it asks for one, use Render.

What changes:

| Part | Now | After |
|---|---|---|
| `store.py` | Azure Table Storage | Upstash Redis: 500,000 commands a month and one free database, so both bots share it |
| `server.py` | Started by Docker | Also gives Vercel a ready-made `app` |
| One message at a time per chat | A lock inside the only copy | A lock in Redis, because Vercel may run several copies |
| Usage table and people count | Read from Azure's log | Counted in Redis, because Hobby keeps logs for only 1 hour |
| `release.py` and `ci.yml` | Azure, test bot first, with rollback | Vercel, with the same order and rollback |
| `infra/` | Sets up Azure | Removed at the end |

The search, the agent, the campus data and the Telegram bots stay the same. Users notice nothing.

Steps:

1. **January and February: accounts.** Ask SUTD IT how long the login lasts. Make sure GitHub,
   Google (Gemini), LangSmith and LTA each sign in with a personal email. Add a personal email to
   GitHub but keep the SUTD one listed, so past commits still count as yours.
2. **March: code.** Add the Redis store, with the same tests as the Azure one. Then add the Vercel
   entry point, the Redis lock and the usage counts. Azure keeps running meanwhile.
3. **Early April: test bot.** Move only the test bot, for two weeks. Go on only if it needs no
   card, wakes in under 10 seconds, passes all the tests and stays well inside the free limits.
4. **Late April: main bot.** Copy the list of people and keep the same `WEBHOOK_SECRET`, or everyone
   would be counted twice. Then point Telegram at the new address. To undo it, point Telegram back.
5. **End of May: tidy up.** After a month without problems, delete SAM from Azure and cancel its
   GitHub token. Until then Azure stays asleep as a backup and costs almost nothing.

Afterwards: Upstash deletes a free database after about 30 days without requests, so the weekly
usage job must also read from it.

Sources: [Vercel Hobby](https://vercel.com/docs/plans/hobby),
[Vercel regions](https://vercel.com/docs/regions),
[Render free](https://render.com/docs/free), [Render Docker](https://render.com/hosting/docker),
[Upstash](https://upstash.com/docs/redis/help/faq),
[Azure for Students](https://azure.microsoft.com/en-us/free/students),
[SUTD alumni FAQ](https://alumniuat.sutd.edu.sg/faqs/).

### Agent tools (stage 4)

| Tool | Answers | Available from |
|---|---|---|
| `search_places` | Where is it, and what fits my needs? | Stage 1 data |
| `find_nearby` | What's close to this room? | Stage 2 |
| `find_services` | Where can I eat or print? | Stage 3 |
| `get_bus_times`, `get_train_times`, `get_rain_forecast` | Should I leave now? | Stage 3 |

All tools only read data.

## Decisions

- **MIT licence** for SAM's own code: anyone may use it if they keep the notice. It doesn't cover
  modSUTD's data (Apache 2.0) or OpenStreetMap's (ODbL), which keep their own terms.
- **Search first, LLM second.** Exact lookups stay free, instant and testable, and
  still work when an LLM quota runs out.
- **JSON files for campus data.** The places fit in memory. Azure's table holds only what
  changes: recent chat and limits.
- **Azure Container Apps.** SAM is idle most of the day and costs nothing while asleep. Azure
  for Students needs no payment card, which AWS does once its free plan ends. On a laptop SAM
  still uses long polling, which needs no public URL.
- **FastAPI, not Kubernetes.** Container Apps needs a web server in the image. It also starts
  and stops SAM, which is the part of Kubernetes SAM would use.
