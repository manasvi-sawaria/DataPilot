"""Unseen (held-out) check: 29 new questions (22 SQL + 7 ETL) the agent was never tuned on.

It was run once, after all improvements, and the agent was not changed afterwards.
Result: evals/holdout/results/run1.json (28/29). Checking works the same as eval v2.

Run from the project root:  uv run python -m evals.holdout.run --name run2
"""

import argparse
import json
import shutil
import time
from pathlib import Path

from evals.v2.run import OUT as V2_OUT
from evals.v2.run import ROOT, ask_agent, check_etl, compare, pct

HERE = Path(__file__).parent
OUT = V2_OUT / "holdout"  # inside evals/v2/etl_out/, a folder the ETL tools are allowed to write to


def load():
    text = (HERE / "questions.jsonl").read_text(encoding="utf-8")
    text = text.replace("{ROOT}", ROOT.as_posix()).replace("{OUT}", OUT.as_posix())
    return [json.loads(line) for line in text.splitlines() if line.strip()]


def main():
    parser = argparse.ArgumentParser(description="Unseen held-out check")
    parser.add_argument("--name", default="run", help="saved to evals/holdout/results/<name>.json")
    parser.add_argument("--sleep", type=float, default=5, help="seconds between questions (free-tier rate limit)")
    args = parser.parse_args()

    shutil.rmtree(OUT, ignore_errors=True)  # fresh output folder, so old files can't make a task pass
    results = []
    for n, q in enumerate(load()):
        if n:
            time.sleep(args.sleep)
        start, sql, route = time.time(), "", ""
        try:
            result = ask_agent(q["question"])
            route = result.get("route_response", "")
            if q["kind"] == "sql":
                sql = result.get("generated_sql", "")
                ok, note = compare(q["gold_sql"], sql) if sql else (False, f"no SQL (routed to '{route}')")
            else:
                ok, note = check_etl(q, route)
        except Exception as e:
            ok, note = False, f"agent crashed: {str(e).splitlines()[0][:200]}"
        results.append({"id": q["id"], "kind": q["kind"], "level": q["level"], "question": q["question"],
                        "pass": ok, "note": note, "route": route, "agent_sql": sql,
                        "seconds": round(time.time() - start, 1)})
        print(f"[{'PASS' if ok else 'FAIL'}] {q['id']} ({q['level']}) {q['question'][:90]}"
              + (f"\n        {note}" if note else ""), flush=True)

    print("\nSQL   :", pct([r for r in results if r["kind"] == "sql"]))
    print("ETL   :", pct([r for r in results if r["kind"] == "etl"]))
    print("TOTAL :", pct(results))
    out = HERE / "results" / f"{args.name}.json"
    out.write_text(json.dumps(results, indent=2, default=str), encoding="utf-8")
    print(f"Saved {out}")


if __name__ == "__main__":
    main()
