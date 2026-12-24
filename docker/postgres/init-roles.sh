#!/usr/bin/env bash
set -euo pipefail

if [ -z "${AGENTOS_APP_PASSWORD:-}" ]; then
    echo "AGENTOS_APP_PASSWORD must be set and non-empty" >&2
    exit 1
fi

if [ -z "${AGENTOS_WORKER_PASSWORD:-}" ]; then
    echo "AGENTOS_WORKER_PASSWORD must be set and non-empty" >&2
    exit 1
fi

psql -v ON_ERROR_STOP=1 \
    --username "$POSTGRES_USER" \
    --dbname "$POSTGRES_DB" \
    -v app_pw="$AGENTOS_APP_PASSWORD" \
    -v worker_pw="$AGENTOS_WORKER_PASSWORD" <<'EOSQL'
SELECT format(
    'CREATE ROLE agentos_app WITH NOSUPERUSER NOCREATEDB NOCREATEROLE NOBYPASSRLS NOREPLICATION LOGIN PASSWORD %L',
    :'app_pw'
)
WHERE NOT EXISTS (SELECT 1 FROM pg_roles WHERE rolname = 'agentos_app')
\gexec

SELECT format('ALTER ROLE agentos_app WITH LOGIN PASSWORD %L', :'app_pw')
\gexec

ALTER ROLE agentos_app SET timezone = 'UTC';

SELECT format(
    'CREATE ROLE agentos_worker WITH NOSUPERUSER NOCREATEDB NOCREATEROLE NOBYPASSRLS NOREPLICATION LOGIN PASSWORD %L',
    :'worker_pw'
)
WHERE NOT EXISTS (SELECT 1 FROM pg_roles WHERE rolname = 'agentos_worker')
\gexec

SELECT format('ALTER ROLE agentos_worker WITH LOGIN PASSWORD %L', :'worker_pw')
\gexec

ALTER ROLE agentos_worker SET timezone = 'UTC';

REVOKE CREATE ON SCHEMA public FROM PUBLIC;
GRANT USAGE ON SCHEMA public TO agentos_app;
GRANT USAGE ON SCHEMA public TO agentos_worker;
EOSQL
