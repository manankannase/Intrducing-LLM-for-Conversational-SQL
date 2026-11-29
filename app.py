"""Streamlit UI for secure, read-only conversational SQL."""

from __future__ import annotations

import html
import os
from collections import defaultdict
from dataclasses import asdict
from pathlib import Path

import streamlit as st
from dotenv import load_dotenv

from core import (
    MAX_ROWS,
    ConfigurationError,
    DatabaseError,
    answer_question,
    check_public_host,
    connect_database,
    load_schema,
)

load_dotenv()

MAX_QUESTION_CHARS = 500
MAX_QUESTIONS_PER_SESSION = int(os.getenv("MAX_QUESTIONS_PER_SESSION", "40"))
ALLOW_PRIVATE_HOSTS = os.getenv("ALLOW_PRIVATE_DB_HOSTS", "0") == "1"
EXAMPLES = [
    "How many students are enrolled in each program?",
    "Which five courses have the highest average marks?",
    "Average CGPA by department, highest first",
    "Students with a pending fee payment in 2026-Odd",
    "Which faculty member teaches the most courses?",
    "How many students failed at least one course?",
]

st.set_page_config(page_title="Conversational SQL", page_icon=":material/database:", layout="wide",
                   initial_sidebar_state="auto")
st.html(f"<style>{(Path(__file__).parent / 'assets' / 'style.css').read_text()}</style>")

state = st.session_state
state.setdefault("turns", [])
state.setdefault("asked", 0)


def bundled_settings() -> dict | None:
    """The demo database baked into the image (only when DB_HOST etc. are configured)."""
    if os.getenv("AUTO_CONNECT", "0") != "1":
        return None
    return {key: os.getenv(env, "") for key, env in
            [("host", "DB_HOST"), ("port", "DB_PORT"), ("user", "DB_USER"), ("password", "DB_PASSWORD"),
             ("database", "DB_NAME")]}


def open_connection(settings: dict, label: str) -> None:
    connection = connect_database(**settings)
    try:
        schema = load_schema(connection, settings["database"].strip())
        server = connection.get_server_info() or ""
    except (ConfigurationError, DatabaseError):
        connection.close()
        raise
    old = state.get("connection")
    if old is not None:
        try:
            old.close()
        except Exception:  # noqa: BLE001 - closing a dead connection is best-effort
            pass
    state.connection, state.schema, state.db_label = connection, schema, label
    state.db_server = "MariaDB" if "mariadb" in server.lower() else "MySQL"
    state.turns = []


def schema_tables(schema: str) -> dict[str, list[tuple[str, str]]]:
    tables: dict[str, list[tuple[str, str]]] = defaultdict(list)
    for line in schema.splitlines():
        if "." in line and " (" in line:
            name, kind = line.split(" (", 1)
            table, column = name.split(".", 1)
            tables[table].append((column, kind.rstrip(")").split(";")[0]))  # type only
    return tables


if "connection" not in state and "connect_error" not in state and (settings := bundled_settings()):
    try:
        open_connection(settings, settings["database"])
    except (ConfigurationError, DatabaseError) as exc:
        state.connect_error = str(exc)


# ---------------------------------------------------------------- sidebar
with st.sidebar:
    st.html("""<div class="brand"><span class="brand-mark">&gt;_</span>
        <div><div class="brand-name">Conversational SQL</div>
        <div class="brand-sub">Natural language over a read-only database</div></div></div>""")

    if "connection" in state:
        tables = schema_tables(state.schema)
        st.html(f"""<div class="conn ok"><span class="dot"></span><div>
            <div class="conn-name">{html.escape(state.db_label)}</div>
            <div class="conn-meta">{state.db_server} · {len(tables)} tables · read-only session</div></div></div>""")
        st.html('<div class="side-label">Schema</div>')
        with st.container(key="schema"):
            for table, columns in tables.items():
                with st.expander(f"{table}  ·  {len(columns)}"):
                    st.html("<table class='cols'>" + "".join(
                        f"<tr><td>{html.escape(c)}</td><td>{html.escape(k)}</td></tr>" for c, k in columns) + "</table>")
    else:
        st.html("""<div class="conn off"><span class="dot"></span><div>
            <div class="conn-name">Not connected</div>
            <div class="conn-meta">Connect a MySQL database below</div></div></div>""")
        if state.get("connect_error"):
            st.html(f"<div class='note err'>{html.escape(state.connect_error)}</div>")

    st.html('<div class="side-label">Data source</div>')
    with st.expander("Connect your own MySQL", expanded="connection" not in state):
        with st.form("own_db", border=False):
            host = st.text_input("Host", placeholder="db.example.com")
            col1, col2 = st.columns([1, 2])
            port = col1.text_input("Port", value="3306")
            database = col2.text_input("Database")
            user = st.text_input("User", placeholder="readonly_user")
            password = st.text_input("Password", type="password")
            submitted = st.form_submit_button("Connect", type="primary", use_container_width=True)
        st.html("<div class='note'>Use an account with SELECT privileges only. Credentials stay in this "
                "browser session and are never stored.</div>")
        if submitted:
            try:
                if not ALLOW_PRIVATE_HOSTS:
                    check_public_host(host)
                open_connection({"host": host, "port": port, "user": user, "password": password,
                                 "database": database}, f"{database} @ {host}")
                state.pop("connect_error", None)
                st.rerun()
            except (ConfigurationError, DatabaseError) as exc:
                st.html(f"<div class='note err'>{html.escape(str(exc))}</div>")
    if bundled_settings() and state.get("db_label") != bundled_settings()["database"]:
        if st.button("Back to the demo database", use_container_width=True):
            try:
                open_connection(bundled_settings(), bundled_settings()["database"])
                st.rerun()
            except (ConfigurationError, DatabaseError) as exc:
                st.html(f"<div class='note err'>{html.escape(str(exc))}</div>")

    st.html("""<div class="side-label">Guardrails</div><ul class="rails">
        <li><b>One statement</b>, SELECT only, parsed to an AST</li>
        <li><b>Blocked</b>: writes, DDL, INTO, locks, SLEEP and file access</li>
        <li><b>Read-only</b> session, 5&nbsp;s server time limit</li>
        <li><b>At most 100 rows</b> per answer</li></ul>""")


