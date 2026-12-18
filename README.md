# DataPilot

You ask a question about a ride-sharing database in plain English ("how many rides were cancelled?"), and the agent writes the SQL, runs it and tells you the answer. It can also do small ETL jobs: clean or reshape a CSV, or pull data from an API, and give you the file.

It's built with LangGraph, Gemini, PostgreSQL, FastAPI and React.

**Live demo:** https://ai-data-agent-5oy6.onrender.com/

It's SQL only, and you need an access code; the reasons are further down. It runs on a free server that sleeps, so the first question can take about a minute.

**Demo video** (includes ETL, running locally): VIDEO_LINK_HERE

![DataPilot shows the SQL query and counts 10,499 reviews rated above 3 stars](docs/ui.png)

## How it works

```
question → router ─┬─ sql → clarify → schema → generate SQL → SQL guard → run (read-only user) → answer
                   │                                ↑                          │
                   │                                └──── retry on error (2x) ─┘
                   ├─ etl → tools: extract / transform → AI-written pandas runs in a Docker sandbox → file
                   └─ other → short reply
```

A router decides whether the message is a database question, an ETL job or neither. For SQL, the agent rewrites the question only to make it clearer, looks at the schema, writes a query, checks that the query is safe, runs it and turns the result into an answer. If Postgres throws an error, the agent gets the error back and tries again, up to twice.

## Making it accurate

Before changing anything, I wrote 20 harder questions (14 SQL, 6 ETL) with known correct answers. The checker doesn't compare SQL text. It runs my reference query and the agent's query, then compares the results. For ETL it checks that the output file exists and has the right shape.

The first run scored **12/20 (60%)**. Looking at why each one failed was the most useful part of the project:

- **"How many rides were cancelled?" → 20,000.** The SQL was right; the answer was 1,925. The answer step was getting the raw row `(1925, 20000, 9.63)` without column names, so it picked the wrong number. It now gets column names.
- **"Which month had the most…" questions returned a top-10 list.** The prompt said "always LIMIT 10". Now "which … most" questions return one row.
- **One query failed because the SQL said `paymentsWHERE`.** A missing space. Instead of special-casing it, I added a retry: on a database error, the model sees the error and its own SQL and fixes it.
- **4 of the 6 ETL tasks had correct data but saved it as a file named after the folder,** with no `.csv`. The prompt said "save the data at {output_folder}", which the model read literally.
- **The "clarify" step was quietly adding filters,** like `payment_status = 'completed'`, that nobody asked for. It's now only allowed to clarify.
- **The schema text listed columns in a different order from the sample values,** which confused it. I also added foreign keys and the real category values (`'cancelled'`, `'ON'` for Ontario) to the schema text.

After these fixes it got **20/20**. But I fixed things after seeing which questions failed, so 100% on that same set doesn't prove much. So I wrote 29 new questions it had never seen and ran them once, with no changes afterwards: **28/29 (97%)**.

The one miss was "In 2025, which month had the most completed rides?". The agent said `2025-08`, which is right, but my checker wanted `8`. That's a checker problem, and I left it unfixed, because changing the checker after seeing the result would make the score less honest.

| Run | Score |
|---|---|
| Eval set, before fixes | 12/20 = 60% |
| Eval set, after fixes | 20/20 = 100% |
| Unseen questions (run once) | 28/29 = 97% |

The results are in `evals/v2/results/` and `evals/holdout/results/`. There were meant to be 30 unseen questions, but the free Gemini quota ran out before the last one, so I left it out rather than guess.

One change came after these runs. The SQL prompt now always asks for an `ORDER BY` on multi-row results. I noticed the answer text and the results table sometimes listed the same numbers in different orders, because the LLM was re-sorting them on its own. Now the database decides the order, and the LLM just copies it.

## Making it safe

The agent writes SQL and Python that I don't see before it runs, so I didn't want to rely on the model behaving. There are several layers, and each one assumes the one before it might fail:

