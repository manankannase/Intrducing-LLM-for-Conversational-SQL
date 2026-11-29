import io
import json

import pytest

import core


class FakeResponse(io.BytesIO):
    def __enter__(self):
        return self

    def __exit__(self, *args):
        self.close()


class FakeCursor:
    def __init__(self, rows):
        self.rows = rows
        self.query = None
        self.closed = False

    def execute(self, query, params=None):
        self.query = query

    def fetchmany(self, count):
        return self.rows[:count]

    def close(self):
        self.closed = True


class FakeConnection:
    def __init__(self, rows):
        self.cursor_instance = FakeCursor(rows)

    def cursor(self, **_kwargs):
        return self.cursor_instance


def test_call_groq_requires_key(monkeypatch):
    monkeypatch.delenv("GROQ_API_KEY", raising=False)
    with pytest.raises(core.ConfigurationError, match="GROQ_API_KEY"):
        core.call_groq([])


def test_call_groq_parses_response(monkeypatch):
    monkeypatch.setenv("GROQ_API_KEY", "test-key")
    body = json.dumps({"choices": [{"message": {"content": " SELECT 1 "}}]}).encode()
    monkeypatch.setattr(core, "urlopen", lambda *_args, **_kwargs: FakeResponse(body))
    assert core.call_groq([]) == "SELECT 1"


def test_history_keeps_latest_ten_messages():
    history = [{"role": "user", "content": str(i)} for i in range(12)]
    text = core.history_text(history)
    assert "user: 0" not in text
    assert "user: 11" in text


def test_execute_query_revalidates_and_limits_results():
    connection = FakeConnection([{"value": i} for i in range(120)])
    rows = core.execute_query(connection, "SELECT value FROM sample")
    assert len(rows) == 100
    assert "LIMIT 100" in connection.cursor_instance.query.upper()
    assert connection.cursor_instance.closed


def test_invalid_port_is_rejected_before_connection():
    with pytest.raises(core.ConfigurationError, match="port"):
        core.connect_database(host="localhost", port="invalid", user="u", password="p", database="d")


class ErrorCursor(FakeCursor):
    def __init__(self, errno):
        super().__init__([])
        self.errno = errno

    def execute(self, query, params=None):
        raise core.mysql.connector.Error(msg="secret host detail", errno=self.errno)


def answer_with(monkeypatch, replies, connection=None):
    """Run the whole pipeline with scripted model replies (SQL first, explanation second)."""
    replies = list(replies)

    def fake_call(messages, **_kwargs):
        reply = replies.pop(0)
        if isinstance(reply, Exception):
            raise reply
        return reply

    monkeypatch.setattr(core, "call_groq", fake_call)
    monkeypatch.setattr(core, "ensure_connected", lambda _connection: None)
    return core.answer_question(connection or FakeConnection([{"n": 1}]), "t.n (int)", "how many?", [])


def test_pipeline_happy_path(monkeypatch):
    answer = answer_with(monkeypatch, ["SELECT n FROM t", "There is one."])
    assert (answer.stage, answer.sql, answer.rows, answer.explanation) == \
        ("done", "SELECT n FROM t LIMIT 100", [{"n": 1}], "There is one.")
    assert answer.error is None and set(answer.timings) == {"generate", "execute", "explain"}


def test_pipeline_stops_at_guard_and_keeps_model_output(monkeypatch):
    connection = FakeConnection([])
    answer = answer_with(monkeypatch, ["DROP TABLE t"], connection)
    assert answer.stage == "guard" and answer.raw_sql == "DROP TABLE t" and answer.sql is None
    assert connection.cursor_instance.query is None  # nothing reached the database


def test_pipeline_keeps_rows_when_explanation_fails(monkeypatch):
    answer = answer_with(monkeypatch, ["SELECT n FROM t", core.LLMError("down")])
    assert answer.stage == "explain" and answer.rows == [{"n": 1}] and "summary could not be generated" in answer.error


def test_empty_result_is_explained_without_calling_the_model(monkeypatch):
    answer = answer_with(monkeypatch, ["SELECT n FROM t"], FakeConnection([]))
    assert answer.stage == "done" and "no rows" in answer.explanation


@pytest.mark.parametrize("errno, text", [(1054, "column that does not exist"), (3024, "5 seconds"),
                                         (1969, "5 seconds"), (1142, "not allowed"), (9999, "could not run")])
def test_database_errors_become_safe_messages(monkeypatch, errno, text):
    connection = FakeConnection([])
    connection.cursor_instance = ErrorCursor(errno)
    answer = answer_with(monkeypatch, ["SELECT n FROM t"], connection)
    assert answer.stage == "execute" and text in answer.error and "secret" not in answer.error


def test_history_includes_previous_sql_for_follow_ups():
    text = core.history_text([{"role": "user", "content": "count by program"},
                              {"role": "assistant", "content": "3 programs", "sql": "SELECT program FROM s"}])
    assert "(SQL used: SELECT program FROM s)" in text


def test_binary_values_are_not_sent_raw():
    rows = core.execute_query(FakeConnection([{"blob": b"\x00\x01"}]), "SELECT blob FROM t")
    assert rows == [{"blob": "<binary, 2 bytes>"}]


