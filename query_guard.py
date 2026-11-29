"""Validation and safety policy for model-generated SQL.

Model output is untrusted. A query reaches the database only if it is exactly one
read-only SELECT (or UNION/INTERSECT/EXCEPT of SELECTs) with a numeric row limit no
larger than ``max_rows``. Checks run on the sqlglot AST first; text checks are a second
layer and ignore string literals so values like 'a;b' or REPLACE() do not trip them.
The SQL that is finally returned is parsed and checked again, because sqlglot can
rewrite statements while normalising them (e.g. ``SELECT 1 INTO @x``).
"""

from __future__ import annotations

import re

import sqlglot
from sqlglot import exp


class UnsafeQueryError(ValueError):
    """Raised when generated SQL violates the read-only query policy."""


_FENCE = re.compile(r"```[ \t]*(?:sql|mysql)?[ \t]*\n?(.*?)```", re.IGNORECASE | re.DOTALL)
_SQL_START = re.compile(r"^\s*(?:\(\s*)*(?:SELECT|WITH)\b", re.IGNORECASE | re.MULTILINE)
_OTHER_STATEMENT = re.compile(
    r"^\s*(?:ALTER|ANALYZE|CALL|CREATE|DELETE|DESC|DESCRIBE|DO|DROP|EXPLAIN|GRANT|HANDLER|INSERT|KILL"
    r"|LOAD|LOCK|OPTIMIZE|RENAME|REPAIR|REPLACE|REVOKE|SET|SHOW|SHUTDOWN|TRUNCATE|UNLOCK|UPDATE|USE)\b",
    re.IGNORECASE)
_STRINGS = re.compile(r"'(?:[^'\\]|\\.|'')*'|\"(?:[^\"\\]|\\.|\"\")*\"", re.DOTALL)

# Words that never belong in a read-only query (column names like `updated_at` are fine: \b).
_BLOCKED_KEYWORDS = ("ALTER", "ATTACH", "CREATE", "DELETE", "DETACH", "DROP", "GRANT",
                     "INSERT", "REVOKE", "TRUNCATE", "UPDATE", "INTO")
_BLOCKED_PATTERNS = (
    r"/\*[!+]",                                     # MySQL executable comments / hints
    r"\bFOR\s+(?:UPDATE|SHARE)\b",                  # row locks
    r"\bLOCK\s+IN\s+SHARE\s+MODE\b",
    r"\b(?:SLEEP|BENCHMARK|LOAD_FILE|GET_LOCK|RELEASE_LOCK|RELEASE_ALL_LOCKS|IS_FREE_LOCK"
    r"|IS_USED_LOCK|MASTER_POS_WAIT|SOURCE_POS_WAIT)\s*\(",  # slow or side-effecting functions
)
_WRITE_NODES = tuple(getattr(exp, name) for name in (
    "Insert", "Update", "Delete", "Drop", "Create", "Alter", "Command", "Merge",
    "TruncateTable", "Into", "Lock", "Set", "Use", "Grant", "Revoke") if hasattr(exp, name))
_QUERY_ROOTS = (exp.Select, exp.SetOperation)


def extract_sql(text: str) -> str:
    """Pull the SQL out of a model reply: a fenced block, or the text from the first SELECT/WITH line."""
    candidate = (text or "").strip()
    fenced = _FENCE.search(candidate)
    if fenced:
        return fenced.group(1).strip()
    start = _SQL_START.search(candidate)
    if start and start.start() > 0:  # prose before the query ("Here is the query: ...")
        candidate = candidate[start.start():]
    return candidate.strip()


def _check(statement: exp.Expression) -> None:
    if not isinstance(statement, _QUERY_ROOTS):
        raise UnsafeQueryError("Only read-only SELECT queries are allowed.")
    if any(isinstance(node, _WRITE_NODES) for node in statement.walk()):
        raise UnsafeQueryError("The generated SQL contains a blocked operation.")
    for select in statement.find_all(exp.Select):
        if select.args.get("into") or select.args.get("locks"):
            raise UnsafeQueryError("The generated SQL contains a blocked operation.")


def _check_text(sql: str) -> None:
    code = _STRINGS.sub("''", sql).upper()
    if ";" in code.rstrip().rstrip(";"):
        raise UnsafeQueryError("Multiple SQL statements are not allowed.")
    if any(re.search(rf"\b{word}\b", code) for word in _BLOCKED_KEYWORDS) or \
            any(re.search(pattern, code) for pattern in _BLOCKED_PATTERNS):
        raise UnsafeQueryError("The generated SQL contains a blocked operation.")


def validate_read_only_sql(sql: str, *, max_rows: int = 100) -> str:
    """Return normalized read-only SQL with a LIMIT of at most ``max_rows``, or raise ``UnsafeQueryError``."""
    if max_rows < 1:
        raise ValueError("max_rows must be positive")
    candidate = extract_sql(sql)
    if not candidate:
        raise UnsafeQueryError("The model returned an empty SQL query.")
    if not _SQL_START.match(candidate):
        if _OTHER_STATEMENT.match(candidate):
            raise UnsafeQueryError("Only read-only SELECT queries are allowed.")
        raise UnsafeQueryError("The model did not return a SELECT query. Try rephrasing the question.")
    _check_text(candidate)
    try:
        statements = [s for s in sqlglot.parse(candidate.rstrip().rstrip(";"), read="mysql") if s is not None]
    except sqlglot.errors.SqlglotError as exc:
        raise UnsafeQueryError("The generated SQL could not be parsed.") from exc
    if len(statements) != 1:
        raise UnsafeQueryError("Multiple SQL statements are not allowed.")
    statement = statements[0]
    _check(statement)

    limit = statement.args.get("limit")
    if limit is None:
        statement = statement.limit(max_rows)
    elif not (isinstance(limit.expression, exp.Literal) and limit.expression.is_int):
        raise UnsafeQueryError("The row limit must be a numeric constant.")
    elif int(limit.expression.this) > max_rows:
        limit.set("expression", exp.Literal.number(max_rows))  # keeps any OFFSET

    safe_sql = statement.sql(dialect="mysql")
    _check(sqlglot.parse_one(safe_sql, read="mysql"))  # the text we execute must pass too
    _check_text(safe_sql)
    return safe_sql
