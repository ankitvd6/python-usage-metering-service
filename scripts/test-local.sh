#!/usr/bin/env bash
set -euo pipefail

cd -- "$(dirname -- "${BASH_SOURCE[0]}")/.."

if ! command -v uv >/dev/null 2>&1; then
    printf '%s\n' 'Install uv to run the local Python tests.' >&2
    exit 1
fi

database_port="${DATABASE_PORT:-55432}"
docker compose up -d --wait db

docker compose exec -T db psql -X -v ON_ERROR_STOP=1 -U usage_admin -d postgres <<'SQL'
SELECT 'CREATE DATABASE usage_test'
WHERE NOT EXISTS (SELECT FROM pg_database WHERE datname = 'usage_test')
\gexec
SQL

test_schema_is_missing=$(
    docker compose exec -T db psql -XAt -v ON_ERROR_STOP=1 -U usage_admin -d usage_test \
        -c "SELECT to_regclass('public.tenants') IS NULL"
)
if [ "$test_schema_is_missing" = t ]; then
    docker compose exec -T db psql -X -v ON_ERROR_STOP=1 -U usage_admin -d usage_test \
        < db/001-schema.sql
fi

export USAGE_TEST_DATABASE_URL="postgresql://usage_demo_app:usage-app-local@127.0.0.1:${database_port}/usage_test"
export USAGE_TEST_ADMIN_DATABASE_URL="postgresql://usage_admin:usage-admin-local@127.0.0.1:${database_port}/usage_test"
exec uv run --locked --python 3.12 pytest -q -ra
