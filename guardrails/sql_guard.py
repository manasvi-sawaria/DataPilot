"""Rule-based check of LLM-written SQL. It runs before the LLM judge and can't be talked round.

The read-only database role is still the last line of defence.
"""

import sqlglot
from sqlglot import exp
from sqlglot.errors import SqlglotError
from sqlglot.optimizer.normalize_identifiers import normalize_identifiers

ALLOWED_TABLES = {"users", "vehicles", "rides", "payments", "ratings"}
MAX_ROWS = 1000

# Anything that changes data, structure, locks or settings, wherever it appears (including inside WITH)
FORBIDDEN_NODES = (
    exp.Insert, exp.Update, exp.Delete, exp.Merge, exp.Create, exp.Drop, exp.Alter,
    exp.TruncateTable, exp.Into, exp.Lock, exp.Set, exp.Copy, exp.Grant, exp.Command,
)

# pg_ covers pg_sleep, pg_read_file and every other server function; lo_ covers lo_import and lo_export.
# The *_to_xml functions run SQL or read tables named in a string, which would skip the table check.
BLOCKED_FUNCTION_PREFIXES = ("pg_", "lo_", "dblink", "query_to_xml", "cursor_to_xml",
                             "table_to_xml", "schema_to_xml", "database_to_xml")
BLOCKED_FUNCTIONS = {"set_config", "nextval", "setval"}


def check(query: str) -> tuple[str | None, str | None]:
    """Return (sql_to_run, None) if the query is allowed, otherwise (None, reason).

    sql_to_run is rebuilt from the parsed query, so what was checked is what runs.
    """
    try:
        statements = [s for s in sqlglot.parse(query, read="postgres")
                      if s is not None and not isinstance(s, exp.Semicolon)]
        if len(statements) != 1:
            return None, f"Expected exactly one statement, got {len(statements)}."

        # Lower-cases unquoted names, as Postgres does
        statement = normalize_identifiers(statements[0], dialect="postgres")

        if not isinstance(statement, exp.Query):
            return None, "Only SELECT statements are allowed."

        for node in statement.walk():
            if isinstance(node, FORBIDDEN_NODES):
                return None, f"{type(node).__name__.upper()} is not allowed."

            if isinstance(node, exp.Func):
                name = (node.name if isinstance(node, exp.Anonymous) else node.sql_name()).lower()
                if name in BLOCKED_FUNCTIONS or name.startswith(BLOCKED_FUNCTION_PREFIXES):
                    return None, f"Function {name} is not allowed."

            # A Table whose `this` isn't a name is a function in FROM, checked above
            if isinstance(node, exp.Table) and isinstance(node.this, exp.Identifier):
                if not node.db and _is_cte_name(node):
                    continue
                if node.catalog or node.db not in ("", "public") or node.name not in ALLOWED_TABLES:
                    return None, f"Table {node.sql(dialect='postgres')} is not allowed."

        if not statement.args.get("limit"):
            statement = statement.limit(MAX_ROWS)

        return statement.sql(dialect="postgres"), None

    except (SqlglotError, RecursionError) as e:
        return None, f"Could not parse the SQL: {e}"


def _is_cte_name(table: exp.Table) -> bool:
    """True if the name refers to a WITH query that is visible from where it is used.

    Scope matters: a WITH inside a subquery must not whitelist the same name outside it.
    """
    node = table
    while node.parent:
        parent = node.parent
        if isinstance(parent, exp.With):
            # Inside one WITH query: it sees the earlier ones (and itself only if RECURSIVE)
            end = node.index + 1 if parent.args.get("recursive") else node.index
            if table.name in [cte.alias for cte in parent.expressions[:end]]:
                return True
            node = parent.parent  # skip the owning query's full list
            continue

        with_clause = parent.args.get("with_") or parent.args.get("with")
        if with_clause and node is not with_clause:
            if table.name in [cte.alias for cte in with_clause.expressions]:
                return True
        node = parent
    return False
