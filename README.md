# Plan My Yatra

**Live app: <https://plan-my-yatra-klam.onrender.com>** (free hosting, so the first visit can take about a minute)

A guide to **Uttarakhand**: its dhams, temples, towns, villages and treks, built to learn
LLMs, prompting, Pydantic, agents, guardrails, evals and system design. Chat with
**Yatra Mitra**, search villages, plan your days and request a registered local guide.

Nothing is demo data. Places come from Wikipedia, photos from Wikimedia Commons (listed in PHOTO_CREDITS.md), villages from OpenStreetMap, and buses,
trains, helicopters and government rest houses link to their official sites. The village
list is not complete. Weather is live; driving times and nearby stays need a free Geoapify key.
There are no live fares or road closure reports.

## Run it

You need Python 3.12+ and a free key from <https://aistudio.google.com/apikey>.
In PowerShell, inside this folder:

```powershell
.venv\Scripts\python.exe -m pip install -r requirements.txt
```

Copy `.env.example` to `.env` and paste your key (skip this if `.env` already exists), then:

```powershell
.venv\Scripts\python.exe run.py
```

Open <http://localhost:8501>. API documentation is at <http://127.0.0.1:8000/docs>.
Press **Ctrl+C** to stop both servers.

**First visit:** create an account in the sidebar. No accounts or guides exist until people
register. To approve guides, make your own account an admin:

```powershell
.venv\Scripts\python.exe -m app.make_admin yourusername
```

Without a Gemini key, Explore, Guides and My trips still work. Chat, Planner and
"describe your trip" need the key.

A sign-in lasts 24 hours. After 5 wrong passwords, that username must wait 15 minutes
(restarting the app clears the wait).

New accounts say whether they are a tourist, guide or driver and give name, age, gender, phone and email.
Users change these, their username or password under **Account settings** in the sidebar, and can ask
Yatra Mitra to show them (the app prints them; they are not sent to the AI). **Forgot password?** leaves a
request that the admin handles under **Users**. If someone
forgets their password, check it is really their account, then set a temporary one:

```powershell
.venv\Scripts\python.exe -m app.reset_password theirusername
```

## The pages

| Page | What you can do |
|---|---|
| Home | Search, describe a trip in Hinglish, read about the Char Dham |
| Yatra Mitra | Ask anything about Uttarakhand; request a guide with a "yes" |
| Explore | Places, villages on a map, official booking sites |
| Planner | Day-by-day itinerary and a tick-off packing list |
| Transport | Request a local taxi or jeep, links for bus and train |
| Guides | Find a registered guide, or register as one |
| My trips | Follow your requests, cancel, and review from the day of the trip |
| Front door | Visitors first choose traveller, guide or driver; travellers may look around without signing in |
| Partner portal | Guides and drivers see only new requests, upcoming trips and their profile, where they change their price or phone or switch themselves off |
| Admin portal | An admin signs in like anyone else and gets Dashboard (counts and charts), Approvals, Listings (guides and drivers apart), Bookings and Users |

## The 8 phases, explained

| Phase | Idea | Where to read the code |
|---|---|---|
| 1 LLM basics | A model call is text in, text out, plus tokens. It has no memory, so history is resent each turn. | `app/llm.py` |
| 2 Prompting | Role, goal, rules, format, examples. Prompts live in files so you can version them. | `prompts/`, `app/features.py` |
| 3 Pydantic | Never trust raw model text. The model fills a schema; code validates it, retries once, or asks you. | `app/models.py`, `extract_trip` in `app/features.py` |
| 4 LLM application | An API server, chat history, and facts looked up before the model answers. | `app/api.py`, `app/knowledge.py`, `streamlit_app.py` |
| 5 Agentic AI | The model picks a tool, your code runs it, the result goes back, repeat (at most 6 rounds). | `app/agent.py`, `app/tools.py` |
| 6 Guardrails | Checks before the model, on tool data, and after. A booking needs a human "yes". | `app/guardrails.py`, `resolve_pending` in `app/agent.py` |
| 7 Evals | A fixed set of conversations scored after each change, and a log of every run. | `tests/`, `evals/run_evals.py`, `app/observability.py` |
| 8 System design | Database, roles, rate limits, caching and the guides marketplace. | `app/db.py`, `app/services.py`, `docs/DESIGN.md` |

