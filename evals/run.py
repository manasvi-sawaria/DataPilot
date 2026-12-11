"""SQL accuracy eval: run the gold SQL and the agent's SQL on the database and compare the results."""

import argparse
import json
import time
from datetime import date, datetime
from decimal import Decimal
from pathlib import Path

import psycopg2

from config import settings

EVAL_DIR = Path(__file__).parent
RESULTS_DIR = EVAL_DIR / "results"


def load_jsonl(path):
    return [json.loads(line) for line in path.read_text(encoding="utf-8").splitlines() if line.strip()]


# ---- 1. Run a query (read-only, so the eval can never change data) ----
def run_sql(sql):
    """Returns (rows, error)."""
    conn = psycopg2.connect(**settings.db_config)
    try:
        conn.set_session(readonly=True)
        with conn.cursor() as cur:
            cur.execute(sql)
            return cur.fetchall(), None
    except Exception as e:
        return None, str(e).strip().splitlines()[0]
    finally:
        conn.close()


# ---- 2. Normalize: 1925.004 and 1925.0 should count as the same answer ----
def normalize(rows, keep_order):
    """Round numbers to 2 decimals and turn dates into text."""
    def cell(v):
        if isinstance(v, (Decimal, float)):
            return round(float(v), 2)
        if isinstance(v, (date, datetime)):
            return v.isoformat()
        return v
    out = [tuple(cell(v) for v in row) for row in rows]
    return out if keep_order else sorted(out, key=repr)


# ---- 3. Compare results, not SQL text ----
def compare(gold_sql, pred_sql):
    """Same rows = correct. Column names don't matter; row order matters only if the gold SQL has ORDER BY."""
    gold_rows, gold_err = run_sql(gold_sql)
    if gold_err:
        raise RuntimeError(f"Gold SQL is broken: {gold_err}")
    pred_rows, pred_err = run_sql(pred_sql)
    if pred_err:
        return False, f"SQL error: {pred_err}"
    keep_order = "order by" in gold_sql.lower()
    if normalize(gold_rows, keep_order) == normalize(pred_rows, keep_order):
        return True, ""
    return False, f"expected {gold_rows[:3]}, got {pred_rows[:3]}"


def ask_agent(question):
    """Run the real agent and return the SQL it generated."""
    from langchain_core.messages import HumanMessage
    from agents.data_agent import data_agent
    result = data_agent.invoke({"messages": [HumanMessage(content=question)]})
    return result.get("generated_sql", "")


# ---- 4. Loop over questions, print and save a report ----
def main():
    parser = argparse.ArgumentParser(description="SQL accuracy eval")
    parser.add_argument("--name", default="run", help="results are saved to evals/results/<name>.json")
    parser.add_argument("--limit", type=int, help="only the first N questions")
    parser.add_argument("--sleep", type=float, default=5, help="seconds between agent calls (free-tier rate limit)")
    args = parser.parse_args()

    questions = load_jsonl(EVAL_DIR / "questions.jsonl")[: args.limit]

    results = []
    for i, q in enumerate(questions):
        if i > 0:
            time.sleep(args.sleep)
        start = time.time()
        note = ""
        try:
            sql = ask_agent(q["question"])
        except Exception as e:
            sql, note = "", f"agent crashed: {e}"
        if sql:
            ok, note = compare(q["gold_sql"], sql)
        else:
            ok, note = False, note or "agent returned no SQL"
        results.append({"id": q["id"], "question": q["question"], "pass": ok, "note": note,
                        "agent_sql": sql, "gold_sql": q["gold_sql"], "seconds": round(time.time() - start, 1)})
        print(f"[{'PASS' if ok else 'FAIL'}] {q['id']} {q['question']}" + (f"\n        {note}" if note else ""),
              flush=True)

    passed = sum(r["pass"] for r in results)
    accuracy = round(100 * passed / len(results), 1)
    print(f"\n{passed}/{len(results)} correct = {accuracy}%")

    RESULTS_DIR.mkdir(exist_ok=True)
    out = RESULTS_DIR / f"{args.name}.json"
    out.write_text(json.dumps({"accuracy": accuracy, "passed": passed, "total": len(results),
                               "results": results}, indent=2), encoding="utf-8")
    print(f"Saved {out}")


if __name__ == "__main__":
    main()
