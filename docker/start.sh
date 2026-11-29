#!/usr/bin/env bash
# Runtime: start the bundled database, wait until it answers, then serve the app on 7860.
set -euo pipefail
mkdir -p /tmp/mysqld
mariadbd --defaults-file=/app/docker/my.cnf &
for _ in $(seq 1 60); do mariadb-admin --socket=/tmp/mysqld/mysqld.sock ping --silent 2>/dev/null && break; sleep 0.5; done
exec streamlit run /app/app.py --server.port "${PORT:-7860}"   # Render sets PORT