Prompt versions: `system_v1`–`v4` are your earlier Phase 2 experiments, kept as history. The app's chat
uses `system_agent_v8`: Uttarakhand only, answers from sources, and says when it does not know.

## Folders

| Folder | What is in it |
|---|---|
| `app/` | Backend: API, agent, guardrails, database |
| `app_pages/`, `ui/`, `streamlit_app.py` | The web interface |
| `prompts/` | Prompt files the app uses, plus your earlier versions |
| `knowledge/` | What the app knows: places, villages, official links |
| `scripts/` | Refreshes the knowledge from Wikipedia and OpenStreetMap |
| `tests/`, `evals/` | Offline tests and live-model scoring |
| `docs/` | Design note |

## Test it

Offline tests (no Gemini calls):

```powershell
.venv\Scripts\python.exe -m pytest -q
```

Evals against the real model (uses your quota; start small):

```powershell
.venv\Scripts\python.exe -m evals.run_evals --limit 10
```

## Turn on maps

1. Create a free account at [Geoapify](https://www.geoapify.com/) (no card), make a project and copy its API key.
2. Add `GEOAPIFY_API_KEY=your-key` to `.env` and restart the app.

The app stops at 500 map requests a day (`GEOAPIFY_DAILY_LIMIT`); the free plan allows more.
Geoapify and OpenStreetMap must be credited wherever their results are shown. Stays are only
those on the map, with no ratings or prices. Weather comes from [Open-Meteo](https://open-meteo.com/), free for non-commercial use.

## Refresh the knowledge

```powershell
.venv\Scripts\python.exe scripts\import_knowledge.py villages
```

```powershell
.venv\Scripts\python.exe scripts\import_knowledge.py places --fresh
```

Restart the app afterwards. The free services limit repeated requests, so this takes a while.
Wikipedia text is CC BY-SA 4.0 and OpenStreetMap data is ODbL: keep the credits visible.

## Settings (`.env`)

| Name | Default |
|---|---|
| `GEMINI_API_KEY` | none, required for AI features |
| `GEMINI_MODEL` | `gemini-3.5-flash-lite` |
| `DATABASE_URL` | SQLite file at `data/uttarakhand.db` |
| `MONGODB_URI` | empty; when set, MongoDB is used instead of SQLite |
| `MONGODB_DB` | `plan_my_yatra` |
| `YATRA_API_URL` | `http://127.0.0.1:8000` |

## Not built yet

- Road closure or landslide reports
- Homestay and rental partners; booking buses, trains or flights inside the app
- Online hosting and partner notifications

## Use MongoDB

The business rules use one small `Store` interface (`app/storage.py`) with two implementations, SQLite and
MongoDB. The same tests run against both (MongoDB is simulated with `mongomock`).

1. Create a free cluster at MongoDB Atlas, add a database user, and allow your IP address.
2. Copy the "Drivers" connection string and put it in `.env` as `MONGODB_URI=...`. Never commit this file.
3. Copy your existing records once:

```powershell
.venv\Scripts\python.exe -m app.move_to_mongo
```

4. Start the app. `http://localhost:8000/health` shows which database is in use.

## Put it online

`render.yaml` describes one free web service on Render running both parts.

1. Put the project on GitHub. `.gitignore` keeps `.env`, local data and logs off it.
2. In Render, create a Blueprint from the repository and type the secret values when asked.
3. In MongoDB Atlas, under Network Access, allow the outbound addresses Render shows for the service.

The free service sleeps when unused, so open the link a minute before showing it.
