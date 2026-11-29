#!/usr/bin/env bash
# Build time: create the data directory, load the demo database and a SELECT-only user.
set -euo pipefail
SOCK=/tmp/mysqld/mysqld.sock
mkdir -p /tmp/mysqld
mariadb-install-db --defaults-file=/app/docker/my.cnf --auth-root-authentication-method=socket \
  --auth-root-socket-user="$(whoami)" --skip-test-db > /dev/null
mariadbd --defaults-file=/app/docker/my.cnf &
for _ in $(seq 1 60); do mariadb-admin --socket="$SOCK" ping --silent 2>/dev/null && break; sleep 0.5; done
mariadb --socket="$SOCK" -u "$(whoami)" <<SQL
CREATE DATABASE college CHARACTER SET utf8mb4;
USE college;
SOURCE /app/demo/college.sql;
CREATE USER 'readonly'@'127.0.0.1' IDENTIFIED BY '${DEMO_DB_PASSWORD}';
GRANT SELECT ON college.* TO 'readonly'@'127.0.0.1';
FLUSH PRIVILEGES;
SQL
mariadb-admin --socket="$SOCK" -u "$(whoami)" shutdown
