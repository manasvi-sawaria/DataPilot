# Project notes

## 1. Wrong answer even though the SQL was right (B9 + B16) · Phase 2 fix

- **Question:** "How many rides were cancelled?" → correct answer **1,925**, agent said **20,000** ❌
- **Why:** the curate step turned the question into a long essay (B9), and the final-answer step got the result `(1925, 20000, 9.63)` **without column names** (B16), so it picked the wrong number.
- **Fix:** clarify-only prompt instead of curate, and pass results with column names.

## 2. One question took ~4.5 minutes · Fixed before baseline

- **Why:** Gemini's default "thinking" was on for every step.
- **Fix:** `LLM_THINKING=low` in `.env`. Never change it between the baseline and final evals.
- **Later finding:** the real cause was the slow mobile network. On a better network it's ~13 sec per question.

## 3. Baseline eval (before improvements): 4/10 = 40%

**How the eval works:** 10 questions, each with a correct SQL (gold SQL) checked by me. The agent writes its own SQL, both run on the database, and the **results** are compared (not the SQL text). Same rows = PASS.
Run: `uv run python -m evals.run --name before` → saved in `evals/results/before.json`. Avg ~13 sec per question.

**Why 6 questions failed:**

| Question | What went wrong | Bug |
|---|---|---|
| q02, q04, q08, q09 | AI wrapped the SQL in ```` ```sql ```` marks, so the database rejected it. On the error the code returned `None` and the agent crashed | B4 + B3 |
| q03 (PayPal payments) | AI added `payment_status = 'completed'` on its own, so it got 2944 instead of 3215 | B9 |
| q06 (amount per method) | AI added an extra column (count) and sorting nobody asked for | B9 |

**In one line:** 4 failures came from code fences, 2 came from the question-rewrite step adding things. The SQL logic itself was mostly fine.

## 4. Plan to improve (in this order)

1. **Remove ``` marks from the SQL** (B4) and **return the error message instead of `None`** (B3) → should fix the 4 crashes.
2. **Fix the question-rewrite step** (B9): only make the question clearer, never add filters or extra columns → should fix q03 and q06.
3. **Better schema info** (B2 + foreign keys + category values like `'cancelled'`, `'ON'`) → helps with joins and exact values.
4. **Column names in results** (B16) → the final answer stops picking the wrong number.
5. **Self-correction:** if the SQL fails, send the error back to the AI and let it try again (max 2 times).

After Phase 3, run `uv run python -m evals.run --name after` and write the new score here: **after = __/10**.

## 5. Key decisions

- **Gemini** instead of LLM: free tier
- **Flash-Lite** everywhere: 500 requests/day (Flash only allows 20)
- **30/30/20 eval set, 2 full runs:** fits the daily quota
