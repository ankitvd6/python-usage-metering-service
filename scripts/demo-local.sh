#!/usr/bin/env bash
set -euo pipefail

cd -- "$(dirname -- "${BASH_SOURCE[0]}")/.."

if ! command -v uv >/dev/null 2>&1; then
    printf '%s\n' 'Install uv to run the local demo.' >&2
    exit 1
fi

if ! docker info >/dev/null 2>&1; then
    printf '%s\n' 'Start Docker before running the local demo.' >&2
    exit 1
fi

docker compose -f compose.yaml -f compose.observability.yaml up --wait

database_port="${DATABASE_PORT:-55432}"
report_end_date=$(
    USAGE_ADMIN_DATABASE_URL="postgresql://usage_admin:usage-admin-local@127.0.0.1:${database_port}/usage_metering" \
        uv run --locked --python 3.12 python -m tools.demo_seed
)

printf 'Watch the load test at http://127.0.0.1:%s/d/python-usage-metering\n' "${GRAFANA_PORT:-3002}"
exec ./scripts/load-test-local.sh --profile burst --duration 60 \
    --events-per-second 500 --reads-per-second 10 --report-end-date "$report_end_date"
