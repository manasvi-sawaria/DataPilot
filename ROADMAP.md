# AI Data Agent: Roadmap

> Open in VS Code and press **Ctrl + Shift + V** for the preview. Do the steps in order. Tick `[x]` when done.

---

## ✅ Progress

- [x] Setup: Postgres, data, Gemini (`utils/llm_pick.py`)
- [x] Phase 0: crash/output bugs fixed, `main.py "question"` works, `LLM_THINKING=low`
- [x] Phase 1: eval v1 (10 questions) = 40% → eval v2 (20 harder SQL + ETL questions) = 60%. See `notes/project_notes.md`
- [ ] Phase 2: accuracy fixes (2.4 and 2.5 already done)
- [ ] Phase 3: security (read-only DB user, SQL checker, sandbox), then the **final eval v2 run**
- [ ] Phase 4: tracing (LangSmith)
- [ ] Phase 5: API + UI + Docker
- [ ] Phase 6: human-in-the-loop
- [ ] Phase 7: MCP (optional)
- [ ] Phase 8: README

---

## How to work (read once)

**1. New chat for every phase** in VS Code AI. Model: **Sonnet** (Opus for Phase 2 if you have it, Haiku for Phases 4 and 8).

**2. Paste this first in every new chat:**
> Read ROADMAP.md. I'm doing Phase N, step N.X. Rules: make only the change for this step. Before running any command, installing a package, or editing a file not named in the step, ask me first and wait for my yes. Don't call Gemini or run the agent yourself; give me the command and I'll run it. Don't commit. Explain briefly what you changed and why.

**3. Then do the steps one by one:** paste "Ask AI" → read the change (`git diff`) → run "Check".

**4. After each phase:**
```powershell
git add -A
git commit -m "Phase N: ..."
git push
```

**5. Network:** anything that calls Gemini needs a good connection (the mobile hotspot was very slow). If one question takes more than a minute, switch network.

**6. Teammate:** only one person works at a time. `git pull` before starting, push when you stop. Never commit `.env`.

---

## Phase 1: Small eval (10 questions) · ~30 min

**Why:** to show a real "before → after" on resume. 10 questions, run once now and once after Phase 3. That's ~80 Gemini calls in total.
**Rule:** whatever number comes out is the number you report. If you skip this phase, don't put any accuracy number on your resume.

**1.1** Ask AI:
> Create evals/questions.jsonl with 10 questions about my rides database (see feed_db.py for tables), each with a gold_sql that answers it. Mix: 3 simple counts, 3 group-by, 2 joins, 2 date filters. Only questions with one definite answer.

✔ Check: open the file. Run 3 of the gold SQLs in pgAdmin. The results should make sense.

**1.2** Ask AI:
> Create evals/run.py: for each question, run my agent, then run the gold SQL and the agent's SQL on the database and compare the results (round numbers to 2 decimals, ignore column names and row order). Print pass/fail per question and the total %. Save results to evals/results/<name>.json. Add --name and --limit options and wait 5 seconds between questions.

✔ Check: `uv run python -m evals.run --limit 2 --name test` prints 2 pass/fail lines.

**1.3** First run (on a good network):
```powershell
uv run python -m evals.run --name before
```
✔ Check: `evals/results/before.json` exists. Write the % in `notes/project_notes.md`.

---

## Phase 2: Accuracy fixes · Opus/Sonnet · ~1.5 h

**Why:** the agent answered "20,000 cancelled rides" when the SQL returned 1,925. These fixes target the reasons it gets things wrong.

**2.1 Column order (B2)** Ask AI:
> In utils/database.py schema_details, list columns with ORDER BY ordinal_position and only for the given schema.

✔ Check: ask AI for a one-line command that prints the schema. Column names should line up with the sample row values.

**2.2 Foreign keys + category values** Ask AI:
> Add foreign keys (e.g. rides.rider_id → users.user_id) and, for text columns with 20 or fewer distinct values, the list of values, to the schema text. Cache the schema text once instead of rebuilding it per question.

✔ Check: the printed schema shows FK lines and values like `status: completed, cancelled, ...`.

**2.3 Results with column names (B16)** Ask AI:
> Pass the query results to the final-answer step with column names (list of dicts), not bare tuples.

✔ Check: `uv run python main.py "How many rides were cancelled?"` → says **1,925**.

**2.3b Answer exactly what's asked** Ask AI:
> In the SQL generation prompt in agents/sql_analyst.py, replace "always limit to 10 rows" with: return only the columns and rows the question asks for; for "which/what is the most/highest/top" questions return one row (LIMIT 1); use LIMIT 10 only for open lists.

