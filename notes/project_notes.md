# Project notes

## The 3 evals (only these are shown in interviews)

| # | Eval | When | Score |
|---|---|---|---|
| 1 | Eval v1: 10 easy SQL questions | Before any fixes | **4/10 = 40%** |
| 2 | Eval v2: 20 medium/hard questions (14 SQL + 6 ETL) | After fixing B3, B4, B9 | **12/20 = 60%** |
| 3 | Eval v2 again | After Phases 2 and 3 | **__/20** (to do) |

## What we did, step by step (short)

| Step | What | Why |
|---|---|---|
| Setup | Postgres + data, switched AI to Gemini (only `utils/llm_pick.py` changed) | No paid API keys. Every agent gets its model from `pick_llm()` |
| Phase 0 | Removed crash-on-import code, duplicate messages, messy output; added "other" route, `config.py`, `main.py "question"` | App must run cleanly before we can measure it |
| Phase 1 | Built evals: v1 (10 questions) = 40%, v2 (20 harder SQL + ETL) = 60% | A real "before" number to show improvement |
| 2.4 | Strip ``` marks from generated SQL; return error text instead of `None` | 4 of 6 v1 failures were these crashes |
| 2.5 | Rewrite step only clarifies the question, never adds filters/columns | It was adding things like `payment_status = 'completed'` |
| 2.1 | Columns listed in real order in the schema text | Column names didn't line up with sample values, which confused the AI |
| 2.2 | Schema text now has foreign keys + real category values (`'cancelled'`, `'ON'`), built once (cached) | Right joins, right spelling, faster |
| 2.3 | Results go to the final-answer step with column names | Without names it called 20,000 the cancelled count |
| 2.3b | SQL prompt: return only what's asked; "which … most" uses `LIMIT 1` | It returned a top-10 list instead of one answer (3 v2 failures) |
| 2.6 | Self-correction: if the SQL errors, the AI gets the error + its SQL and retries (max 2), judged again each time | Small mistakes like `paymentsWHERE` failed the whole question. (Only database errors trigger a retry, not wrong-but-valid SQL) |
| 3.1 | Created a read-only database user `agent_ro` (SELECT only, read-only mode, 5 s query timeout) | Even if the AI judge misses a `DELETE`, the database itself refuses it |
| 3.2 | SQL agent logs in as `agent_ro` (read-only connection); stops with an error if it's not configured instead of falling back to admin | The agent actually uses the lock from 3.1; fail-safe |
| 3.3 | Code-based SQL checker (`guardrails/sql_guard.py`, sqlglot) runs before the AI judge: one SELECT only, no writes anywhere, no risky functions, only our 5 tables, adds `LIMIT 1000` | Rules that never guess, cost no API call, and block `SELECT ...; DROP ...` tricks. 3 layers now: checker → AI judge → read-only user |
| 3.4 | `tests/test_sql_guard.py`: 8 unsafe queries must be blocked, 4 safe ones must pass (`uv run pytest`) | One command proves the checker still works after any change |
| 3.5 | Safer ETL: 10 s request timeout; only public http/https URLs (redirects checked too); output only inside `data/` or `evals/v2/etl_out/` | Stops a slow API hanging the agent, downloads from `localhost`/private IPs (SSRF), and writing files anywhere on the computer |
| 3.6 | AI-written pandas code runs in a Docker sandbox (`etl-sandbox` image) instead of `exec()`: no network, 512 MB, 30 s, read-only input, only the output folder writable | Whatever the AI's code does, the laptop and other files stay safe. Tested: network blocked, memory hog killed, infinite loop stopped |
| 2.3c | ETL prompt saves `transformed_data.csv` inside the folder; tool reports failure clearly when the code errors | Files were saved with the folder's name (4 v2 failures), and failures were reported as "saved" |

## 1. Wrong answer even though the SQL was right (B9 + B16) · Phase 2 fix

- **Question:** "How many rides were cancelled?" → correct answer **1,925**, agent said **20,000** ❌
- **Why:** the curate step turned the question into a long essay (B9), and the final-answer step got the result `(1925, 20000, 9.63)` **without column names** (B16), so it picked the wrong number.
- **Fix:** clarify-only prompt instead of curate, and pass results with column names.

## 2. One question took ~4.5 minutes · Fixed before baseline

- **Why:** Gemini's default "thinking" was on for every step.
- **Fix:** `LLM_THINKING=low` in `.env`. Never change it between the baseline and final evals.
- **Later finding:** the real cause was the slow mobile network. On a better network it's ~13 sec per question.

## 3. Eval v1 (before improvements): 4/10 = 40%

**How the eval works:** 10 questions, each with a correct SQL (gold SQL) checked by me. The agent writes its own SQL, both run on the database, and the **results** are compared (not the SQL text). Same rows = PASS.
Run: `uv run python -m evals.run --name before` → saved in `evals/results/before.json`.

**Why 6 questions failed:**

| Question | What went wrong | Bug |
|---|---|---|
| q02, q04, q08, q09 | AI wrapped the SQL in ```` ```sql ```` marks, so the database rejected it. On the error the code returned `None` and the agent crashed | B4 + B3 |
| q03 (PayPal payments) | AI added `payment_status = 'completed'` on its own, so it got 2944 instead of 3215 | B9 |
| q06 (amount per method) | AI added an extra column (count) and sorting nobody asked for | B9 |

