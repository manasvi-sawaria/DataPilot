# Project notes

## The 3 evals

| # | Eval | When | Score |
|---|---|---|---|
| 1 | Eval set: 20 medium/hard questions (14 SQL + 6 ETL) | Before the main fixes | **12/20 = 60%** |
| 2 | Same eval set again | After Phases 2 and 3 | **20/20 = 100%** (SQL 14/14, ETL 6/6) |
| 3 | **Unseen set:** 29 new questions (22 SQL + 7 ETL), never used for tuning | After everything, run once, no changes afterwards | **28/29 = 97%** (SQL 21/22, ETL 7/7) |

**Why the unseen set matters:** the fixes were made after seeing which eval-set questions failed, so 100% on that set alone could be overfitting. The unseen set shows the fixes are general: 97% on questions the agent was never tuned on.

**The one unseen miss (h02):** "In 2025, which month had the most completed rides?" The agent answered `2025-08` (August), which is **correct**, but the checker expected `8` and only accepts an exact match. So it's a **checker limitation, not an agent mistake**. It was not fixed: changing the checker after seeing results would make the score less honest. Possible fix: normalize dates and months before comparing.

**Why 29, not 30:** the 30th task (x09) never ran because the free Gemini quota ran out for the day, so it was left out rather than guessed.

## What we did, step by step (short)

