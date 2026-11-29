# Conversational SQL

Ask a MySQL database questions in plain English. An LLM writes one query, a deterministic
guard decides whether it may run, the database executes it in a read-only session, and the
app shows the answer, the rows, and the exact SQL that ran.

## Pipeline

```
question ─┬─> prompt (schema from INFORMATION_SCHEMA + last 10 turns, incl. their SQL)
          │        └─> Groq LLM (temperature 0) ─> raw SQL (untrusted)
          │                                         └─> query_guard ── unsafe ─> shown as "blocked", never executed
          │                                                  └─ safe ─> MySQL (read-only session, 5 s limit, ≤100 rows)
          └──────────────────────────────────────────────────────────────> LLM explains the rows ─> answer + table + SQL
```

| File | Role |
| --- | --- |
| `app.py` | Streamlit UI: connection, schema browser, conversation, result cards |
| `core.py` | Groq client, MySQL access, schema loading, `answer_question()` pipeline, safe error messages |
| `query_guard.py` | Policy boundary between model output and the database |
| `demo/seed.py` | Generates `demo/college.sql`, the fictional college database bundled in the image |
| `docker/` | Bundled MariaDB (MySQL-compatible) config, build-time init, runtime start |

## Safety model (defence in depth)

1. **Guard (AST + text).** The reply is parsed with sqlglot's MySQL dialect. It must be exactly one
   `SELECT` / `UNION` / `INTERSECT` / `EXCEPT`. Writes, DDL, `INTO` (files or variables), row locks,
   executable comments and functions such as `SLEEP`, `BENCHMARK`, `LOAD_FILE`, `GET_LOCK` are rejected.
   String literals are ignored by the text checks, so `REPLACE(...)` or `'a;b'` are not false positives.
2. **Row limit.** `LIMIT` is added, or capped at 100 (offsets kept). Non-numeric limits are rejected.
3. **Re-validation.** The SQL that will actually run is parsed and checked again, because normalising
   can rewrite a statement (sqlglot turns `SELECT 1 INTO @x` into `CREATE TABLE`).
4. **Database session.** `SET SESSION TRANSACTION READ ONLY` plus a 5-second statement limit
   (`MAX_EXECUTION_TIME` on MySQL, `max_statement_time` on MariaDB); `fetchmany(100)`.
5. **Least privilege.** The demo user has `SELECT` on one schema only. Use the same for your own DB.
6. **Network.** On the public deployment, the "connect your own MySQL" form refuses hosts that
   resolve to loopback, private or link-local addresses.
7. **Errors.** Users see fixed messages per MySQL error number, never hostnames, credentials or traces.

## Run it

**Docker (same image as the deployment, includes the demo database):**

```bash
docker build -t conversational-sql .
docker run --rm -p 7860:7860 -e GROQ_API_KEY=your_key conversational-sql
```

Open http://localhost:7860.

**Python, against your own MySQL:**

```bash
python -m venv .venv && source .venv/bin/activate
pip install -r requirements-dev.txt
cp .env.example .env      # set GROQ_API_KEY and, optionally, AUTO_CONNECT=1 with DB_* values
streamlit run app.py
```

To load the demo data into your own MySQL: `mysql -u root -p college < demo/college.sql`.

**Tests:** `pytest -q` (fakes for the database and the LLM; no network or API key needed).

## Deploy

**Render (free web service).** `render.yaml` is a Blueprint: in Render choose *New → Blueprint*, pick this
repository, and enter `GROQ_API_KEY` when asked. Render builds the Dockerfile and sets `PORT`. The image fits
the free instance (about 170 MB used of 512 MB). Free instances sleep after 15 idle minutes and wake in about
a minute; at 0.1 CPU each answer takes several seconds to render.

**Hugging Face Spaces (Docker SDK, requires a PRO plan).** Create a Docker Space, add `GROQ_API_KEY` as a
secret, run `hf auth login --add-to-git-credential`, then `scripts/deploy_hf.sh <hf-username>/<space-name>`.

## Configuration

| Variable | Purpose |
| --- | --- |
| `GROQ_API_KEY` | LLM provider key (required to answer questions) |
| `GROQ_MODEL` | Model name, default `llama-3.1-8b-instant`; if the provider has retired it, the app picks an available chat model and logs which |
| `GROQ_API_URL` | Override the endpoint (any OpenAI-compatible API) |
| `AUTO_CONNECT` | `1` connects to `DB_*` on page load (set in the Docker image) |
| `DB_HOST`, `DB_PORT`, `DB_USER`, `DB_PASSWORD`, `DB_NAME` | Default database; use a SELECT-only user |
| `ALLOW_PRIVATE_DB_HOSTS` | `1` lets the own-DB form reach private hosts (local development only) |
| `MAX_QUESTIONS_PER_SESSION` | Per-browser-session cap, default 40 |

## Limitations

- Accuracy depends on the model; there is no benchmark evaluation (e.g. Spider/BIRD) yet.
- The guard is a blocklist over a parsed AST; an allowlist of node types would be stricter.
- A legal but expensive query is stopped by the 5-second limit rather than estimated in advance.
- The per-session question cap is not a substitute for real authentication and rate limiting.