**Fixed:** stripped the ``` marks, returned the error text instead of `None`, and made the rewrite step clarify-only. After that, all 10 questions passed, so the set became **too easy** to measure further fixes. That's why eval v2 was created.

## 4. Eval v2 (harder set): 12/20 = 60%

**What's in it:** 14 SQL questions (8 medium, 6 hard: NOT EXISTS, joins, "Ontario" stored as `'ON'`, percentages) + 6 ETL tasks (2 API downloads, 4 CSV transforms).
**How it's checked:**
- **SQL:** results compared like v1, but extra columns are allowed and numbers may differ by 0.01.
- **ETL:** the output file must exist, with the right number of rows and columns.

Run: `uv run python -m evals.v2.run --name after` → saved in `evals/v2/results/`.

| Part | Score |
|---|---|
| SQL | 10/14 = 71% |
| ETL | 2/6 = 33% |
| Medium | 7/13 = 54% |
| Hard | 5/7 = 71% |
| **Total** | **12/20 = 60%** |

**Why 8 failed:**

| Question | What went wrong | Why |
|---|---|---|
| s03, s08, s14 ("which ... most?") | Returned a top-10 list instead of one answer. The right answer was first in the list | The SQL prompt says "always limit to 10 rows" |
| s04 | SQL had `paymentsWHERE` (missing space) → syntax error | Probably the model's reply came in two parts joined without a newline |
| e03, e04, e05, e06 (CSV transforms) | **The data was correct** (e.g. 1925 cancelled rides), but saved as a file named after the folder (`e05`, no `.csv`) instead of a file inside the folder | The ETL prompt says "save the data at {output_folder}", which is unclear |

## 5. Plan to improve (Phases 2 and 3)

1. **Better schema info** (column order, foreign keys, category values like `'cancelled'`, `'ON'`) → joins and exact values.
2. **Column names in results** (B16) → the final answer stops picking the wrong number.
3. **"Answer exactly what's asked" in the SQL prompt** → "which ... most" returns one row (s03, s08, s14).
4. **Self-correction:** if the SQL fails, send the error back to the AI and retry (max 2) → s04.
5. **ETL prompt:** "save a .csv file inside the folder" → e03–e06.
6. Phase 3 security (read-only user, SQL checker, sandbox).

Then run eval v2 once more: `uv run python -m evals.v2.run --name after` → fill in eval #3 at the top.

## 6. Key decisions

- **Gemini** instead of LLM: free tier
- **Flash-Lite** everywhere: 500 requests/day (Flash only allows 20)
- **Only 3 evals shown:** v1 before (40%), v2 before (60%), v2 after (final)
