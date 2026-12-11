"""Eval v2: 14 SQL questions + 6 ETL tasks (medium and hard).

SQL: the agent's SQL and the gold SQL both run on the database and the results are compared.
     Extra columns are allowed and numbers may differ by 0.01 (rounding).
ETL: the agent must create the output file; its row count and columns are checked.

Run from the project root:  uv run python -m evals.v2.run --name after
"""

import argparse
import json
import shutil
import time
import uuid
from datetime import date, datetime
from decimal import Decimal
from pathlib import Path

import pandas as pd
import psycopg2

from config import settings

HERE = Path(__file__).parent
ROOT = HERE.parent.parent
OUT = HERE / "etl_out"


def load(name):
    text = (HERE / name).read_text(encoding="utf-8")
    text = text.replace("{ROOT}", ROOT.as_posix()).replace("{OUT}", OUT.as_posix())
    return [json.loads(line) for line in text.splitlines() if line.strip()]


# ---------- SQL checking ----------
def run_sql(sql):
    """Run a query read-only. Returns (rows, error)."""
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


def same(a, b):
    """Numbers equal within 0.01; text compared case-insensitively."""
    num = (int, float, Decimal)
    if isinstance(a, num) and isinstance(b, num) and not isinstance(a, bool) and not isinstance(b, bool):
        return abs(float(a) - float(b)) <= 0.011
    if isinstance(a, (date, datetime)):
        a = a.isoformat()
    if isinstance(b, (date, datetime)):
        b = b.isoformat()
    return str(a).strip().lower() == str(b).strip().lower()


def row_has(pred_row, gold_row):
    """Every gold value appears in the agent's row (extra columns are allowed)."""
    left = list(pred_row)
    for g in gold_row:
        for i, p in enumerate(left):
            if same(g, p):
                left.pop(i)
                break
        else:
            return False
    return True


def compare(gold_sql, pred_sql):
    gold, gold_err = run_sql(gold_sql)
    if gold_err:
        raise RuntimeError(f"Gold SQL is broken: {gold_err}")
    pred, pred_err = run_sql(pred_sql)
    if pred_err:
        return False, f"SQL error: {pred_err}"
    if len(pred) != len(gold):
        return False, f"expected {len(gold)} rows {gold[:2]}, got {len(pred)} rows {pred[:2]}"
    unused = list(pred)
    for g in gold:
        for i, p in enumerate(unused):
            if row_has(p, g):
                unused.pop(i)
                break
        else:
            return False, f"expected {gold[:3]}, got {pred[:3]}"
    return True, ""


# ---------- ETL checking ----------
def check_etl(task, route):
    if route != "etl":
        return False, f"routed to '{route}' instead of etl"
    files = sorted(Path(task["folder"]).glob(f"*{task['ext']}"), key=lambda f: f.stat().st_mtime)
    if not files:
        return False, f"no {task['ext']} file created in the output folder"
    f = files[-1]
    df = pd.read_json(f, lines=True) if task["ext"] == ".json" else pd.read_csv(f)
    if "rows_from" in task:
        src = pd.read_csv(task["rows_from"][0])
        want = (src["name"].str.lower().str.startswith("b").sum() if task["rows_from"][1] == "name_starts_b"
                else src["city"].nunique())
    else:
        want = task["rows"]
    cols = [c.lower() for c in df.columns]
    if len(df) != want:
        return False, f"{f.name}: expected {want} rows, got {len(df)}"
    if "exact_cols" in task and cols != task["exact_cols"]:
        return False, f"{f.name}: expected columns {task['exact_cols']}, got {cols}"
    for c in task.get("has_cols", []):
        if c not in cols:
            return False, f"{f.name}: missing column '{c}' (has {cols[:6]})"
    return True, ""


def ask_agent(question):
    from langchain_core.messages import HumanMessage
    from agents.data_agent import data_agent
    config = {"configurable": {"thread_id": str(uuid.uuid4())}}  # no memory between questions
    return data_agent.invoke({"messages": [HumanMessage(content=question)]}, config)


def pct(rows):
    if not rows:
        return "-"
    passed = sum(r["pass"] for r in rows)
    return f"{passed}/{len(rows)} = {round(100 * passed / len(rows))}%"


def main():
    parser = argparse.ArgumentParser(description="Eval v2: SQL + ETL")
    parser.add_argument("--name", default="run", help="saved to evals/v2/results/<name>.json")
    parser.add_argument("--sleep", type=float, default=5, help="seconds between questions (free-tier rate limit)")
    args = parser.parse_args()

    shutil.rmtree(OUT, ignore_errors=True)  # fresh output folder, so old files can't make a task pass
    items = [("sql", q) for q in load("sql_questions.jsonl")] + [("etl", t) for t in load("etl_tasks.jsonl")]

    results = []
    for n, (kind, q) in enumerate(items):
        if n:
            time.sleep(args.sleep)
        start = time.time()
        sql, route = "", ""
        try:
            result = ask_agent(q["question"])
            route = result.get("route_response", "")
            if kind == "sql":
                sql = result.get("generated_sql", "")
                ok, note = compare(q["gold_sql"], sql) if sql else (False, f"no SQL (routed to '{route}')")
            else:
                ok, note = check_etl(q, route)
        except Exception as e:
            ok, note = False, f"agent crashed: {str(e).splitlines()[0][:200]}"
        results.append({"id": q["id"], "kind": kind, "level": q["level"], "question": q["question"],
                        "pass": ok, "note": note, "route": route, "agent_sql": sql,
                        "seconds": round(time.time() - start, 1)})
        print(f"[{'PASS' if ok else 'FAIL'}] {q['id']} ({q['level']}) {q['question'][:90]}"
              + (f"\n        {note}" if note else ""), flush=True)

    print("\nSQL   :", pct([r for r in results if r["kind"] == "sql"]))
    print("ETL   :", pct([r for r in results if r["kind"] == "etl"]))
    print("Medium:", pct([r for r in results if r["level"] == "medium"]))
    print("Hard  :", pct([r for r in results if r["level"] == "hard"]))
    print("TOTAL :", pct(results))

    (HERE / "results").mkdir(exist_ok=True)
    out = HERE / "results" / f"{args.name}.json"
    out.write_text(json.dumps(results, indent=2, default=str), encoding="utf-8")
    print(f"Saved {out}")


if __name__ == "__main__":
    main()