def test_rate_limit_is_retried_then_reported(monkeypatch):
    from urllib.error import HTTPError
    monkeypatch.setenv("GROQ_API_KEY", "test-key")
    monkeypatch.setattr(core.time, "sleep", lambda _s: None)
    calls = []

    def limited(*_args, **_kwargs):
        calls.append(1)
        raise HTTPError("u", 429, "Too Many Requests", {}, None)

    monkeypatch.setattr(core, "urlopen", limited)
    with pytest.raises(core.LLMError, match="rate limit"):
        core.call_groq([])
    assert len(calls) == 3


def test_rejected_api_key_is_a_configuration_error(monkeypatch):
    from urllib.error import HTTPError
    monkeypatch.setenv("GROQ_API_KEY", "bad")
    monkeypatch.setattr(core, "urlopen", lambda *_a, **_k: (_ for _ in ()).throw(HTTPError("u", 401, "no", {}, None)))
    with pytest.raises(core.ConfigurationError, match="rejected"):
        core.call_groq([])


@pytest.mark.parametrize("host", ["localhost", "127.0.0.1", "10.0.0.5", "192.168.1.10", "169.254.169.254", "::1"])
def test_private_hosts_are_refused(host):
    with pytest.raises(core.ConfigurationError, match="Private or local"):
        core.check_public_host(host)


def test_missing_database_name_is_rejected_before_connecting():
    with pytest.raises(core.ConfigurationError, match="Database name"):
        core.connect_database(host="db.example.com", port="3306", user="u", password="p", database=" ")


def test_provider_error_text_is_shown_for_bad_requests(monkeypatch):
    import io as _io
    from urllib.error import HTTPError
    monkeypatch.setenv("GROQ_API_KEY", "test-key")
    body = _io.BytesIO(b'{"error":{"message":"The model `x` has been decommissioned."}}')
    monkeypatch.setattr(core, "urlopen", lambda *_a, **_k: (_ for _ in ()).throw(HTTPError("u", 400, "Bad", {}, body)))
    with pytest.raises(core.LLMError, match="decommissioned"):
        core.call_groq([])


def test_retired_model_switches_to_an_available_one(monkeypatch):
    import io as _io
    from urllib.error import HTTPError
    monkeypatch.setenv("GROQ_API_KEY", "test-key")
    monkeypatch.delenv("GROQ_MODEL", raising=False)
    monkeypatch.setattr(core, "_fallback_model", None)
    sent = []

    def fake_urlopen(request, **_kwargs):
        if request.full_url.endswith("/models"):
            return FakeResponse(json.dumps({"data": [{"id": "whisper-large-v3"}, {"id": "llama-3.3-70b-versatile"},
                                                     {"id": "some-other-model"}]}).encode())
        model = json.loads(request.data)["model"]
        sent.append(model)
        if model == "llama-3.1-8b-instant":
            raise HTTPError("u", 404, "Not Found", {}, _io.BytesIO(
                b'{"error":{"message":"The model `llama-3.1-8b-instant` does not exist"}}'))
        return FakeResponse(json.dumps({"choices": [{"message": {"content": "<think>plan</think>\nSELECT 1"}}]}).encode())

    monkeypatch.setattr(core, "urlopen", fake_urlopen)
    assert core.call_groq([]) == "SELECT 1"
    assert sent == ["llama-3.1-8b-instant", "llama-3.3-70b-versatile"]
    assert core.call_groq([]) == "SELECT 1" and sent[-1] == "llama-3.3-70b-versatile"  # choice is remembered
    monkeypatch.setattr(core, "_fallback_model", None)


class SchemaConnection:
    """INFORMATION_SCHEMA rows first, then DISTINCT samples keyed by column name."""

    def __init__(self, columns, samples):
        self.columns, self.samples = columns, samples

    def cursor(self, **_kwargs):
        outer = self

        class Cursor:
            def execute(self, query, params=None):
                self.query = query

            def fetchall(self):
                if "INFORMATION_SCHEMA" in self.query:
                    return outer.columns
                column = self.query.split("`")[1]
                return [(v,) for v in outer.samples[column]]

            def close(self):
                pass

        return Cursor()


def test_schema_lists_values_of_short_text_columns_and_comments():
    connection = SchemaConnection(
        [("students", "id", "int", "PRI", ""), ("students", "program", "varchar", "", ""),
         ("students", "name", "varchar", "", ""), ("enrollments", "grade", "char", "", "FR = fail")],
        {"program": ["B.Tech", "PhD"], "name": [f"n{i}" for i in range(20)], "grade": ["AA", "FR"]})
    schema = core.load_schema(connection, "college").splitlines()
    assert schema[0] == "students.id (int, primary key)"
    assert schema[1] == "students.program (varchar; values: 'B.Tech', 'PhD')"
    assert schema[2] == "students.name (varchar)"  # too many distinct values: not listed
    assert schema[3] == "enrollments.grade (char; FR = fail; values: 'AA', 'FR')"


def test_unanswerable_question_gets_a_note_and_never_reaches_the_database(monkeypatch):
    connection = FakeConnection([])
    answer = answer_with(monkeypatch, ["NO_QUERY: The database has no weather data."], connection)
    assert answer.stage == "done" and answer.sql is None and answer.error is None
    assert answer.explanation == "This question can't be answered from the connected database. The database has no weather data."
    assert connection.cursor_instance.query is None
