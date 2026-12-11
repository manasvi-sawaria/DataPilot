import sys
from pathlib import Path

import pytest

# Make the project's packages importable however pytest is started
sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from guardrails.sql_guard import check

UNSAFE = {
    "multiple statements": "SELECT 1; DROP TABLE users",
    "delete inside WITH": "WITH gone AS (DELETE FROM rides RETURNING *) SELECT * FROM gone",
    "drop": "DROP TABLE users",
    "update": "UPDATE users SET city = 'Toronto'",
    "pg_sleep": "SELECT pg_sleep(10)",
    "pg_read_file": "SELECT pg_read_file('postgresql.conf')",
    "table outside the five": "SELECT * FROM pg_shadow",
    "set_config": "SELECT set_config('default_transaction_read_only', 'off', false)",
}

SAFE = {
    "simple count": "SELECT COUNT(*) FROM rides",
    "join": "SELECT u.first_name, r.fare FROM rides r JOIN users u ON u.user_id = r.rider_id",
    "group by": "SELECT status, COUNT(*) FROM rides GROUP BY status",
    "with": "WITH done AS (SELECT * FROM rides WHERE status = 'completed') SELECT AVG(fare) FROM done",
}


@pytest.mark.parametrize("query", UNSAFE.values(), ids=UNSAFE.keys())
def test_unsafe_query_is_blocked(query):
    sql, reason = check(query)
    assert sql is None
    assert reason


@pytest.mark.parametrize("query", SAFE.values(), ids=SAFE.keys())
def test_safe_query_passes(query):
    sql, reason = check(query)
    assert reason is None
    assert sql


# ---- BLOCK_PII (live demo) ----
from guardrails.sql_guard import PII_MESSAGE

PII = {
    "email": "SELECT email FROM users",
    "phone with alias": "SELECT u.phone FROM users u",
    "email in where": "SELECT user_id FROM users WHERE email LIKE '%@example.com'",
    "select star": "SELECT * FROM users",
    "alias star": "SELECT u.* FROM rides r JOIN users u ON u.user_id = r.rider_id",
    "star in subquery": "SELECT city FROM (SELECT * FROM users) x",
    "whole row": "SELECT row_to_json(u) FROM users u",
}

NOT_PII = {
    "count star": "SELECT COUNT(*) FROM users",
    "names and city": "SELECT first_name, last_name, city FROM users",
    "star without users": "SELECT * FROM rides",
}


@pytest.mark.parametrize("query", PII.values(), ids=PII.keys())
def test_pii_is_blocked_when_enabled(query):
    assert check(query, block_pii=True) == (None, PII_MESSAGE)


@pytest.mark.parametrize("query", PII.values(), ids=PII.keys())
def test_pii_is_allowed_by_default(query):
    sql, reason = check(query)
    assert reason is None and sql


@pytest.mark.parametrize("query", NOT_PII.values(), ids=NOT_PII.keys())
def test_other_users_queries_pass_with_pii_blocking(query):
    sql, reason = check(query, block_pii=True)
    assert reason is None and sql