✔ Check: `uv run python main.py "Which city has the most riders?" -v`. The SQL has `LIMIT 1` and the answer is **Montreal**.

**2.3c ETL saves inside the folder** Ask AI:
> In agents/etl_analyst.py transform_load_tool, change the pandas prompt so the code saves a file with the right extension (e.g. transformed_data.csv) inside output_folder, creating the folder if needed, never a file named after the folder.

✔ Check: `uv run python main.py "Transform data/rides.csv: keep only the cancelled rides and save it as csv to data/transform"`. `data/transform` has a `.csv` file with 1925 rows.

**2.4 Clean SQL (B4)** ✅ done. Ask AI:
> Strip ``` code fences from the generated SQL before it's judged and executed.

✔ Check: `uv run python main.py "Average fare by rider city" -v`. The SQL in the log has no ``` marks.

**2.5 Replace the curate step (B9)** ✅ done. Ask AI:
> Replace curate_ques's prompt with one that only rewrites the question to be explicit, keeps its meaning, adds no new metrics and returns one sentence.

✔ Check: with `-v`, the "Curated question" log is one short sentence, not an essay.

**2.6 Self-correction loop (B3)** Ask AI:
> Make execute_sql return ok/rows/error instead of None. If it fails, go back to generate_sql with the previous SQL and the error, max 2 retries, and run the safety judge again on every retry.

✔ Check: `uv run python main.py "Average fare per vehicle colour" -v`. If the first SQL fails, the log shows a retry. It never retries more than 2 times.

---

## Phase 3: Security + second eval run · Sonnet · ~1.5 h

**Why:** an AI that writes SQL can be tricked into deleting data, and the ETL agent runs AI-written Python with `exec()`. We add layers so one mistake can't cause damage.

**3.1 Read-only DB user (you do this, no AI).** In pgAdmin → Query Tool:
```sql
CREATE ROLE agent_ro LOGIN PASSWORD 'pick-a-password';
GRANT CONNECT ON DATABASE postgres TO agent_ro;
GRANT USAGE ON SCHEMA public TO agent_ro;
GRANT SELECT ON ALL TABLES IN SCHEMA public TO agent_ro;
ALTER ROLE agent_ro SET default_transaction_read_only = on;
ALTER ROLE agent_ro SET statement_timeout = '5s';
```
Add to `.env`: `AGENT_DB_USER=agent_ro` and `AGENT_DB_PASSWORD=pick-a-password`

**3.2** Ask AI:
> Make the agent connect with AGENT_DB_USER/AGENT_DB_PASSWORD from config.py (feed_db.py keeps the admin user). Remove connection.commit() from execute_sql and cap results with fetchmany(1000).

✔ Check: `uv run python main.py "delete all cancelled rides"` is refused, and in pgAdmin `SELECT COUNT(*) FROM rides;` is still **20000**.

**3.3 SQL checker** Ask AI:
> Create guardrails/sql_guard.py using sqlglot: allow exactly one SELECT statement, no INSERT/UPDATE/DELETE anywhere (including inside WITH), block pg_sleep, pg_read_file, set_config, dblink, lo_import, lo_export, allow only my 5 tables, and add LIMIT 1000 if missing. Run it before the LLM judge.

✔ Check: ask AI for a command that runs `check("SELECT 1; DROP TABLE users")`. It should be blocked.

**3.4 Tests** Ask AI:
> Add tests/test_sql_guard.py with pytest: 8 unsafe queries that must be blocked and 4 safe ones that must pass.

✔ Check: `uv run pytest` shows all passed.

**3.5 Safer ETL** Ask AI:
> In utils/etl_tools.py: add a 10s timeout to requests.get, reject URLs that point to localhost or private IPs, and make sure output files stay inside the data/ folder.

✔ Check: `uv run python main.py "download http://localhost:5432 and save as csv"` is rejected.

**3.6 Sandbox (needs Docker Desktop)** Ask AI:
> Replace exec() in ETLTools.execute_code with running the code in a Docker container: no network, 512 MB memory, 30-second timeout, only the input file and the data/transform folder mounted.

✔ Check: ask for a transform (e.g. "filter data/extract/extracted_data.csv to the first 5 rows and save to data/transform"). The file appears in `data/transform`.

