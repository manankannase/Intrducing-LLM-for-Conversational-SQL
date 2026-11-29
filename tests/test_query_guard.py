import pytest

from query_guard import UnsafeQueryError, validate_read_only_sql


def test_select_is_normalized_with_a_limit():
    sql = validate_read_only_sql("SELECT name FROM users")
    assert sql.upper().startswith("SELECT NAME FROM USERS")
    assert "LIMIT 100" in sql.upper()


def test_existing_limit_is_preserved():
    assert validate_read_only_sql("SELECT * FROM users LIMIT 5").upper().endswith("LIMIT 5")


def test_large_limits_are_capped():
    assert validate_read_only_sql("SELECT * FROM users LIMIT 1000").upper().endswith("LIMIT 100")


@pytest.mark.parametrize("sql", [
    "DROP TABLE users",
    "DELETE FROM users",
    "UPDATE users SET name = 'x'",
    "SELECT 1; DROP TABLE users",
    "SELECT SLEEP(10)",
    "SELECT * FROM users INTO OUTFILE '/tmp/users.csv'",
])
def test_mutating_or_multiple_statements_are_rejected(sql):
    with pytest.raises(UnsafeQueryError):
        validate_read_only_sql(sql)


def test_markdown_fences_are_removed():
    assert validate_read_only_sql("```sql\nSELECT 1\n```").upper().startswith("SELECT 1")


@pytest.mark.parametrize("sql", [
    "SELECT 1 INTO @x",                                  # sqlglot would rewrite this to CREATE TABLE
    "SELECT * FROM users FOR UPDATE",
    "SELECT * FROM users LOCK IN SHARE MODE",
    "SELECT 1 /*!50000 , SLEEP(5) */",                   # MySQL executable comment
    "SELECT GET_LOCK('a', 10)",
    "select benchmark(1000000, md5('a'))",
    "REPLACE INTO users VALUES (1)",
    "SHOW TABLES",
    "EXPLAIN SELECT 1",
    "WITH d AS (DELETE FROM users RETURNING *) SELECT * FROM d",
    "SELECT 1;\nDELETE FROM users",
    "SELECT * FROM users LIMIT ?",
    "I'm sorry, I can't help with that.",
    "",
])
def test_bypass_attempts_are_rejected(sql):
    with pytest.raises(UnsafeQueryError):
        validate_read_only_sql(sql)


@pytest.mark.parametrize("sql, expected", [
    ("SELECT REPLACE(name, 'a', 'b') FROM users", "SELECT REPLACE(name, 'a', 'b') FROM users LIMIT 100"),
    ("SELECT 'a;b' AS s", "SELECT 'a;b' AS s LIMIT 100"),
    ("SELECT * FROM t WHERE status = 'update'", "SELECT * FROM t WHERE status = 'update' LIMIT 100"),
    ("SELECT updated_at, created_by FROM t", "SELECT updated_at, created_by FROM t LIMIT 100"),
    ("Here is the query:\nSELECT name FROM users;", "SELECT name FROM users LIMIT 100"),
    ("Sure!\n```\nSELECT 2;\n```\nThis returns 2.", "SELECT 2 LIMIT 100"),
    ("SELECT * FROM t LIMIT 10, 5000", "SELECT * FROM t LIMIT 100 OFFSET 10"),
    ("SELECT a FROM t UNION SELECT b FROM u LIMIT 5000", "SELECT a FROM t UNION SELECT b FROM u LIMIT 100"),
    ("WITH x AS (SELECT 1 AS a) SELECT * FROM x", "WITH x AS (SELECT 1 AS a) SELECT * FROM x LIMIT 100"),
])
def test_legitimate_queries_pass_unchanged_except_limit(sql, expected):
    assert validate_read_only_sql(sql) == expected


def test_write_statement_gets_a_clear_message():
    with pytest.raises(UnsafeQueryError, match="Only read-only SELECT"):
        validate_read_only_sql("DELETE FROM users")
