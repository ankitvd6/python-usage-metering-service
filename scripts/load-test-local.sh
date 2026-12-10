#!/usr/bin/env bash
set -euo pipefail

cd -- "$(dirname -- "${BASH_SOURCE[0]}")/.."

if ! command -v uv >/dev/null 2>&1; then
    printf '%s\n' 'Install uv to run the local load test.' >&2
    exit 1
fi

exec uv run --locked --python 3.12 python -m tools.load_test \
    --base-url "http://127.0.0.1:${API_PORT:-8000}" --profile sustained "$@"
