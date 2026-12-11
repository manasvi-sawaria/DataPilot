# AI Data Agent

Ask questions about a ride-sharing database in plain English and get answers backed by SQL. It can also clean and transform CSV/JSON data (ETL) into files you can download.

Built with LangGraph, Gemini, PostgreSQL, FastAPI and React. 

**Live demo:** https://ai-data-agent-5oy6.onrender.com/ (SQL questions only, needs an access code; the first request can take about a minute while the free server wakes up)

![UI](docs/ui.png)

## How it works

```
question → router ─┬─ sql → clarify → schema → generate SQL → SQL guard → run (read-only user) → answer
                   │                                ↑                          │
                   │                                └──── retry on error (2x) ─┘
                   ├─ etl → tools: extract / transform → AI-written pandas runs in a Docker sandbox → file
                   └─ other → short reply
```

## What I added

| Area | What |
|---|---|
| Evals | Result-based checker for SQL and for ETL output files, plus an unseen question set |
| Accuracy | Schema with foreign keys and real category values, a clarify step, self-correction loop (up to 2 retries), LIMIT/ORDER BY rules |
| Security | Read-only DB user (`agent_ro`, 5 s timeout), SQL guard with sqlglot (one SELECT only, no dangerous functions, only known tables, LIMIT 1000), safer ETL (timeouts, public URLs only, fixed folders) |
| Sandbox | AI-written pandas code runs in Docker: no network, 512 MB, 30 s, read-only input |
| Memory | Short-term conversation memory (`thread_id`), so follow-up questions work |
| Observability | LangSmith tracing |
| App | FastAPI backend + React UI, ETL file download with path checks |
| Deploy | Render (Docker) + Neon Postgres, with ETL off, an access code and email/phone blocked |
| Tests | pytest for the SQL guard and PII blocking |

## Results

| Eval | Score |
|---|---|
| Eval set, before fixes | 12/20 = 60% |
| Eval set, after fixes | 20/20 = 100% |
| Unseen questions (not used for fixing) | 28/29 = 97% |

The one unseen miss returned `2025-08` where the checker expected `8`: the answer was right, the checker needs an exact match. Results are in `evals/v2/results/` and `evals/holdout/results/`. The ORDER BY rule was added after these runs.

## Run locally

Needs Python (uv), PostgreSQL, Node and Docker Desktop.

```powershell
uv sync
copy .env.example .env      # fill in DB settings, GOOGLE_API_KEY, AGENT_DB_USER/PASSWORD
uv run python feed_db.py    # creates and fills the 5 tables
docker build -t etl-sandbox sandbox
```

Create the read-only user as shown in `.env.example`, then run in two terminals:

```powershell
uv run uvicorn api.main:app --reload
```
```powershell
cd frontend; npm install; npm run dev
```

Open http://localhost:5173. Example questions:
- How many rides were cancelled?
- Count of cancelled rides per cancellation reason
- Keep only cancelled rides from data/rides.csv and save as CSV in data/transform (ETL, local only)

Tests: `uv run pytest`. Evals: `uv run python -m evals.v2.run --name after`.

## Why ETL is off in the live demo

ETL runs AI-written code, so it only runs inside the Docker sandbox. Render can't run Docker inside its container, so the live demo turns ETL off (`ETL_ENABLED=false`) instead of running the code unsafely. If Docker isn't available, ETL turns itself off too. The demo video below shows the full version locally.

Demo video: VIDEO_LINK_HERE

## Deployment

| Part | Where |
|---|---|
| App (FastAPI + React build, one Docker image) | Render, free web service, redeploys on every push to `main` |
| Database | Neon Postgres, agent connects as the read-only `agent_ro` |
| Live settings | `ETL_ENABLED=false`, `ACCESS_CODE`, `BLOCK_PII=true`, `DB_SSLMODE=require`, `LLM_MODEL_MEDIUM`/`LLM_MODEL_HIGH=gemini-3.5-flash-lite` |

The same code runs locally and live; only these settings differ. Conversation memory is kept in server memory, so it resets when the free server sleeps.

## Future work

- Human approval before running risky steps (HITL)
- Persistent memory in Postgres
- MCP server for the tools
- Date-aware eval checker and a bigger unseen set
