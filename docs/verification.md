# Verification

The test suite checks input rules, role permissions, database tenant policies,
transaction rollback, concurrent retries, report arithmetic, and member
pagination. Run the full suite from the project folder.

```sh
./scripts/test-local.sh
```

This starts PostgreSQL, prepares the separate `usage_test` database, and
runs the unit and integration tests. See the
[latest test output](../evidence/terminal/benchmark-suite/tests.txt).

## Dependencies and unit tests

```sh
uv sync --locked --python 3.12
uv run pytest -q tests/unit
```

The first command installs the locked environment. The second runs the unit
suite without PostgreSQL.

## Integration and version compatibility

For manual setup, start the stack from the [README](../README.md). Run this
once per fresh database volume.

```sh
docker compose exec -T db psql -v ON_ERROR_STOP=1 -U usage_admin -d postgres \
  -c 'CREATE DATABASE usage_test'
```

This creates a database for tests in the local Compose PostgreSQL instance.

```sh
docker compose exec -T db psql -v ON_ERROR_STOP=1 -U usage_admin -d usage_test \
  < db/001-schema.sql
docker compose exec -T db psql -v ON_ERROR_STOP=1 -U usage_admin -d usage_test \
  < db/002-demo.sql
```

The first command installs the schema and role grants into the test database.
The second adds the demo login and fixtures.

```sh
USAGE_TEST_DATABASE_URL=postgresql://usage_demo_app:usage-app-local@127.0.0.1:55432/usage_test \
USAGE_TEST_ADMIN_DATABASE_URL=postgresql://usage_admin:usage-admin-local@127.0.0.1:55432/usage_test \
uv run pytest -q -ra
```

This runs the full API test suite with both a restricted runtime role and a
fixture owner role. If both variables are absent, pytest skips the integration
tests. The same suite ran on [PostgreSQL 15.20](../evidence/terminal/test-postgresql-15.txt)
and [PostgreSQL 17.12](../evidence/terminal/test-postgresql-17.txt). It also
passed against the [Compose test database](../evidence/terminal/test-compose.txt). For a
Compose-based compatibility run with both versions, use separate Compose
project names or volumes and host ports. PostgreSQL data files are tied to
the major version which created the volume.

## Dataset and concurrent traffic

```sh
USAGE_ADMIN_DATABASE_URL=postgresql://usage_admin:usage-admin-local@127.0.0.1:55432/usage_metering \
uv run python -m tools.seed --end-date 2026-12-10
```

This generates and verifies 51 million historical events. Allow about 10 GB
of free space for PostgreSQL data and temporary activity. Use a dedicated local
database. The [benchmark method](benchmark-method.md) gives the HTTP load
commands, controls, and pass criteria for sustained load, burst load,
hot-member load, and hot-member saturation. See the [performance report](performance.md)
for the latest results.

## Agent review and style checks

```sh
uv run --group evals python -m evals.review --demo reference
uv run --group evals python -m evals.review --prompt --project .
```

The first command checks the evaluation harness against four fixed examples.
The second prints the evidence-review task for any reviewing agent.
See [the reviewer rubric](../evals/README.md) for grading and the negative case.

```sh
uv run ruff check usage_metering tests tools evals
uv run ruff format --check usage_metering tests tools evals
```

These commands check lint and formatting for the project-owned Python files.