**3.7 Final eval run (eval v2 again)** on a good network:
```powershell
uv run python -m evals.v2.run --name after
```
✔ Check: `evals/v2/results/after.json` exists. Fill in eval #3 in the table at the top of `notes/project_notes.md`. **No more eval runs after this one.**

---

## Phase 4: Tracing · Haiku · ~20 min

**Why:** to see every step, prompt, time and token count for each question. This is how real teams debug AI apps.

**4.1 (you do this)** Sign up at smith.langchain.com, create an API key, and add to `.env`:
```
LANGSMITH_TRACING=true
LANGSMITH_API_KEY=your-key
LANGSMITH_PROJECT=ai-data-agent
```
✔ Check: ask one question, then open the LangSmith project. You should see a trace with every step. **Take a screenshot.**

**4.2** Ask AI:
> Log total tokens and total time per question (from usage_metadata) as one line at the end of each run, and return them with the answer.

✔ Check: `main.py` prints a line with tokens and seconds.

---

## Phase 5: API + UI + Docker · Sonnet · ~2 h

**Why:** so others can use it from a browser instead of the terminal, and anyone can start it with one command.

**5.1** Ask AI:
> Create api/main.py with FastAPI: POST /query {question} returns {answer, sql, rows, metrics}, and GET /health. Build the graph once at startup. Tell me which packages to add with uv.

✔ Check: `uv run uvicorn api.main:app --reload`, then open http://localhost:8000/docs and try /query.

**5.2** Ask AI:
> Create ui/app.py with Streamlit: a chat box that calls the API and shows the answer, the SQL in an expander, and the result table.

✔ Check: `uv run streamlit run ui/app.py` → ask a question in the browser.

**5.3** Ask AI:
> Create a Dockerfile and docker-compose.yml with postgres, a seed step (feed_db.py + agent_ro), the API and the UI, plus .dockerignore (exclude .env).

✔ Check: `docker compose up --build` → open http://localhost:8501 and ask a question.

**5.4 (optional)** Ask AI for step-by-step instructions to deploy on Render with a free Neon Postgres.

---

## Phase 6: Human-in-the-loop · Sonnet · ~1.5 h

**Why:** risky queries (reading personal data like emails/phones) should wait for a human's OK before they run. HITL doesn't change accuracy, it only pauses.

**6.1** Ask AI:
> Add a rule-based risk check before execute_sql: risky if the SQL uses users.email or users.phone. Use LangGraph interrupt() with a MemorySaver checkpointer to pause risky queries. Add an env flag HITL_ENABLED (always off in evals/run.py).

**6.2** Ask AI:
> In the API and Streamlit UI, when a query is paused, show the SQL and the reason with Approve and Reject buttons, and resume the graph with the choice.

✔ Check: in the UI, "Show email and phone of 5 users" pauses. Reject → nothing runs. Approve → results show. "How many rides were cancelled?" runs without pausing.

---

## Phase 7: MCP (optional) · Sonnet · ~45 min

**Why:** lets apps like MCP clients use your agent as a tool, through the same safety checks.

**7.1** Ask AI:
> Create mcp_server/server.py with FastMCP exposing ask_data_agent(question) and list_tables(). Tell me the package to add and how to test it with the MCP Inspector.

✔ Check: the MCP Inspector opens, and `list_tables` returns 5 tables.

---

## Phase 8: README · Haiku · ~30 min

**8.1** Ask AI:
> Rewrite README.md in simple words: what the project does, architecture diagram (mermaid), what I added on top of the tutorial (bug fixes, accuracy fixes, self-correction, security layers, sandbox, tracing, API/UI/Docker, HITL), how to run it, and the 3 eval results: evals/results/before.json (v1, 10 questions), evals/v2/results/before.json and evals/v2/results/after.json (v2, 20 questions). Use only numbers that are in those files.

✔ Check: read the preview. Every number in it must come from your results files.

**8.2 (you do this):** add the LangSmith screenshot, then make the GitHub repo Public.

---

## Resume lines

- Built a multi-agent LangGraph app (router → SQL / ETL agents) that answers English questions over a PostgreSQL database.
- Fixed bugs in the base project (wrong schema context, results without column names, duplicated state) and added a self-correcting SQL retry loop.
- Added layered safety: read-only database user, sqlglot SQL checks, an LLM judge, and a Docker sandbox for AI-written code.
- Shipped it with FastAPI, Streamlit, Docker, LangSmith tracing and human approval for risky queries.
- Built an eval harness (result-based SQL checks + ETL output-file checks). Accuracy on a 20-question SQL + ETL set: **60% → __%** (fill in from the final run).