# ---------------------------------------------------------------- main
def render_turn(turn: dict) -> None:
    st.html(f"<div class='q'><span class='q-label'>Question</span>{html.escape(turn['question'])}</div>")
    with st.container(key=f"turn_{turn['n']}"):
        stage = turn["stage"]
        if turn["error"] and stage != "explain":
            tag = {"guard": ("Blocked by the query guard", "warn"), "execute": ("Database error", "err"),
                   "generate": ("Could not generate SQL", "err")}.get(stage, ("Error", "err"))
            if stage == "guard" and turn["error"].startswith("The model did not return"):
                tag = ("No query generated", "warn")  # a refusal or prose, not an attack that was stopped
            st.html(f"<div class='status {tag[1]}'><span class='status-tag'>{tag[0]}</span>"
                    f"{html.escape(turn['error'])}</div>")
            shown_sql = turn["sql"] or turn["raw_sql"]
            if shown_sql:
                label = "Rejected model output" if stage == "guard" else "SQL that failed"
                st.html(f"<div class='mini-label'>{label}</div>")
                st.code(shown_sql, language="sql", wrap_lines=True)
            return

        rows = turn["rows"]
        count = f"{len(rows)} row{'s' if len(rows) != 1 else ''}" + (" (limit)" if len(rows) >= MAX_ROWS else "")
        t = turn["timings"]
        timing = " · ".join(f"{k} {v * 1000:.0f} ms" for k, v in t.items())
        if turn["explanation"]:
            st.markdown(turn["explanation"])
        if turn["error"]:
            st.html(f"<div class='status warn'>{html.escape(turn['error'])}</div>")
        if rows:
            st.html(f"<div class='mini-label'>Result · {count}</div>")
            st.dataframe(rows, hide_index=True, use_container_width=True)
        if not turn["sql"]:  # answered without a query (the data cannot answer the question)
            return
        with st.expander("SQL that ran"):
            st.code(turn["sql"], language="sql", wrap_lines=True)
        st.html(f"<div class='meta'><span class='pill ok'>validated</span><span class='pill'>read-only</span>"
                f"<span>{timing}</span></div>")


st.html("""<div class="hero"><h1>Ask your database</h1>
    <p>Questions in plain English become one validated, read-only MySQL query. You see the answer,
    the rows, and the exact SQL that ran.</p></div>""")

typed = st.chat_input("Ask a question about the data", max_chars=MAX_QUESTION_CHARS,
                      disabled="connection" not in state)
question = (typed or state.pop("pending", None) or "").strip()

if not state.turns and not question:
    if "connection" in state:
        st.html("<div class='mini-label'>Try one of these</div>")
        cols = st.columns(3)
        for i, example in enumerate(EXAMPLES):
            if cols[i % 3].button(example, key=f"ex{i}", use_container_width=True):
                state.pending = example
                st.rerun()
    else:
        st.html("<div class='empty'>Connect a database from the sidebar to start asking questions.</div>")

for turn in state.turns:
    render_turn(turn)

if question:
    if "connection" not in state:
        st.html("<div class='status err'>Connect to a database before asking a question.</div>")
    elif state.asked >= MAX_QUESTIONS_PER_SESSION:
        st.html(f"<div class='status warn'>This demo allows {MAX_QUESTIONS_PER_SESSION} questions per session. "
                "Reload the page to start a new session.</div>")
    else:
        st.html(f"<div class='q'><span class='q-label'>Question</span>{html.escape(question)}</div>")
        with st.spinner("Generating, validating and running the query"):
            history = [{"role": "user", "content": t["question"]} if i % 2 == 0 else
                       {"role": "assistant", "content": t["explanation"] or t["error"] or "", "sql": t["sql"]}
                       for t in state.turns for i in (0, 1)]
            result = answer_question(state.connection, state.schema, question, history)
        state.asked += 1
        state.turns.append({**asdict(result), "n": len(state.turns)})
        st.rerun()