1. **SQL guard** (`guardrails/sql_guard.py`, using sqlglot). This is plain code, not AI. It allows exactly one SELECT, only on the 5 known tables, with no risky functions, and it adds `LIMIT 1000`. It catches tricks like `SELECT …; DROP …`. There are pytest tests for it.
2. **An LLM safety check** on the query.
3. **A read-only database user** (`agent_ro`) with a 5-second statement timeout. Even if something got past the first two, Postgres itself would refuse to change anything.
4. **ETL code runs in Docker, never in `exec()`.** No network, 512 MB of memory, 30 seconds, read-only input, and only the output folder is writable. I tested it with network calls, a memory hog and an infinite loop; all three were stopped.
5. **Downloads and URLs are restricted.** ETL only fetches public http(s) URLs, so nothing like `localhost` or private IPs. The download endpoint only serves csv/json/parquet files inside `data/`, so requests like `../.env` get nothing.

## Other things I added

- **Follow-up questions.** "How many rides were cancelled?" then "and how many were completed?" works. It uses LangGraph's checkpointer with one thread per conversation.
- **A FastAPI backend and a small React UI.** The SQL and the result table are behind links under each answer, and ETL files can be downloaded. I chose this over Streamlit because it gives a real API that other apps can call.
- **LangSmith tracing.** That's how I found that a question takes about 15 seconds and `generate_sql` is the slowest step (about 4.8 s), mostly because the schema text is big. Early on, one question took 4.5 minutes. Part of that was Gemini's "thinking" being on by default; the rest was my mobile network.
- **Switched the model to Gemini Flash-Lite,** for the free tier: 500 requests a day, where Flash only allows 20.

## The live demo, and why ETL is off there

It runs on Render (free, Docker) with the database on Neon Postgres. The same code runs locally and live; only the settings differ.

ETL is switched off live. ETL means running AI-written code, which I only allow inside the Docker sandbox, and Render can't run Docker inside its container. I didn't want to bring back `exec()` just for the demo, so the feature is off instead (`ETL_ENABLED=false`). It also turns itself off anywhere Docker isn't available. The demo video shows ETL working locally.

The live site also has an access code, so strangers can't use up my free Gemini quota, and it blocks queries that read users' emails or phone numbers (`BLOCK_PII=true`).

Things I ran into while deploying:
- an invalid Gemini key
- two of the model settings still defaulted to Flash, which only allows 20 requests a day
- a database password that didn't match Neon, which I found in Render's logs

Conversation memory lives in the server's RAM, so it resets when the free server goes to sleep.

## Run it locally

You need Python with uv, PostgreSQL, Node and Docker Desktop.

```bash
uv sync
cp .env.example .env          # Windows: copy .env.example .env
```

Fill in `.env`: your Gemini key (`GOOGLE_API_KEY`), your Postgres login, and a password for the read-only user. Then:

```bash
uv run python feed_db.py            # creates the 5 tables and loads the CSVs
docker build -t etl-sandbox sandbox # the ETL sandbox image
```

Create the read-only user with the SQL in `.env.example`. Then start the API and the UI in two terminals:

```bash
uv run uvicorn api.main:app --reload
```
```bash
cd frontend && npm install && npm run dev   # Windows PowerShell: cd frontend; npm install; npm run dev
```

Open http://localhost:5173 and try:
- How many rides were cancelled?
- Count of cancelled rides per cancellation reason
- Keep only cancelled rides from data/rides.csv and save as CSV in data/transform (ETL, local only)

To run the tests: `uv run pytest`. To run the evals: `uv run python -m evals.v2.run --name after`. The evals use a lot of the free Gemini quota.

## What I'd do next

- **Human approval for risky steps.** I designed this with LangGraph's `interrupt()`, but didn't build it. Thinking it through, I realised that if the person asking is also the one who clicks "approve", it protects nothing for personal data. So reading PII would need an admin's approval, while self-approval only makes sense for things like "this will overwrite a file, continue?".
- **Keep conversation memory in Postgres,** so it survives restarts.
- **Run ETL online** on a VM where Docker works.
- **An MCP server,** so MCP clients can query DataPilot.
- **A date-aware eval checker and a bigger unseen set.**