| Step | What | Why |
|---|---|---|
| Setup | Postgres + data, switched AI to Gemini (only `utils/llm_pick.py` changed) | No paid API keys. Every agent gets its model from `pick_llm()` |
| Phase 0 | Removed crash-on-import code, duplicate messages, messy output; added "other" route, `config.py`, `main.py "question"` | App must run cleanly before we can measure it |
| Phase 1 | Built the eval harness: result-based SQL checks + ETL output-file checks. First score 60% | A real "before" number to show improvement |
| 2.4 | Strip ``` marks from generated SQL; return error text instead of `None` | The agent crashed when the AI wrapped SQL in ``` marks |
| 2.5 | Rewrite step only clarifies the question, never adds filters/columns | It was adding things like `payment_status = 'completed'` |
| 2.1 | Columns listed in real order in the schema text | Column names didn't line up with sample values, which confused the AI |
| 2.2 | Schema text now has foreign keys + real category values (`'cancelled'`, `'ON'`), built once (cached) | Right joins, right spelling, faster |
| 2.3 | Results go to the final-answer step with column names | Without names it called 20,000 the cancelled count |
| 2.3b | SQL prompt: return only what's asked; "which … most" uses `LIMIT 1` | It returned a top-10 list instead of one answer (3 failures) |
| 2.3c | ETL prompt saves `transformed_data.csv` inside the folder; tool reports failure clearly when the code errors | Files were saved with the folder's name (4 failures), and failures were reported as "saved" |
| 2.6 | Self-correction: if the SQL errors, the AI gets the error + its SQL and retries (max 2), judged again each time | Small mistakes like `paymentsWHERE` failed the whole question. (Only database errors trigger a retry, not wrong-but-valid SQL) |
| 3.1 | Created a read-only database user `agent_ro` (SELECT only, read-only mode, 5 s query timeout) | Even if the AI judge misses a `DELETE`, the database itself refuses it |
| 3.2 | SQL agent logs in as `agent_ro` (read-only connection); stops with an error if it's not configured instead of falling back to admin | The agent actually uses the lock from 3.1; fail-safe |
| 3.3 | Code-based SQL checker (`guardrails/sql_guard.py`, sqlglot) runs before the AI judge: one SELECT only, no writes anywhere, no risky functions, only our 5 tables, adds `LIMIT 1000` | Rules that never guess, cost no API call, and block `SELECT ...; DROP ...` tricks. 3 layers now: checker → AI judge → read-only user |
| 3.4 | `tests/test_sql_guard.py`: 8 unsafe queries must be blocked, 4 safe ones must pass (`uv run pytest`) | One command proves the checker still works after any change |
| 3.5 | Safer ETL: 10 s request timeout; only public http/https URLs (redirects checked too); output only inside `data/` or `evals/v2/etl_out/` | Stops a slow API hanging the agent, downloads from `localhost`/private IPs (SSRF), and writing files anywhere on the computer |
| 3.6 | AI-written pandas code runs in a Docker sandbox (`etl-sandbox` image) instead of `exec()`: no network, 512 MB, 30 s, read-only input, only the output folder writable | Whatever the AI's code does, the laptop and other files stay safe. Tested: network blocked, memory hog killed, infinite loop stopped |
| 3.7 | Final eval run (100%), then the unseen set (97%) | Measure the improvement, then check it generalizes |
| Memory | Short-term memory: LangGraph `MemorySaver` checkpointer + one `thread_id` per conversation (`main.py --chat`); router and clarify step read the last 6 messages | Follow-ups work: "How many rides were cancelled?" → 1925, "And how many were completed?" → 16073. Single questions and evals get a fresh thread, so scores aren't affected. (ETL follow-ups not supported yet) |
| 5.1–5.2 | FastAPI backend (`api/main.py`: `POST /query`, `GET /health`, CORS only for the UI) + React chat UI (`frontend/`, Vite): answer, collapsible SQL, result table, one `thread_id` per browser tab | Use it from a browser; any app can call the API, the UI is just one client. Limits: memory lives in the API process (lost on restart), one slow question ties up a worker |
| Download | ETL files can be downloaded from the website: the agent returns the saved file's path, `GET /files?path=...` sends it as a download, and the UI shows a "Download" button | Website users can't see the server's folders, so the API hands them the file. Only csv/json/parquet inside `data/` are allowed, so tricks like `../.env` (path traversal) can't reach the API keys. Tested: `../.env`, `data/../.env`, absolute paths all blocked |
| 4.1 | LangSmith tracing (only `.env` settings, no code) | See every step, its time and tokens. Example: ~15 s per question, and `generate_sql` is the slowest step (~4.8 s, ~3.2K tokens, because the schema text is large) |
| UI + order | (Friend's branch, merged) Minimal React UI, answer markdown rendered without raw HTML, scroll fix. SQL prompt: always ORDER BY for multi-row results, and the answer keeps the table's order | Text and table showed the same numbers in different orders. Now the database decides the order and the LLM only copies it. Added after the evals, so 60/100/97 were measured on the earlier prompt |
| Deploy 1 | Code for a live demo: `ETL_ENABLED`, `ACCESS_CODE`, `BLOCK_PII`, `DB_SSLMODE`, FastAPI serves the React build, root `Dockerfile` (uv 0.9.18 pinned, 1 worker, non-root) | Same code locally and live, only settings differ (feature flags). ETL also turns off by itself if Docker is missing, and never falls back to `exec()`. Downloads are off without ETL, otherwise the raw `users.csv` could leak emails |
| Deploy 2 | Neon Postgres (Singapore): tables loaded with `feed_db.py`, `agent_ro` created (read-only, 5 s timeout), connection pooling off | The live server can't reach the laptop's database. Pooling off so the read-only session settings always apply |
| Deploy 3 | Render web service (Docker, free, Singapore), env vars for Neon, `agent_ro`, Gemini key, access code, `BLOCK_PII=true`, `ETL_ENABLED=false` | Push to `main` redeploys automatically. Checked from outside: `/health` ok, ETL off, code required, `/query` without code → 401. Live tests: cancelled → 1,925; follow-up "and completed?" → 16,073 (memory works); emails → blocked; ETL → "ETL is disabled". Issues fixed on the way: invalid Gemini key; `LLM_MODEL_MEDIUM`/`LLM_MODEL_HIGH` had to be set to Flash-Lite (defaults are Flash, ~20 requests/day); `AGENT_DB_PASSWORD` didn't match Neon (found via Render logs: "password authentication failed") |

## 1. Wrong answer even though the SQL was right (B9 + B16) · Phase 2 fix

- **Question:** "How many rides were cancelled?" → correct answer **1,925**, agent said **20,000** ❌
- **Why:** the curate step turned the question into a long essay (B9), and the final-answer step got the result `(1925, 20000, 9.63)` **without column names** (B16), so it picked the wrong number.
- **Fix:** clarify-only prompt instead of curate, and pass results with column names.

## 2. One question took ~4.5 minutes · Fixed before the first eval

- **Why:** Gemini's default "thinking" was on for every step.
- **Fix:** `LLM_THINKING=low` in `.env`. Kept the same for every eval run.
- **Later finding:** the real cause was the slow mobile network. On a better network it's ~13 sec per question.

## 3. Eval set (before the main fixes): 12/20 = 60%

**What's in it:** 14 SQL questions (8 medium, 6 hard: NOT EXISTS, joins, "Ontario" stored as `'ON'`, percentages) + 6 ETL tasks (2 API downloads, 4 CSV transforms).
**How it's checked:**
- **SQL:** the agent's SQL and a correct "gold" SQL both run on the database and the **results** are compared (not the SQL text). Extra columns are allowed and numbers may differ by 0.01.
- **ETL:** the output file must exist, with the right number of rows and columns.

Run: `uv run python -m evals.v2.run --name <name>` → saved in `evals/v2/results/` (`before.json` = 60%, `after.json` = 100%).

| Part | Before | After |
|---|---|---|
| SQL | 10/14 = 71% | 14/14 |
| ETL | 2/6 = 33% | 6/6 |
| **Total** | **12/20 = 60%** | **20/20 = 100%** |

**Why 8 failed before:**

| Question | What went wrong | Why | Fixed by |
|---|---|---|---|
| s03, s08, s14 ("which ... most?") | Returned a top-10 list instead of one answer. The right answer was first in the list | The SQL prompt said "always limit to 10 rows" | 2.3b |
| s04 | SQL had `paymentsWHERE` (missing space) → syntax error | Probably the model's reply came in two parts joined without a newline | 2.6 |
| e03, e04, e05, e06 (CSV transforms) | **The data was correct** (e.g. 1925 cancelled rides), but saved as a file named after the folder (`e05`, no `.csv`) | The ETL prompt said "save the data at {output_folder}", which is unclear | 2.3c |

## 4. Unseen set: 28/29 = 97%

29 new questions written after all fixes (22 SQL: joins, NOT EXISTS, weekends, HAVING, percentages; 7 ETL: 3 new API endpoints, 4 sandbox transforms). Gold answers checked on the database; questions with ties were left out.
Saved in `evals/holdout/` (`questions.jsonl`, `results/run1.json`). Run: `uv run python -m evals.holdout.run --name <name>`.

## 5. Future improvement: human-in-the-loop (HITL)

**Not built, on purpose.** The agent already has 3 security layers (SQL checker → AI judge → read-only DB user) plus the Docker sandbox and download checks. HITL was designed but left for later.

**The problem it would solve:** the 3 layers only stop *changing* data, not *reading* it. Someone on the website could ask "show the email and phone of all users" and get 10,000 people's personal data (PII). Read-only access doesn't stop that leak.

**Key design insight:** if the same user who asks is also the one who clicks "Approve", HITL protects nothing for PII. The requester would approve their own request. So **who approves** depends on **what the risk is**:

| | **Option A: Admin approval** | **Option B: User confirmation** |
|---|---|---|
| When it pauses | SQL reads personal data (`users.email`, `users.phone`, or `SELECT *` on users) | An ETL step would overwrite an existing file |
| Who approves | An **admin** (a different person), on an admin page, with an admin token from `.env` | The **same user**: "`transformed_data.csv` will be overwritten. Continue?" |
| Protects against | A **wrong user** (data leak, misuse) | The **AI's own mistake** (misunderstanding and deleting the wrong file) |
| Why the approver makes sense | The requester can't be trusted to judge their own request | The user knows what they meant, so they're the right judge |
| User sees | "Waiting for admin approval…" | Yes / No buttons |
| Time to build | ~1 hr | ~40 min |

**How it would be built (both options):**
1. A **rule-based check** (code, not AI) before `execute_sql` / before saving the file decides if the step is risky.
2. If risky, the graph pauses with LangGraph **`interrupt()`**. The `MemorySaver` checkpointer already exists, so the paused state is kept per `thread_id`.
3. Resume with **`Command(resume=True/False)`**: approve runs the step, reject cancels it.
4. API: `/query` returns `{"needs_approval": true, "sql": ..., "reason": ...}` when paused, plus `POST /approve {thread_id, approved}`. For option A, `/approve` also needs the admin token and there's an admin page listing pending requests.
5. A `HITL_ENABLED` flag, always off in the eval scripts (an eval can't click "Approve").

**Pros:**
- Stops PII leaks that read-only access can't (A)
- Catches the AI's misunderstandings before damage (B)
- Shows control over risky AI actions, which real companies require

**Cons:**
- Slower: someone has to be around to approve
- Option A needs an admin role, a pending-request list, and the memory must survive server restarts (today it's in RAM)
- Too many approval requests and people click "Approve" without reading ("approval fatigue")
- Doesn't change accuracy, only safety

**Simpler alternative for PII:** mask or block the `email`/`phone` columns in the SQL checker (e.g. show `a***@example.com`). No approval needed, but no flexibility for genuine admin use.

**Interview answer:** "I designed HITL with LangGraph `interrupt()`. Then I realised that if the requester approves their own request, it protects nothing for personal data. So PII queries need an admin's approval, while self-confirmation only makes sense for catching the AI's own mistakes, like overwriting a file. I left it as the next step because the other security layers were already in place."

## 6. Other future improvements

- **Checker:** normalize dates and months before comparing (the one unseen miss, `2025-08` vs `8`)
- **ETL follow-ups:** "now save that as json" (the ETL agent only sees the latest message today)
- **Persistent memory:** store conversations in Postgres instead of RAM, so they survive restarts
- **Full deploy with ETL:** a VM (e.g. Oracle Cloud free) where Docker can run, so the sandbox works online too
- **Persistent memory in Neon** (LangGraph Postgres checkpointer), so a conversation survives Render's sleep and restarts
- **Bigger unseen test set** (50+ questions) for a more reliable score
- **MCP server** (FastMCP, ~30 lines): expose the agent as a tool so AI apps like MCP clients or Cursor can ask the database questions. Skipped because the FastAPI API already exposes the agent, and a demo needs an MCP client set up. Same PII concern as HITL applies.
  - Interview answer: "The agent is already exposed through FastAPI. The next step is an MCP server, so AI clients like MCP clients can use it as a tool."

## 7. Key decisions

- **Gemini** instead of LLM: free tier
- **Flash-Lite** everywhere: 500 requests/day (Flash only allows 20)
- **3 evals shown:** 60% before → 100% after → 97% on unseen questions
- **No changes after the unseen run**, so it stays a fair test
- **React + FastAPI for the UI** (instead of Streamlit): more work, but a real API that other apps can use, and a proper full-stack setup.
- **Deployed on Render + Neon, SQL-only:**
  - **Render** over Hugging Face: deploys on every `git push`, fewer steps. Measured memory ~200 MB with the agent loaded, so the 512 MB free plan fits. Downside: sleeps after 15 min, first request ~1 min (UI says "Waking up the server"). No keep-alive ping tricks.
  - **Neon** over Supabase/Render Postgres: wakes by itself in ~1 s, never pauses or expires, no card.
  - **ETL off live:** Render can't run Docker inside its container, so the sandbox can't run. Turned ETL off instead of bringing back `exec()`. Cut the feature, not the safety.
  - **Access code + PII block:** strangers can't use up the Gemini quota, and emails/phones can't be read.
  - **Short-term memory** works live, but is lost when the server sleeps or restarts.
  - Interview answer: "It's live on Render with Neon Postgres, SQL-only. ETL runs AI-written code, so it only runs in a Docker sandbox; Render can't run Docker inside a container, so a feature flag turns ETL off there, and it never falls back to exec(). The full version runs locally, shown in the demo video."
