# Verification checkpoints

The submission preserves earlier verification and adds a separate run from the
new Git checkout. The project uses GitHub Spec Kit v1.4.9. The requirements
and acceptance checks are in the [spec folder](../specs/NOJIRA-usage-metering).

## Fresh submission verification

| Checkpoint | Result |
|---|---|
| Phased packaging | [Checks run before the implementation commits](terminal/packaging-checks.txt) |
| Compose and API | [Build and startup](terminal/submission/compose.txt), [HTTP smoke test](terminal/submission/api-smoke.txt), [rendered OpenAPI](screenshots/submission-openapi.png) |
| Unit and integration tests | [48 passed on PostgreSQL 15.20](terminal/submission/tests.txt) |
| Full seed and concurrent traffic | [Seed count](terminal/submission/seed.txt), [profiles and commands](terminal/submission/load-commands.txt), [post-load reconciliation](terminal/submission/post-load.txt) |
| Final checks | [Review harness, evidence, and source checks](terminal/submission/handoff-checks.txt) |

## Local load test and monitoring verification

The shortcut reused the existing 51-million-event seed with monitoring enabled.
The unit and PostgreSQL integration suite passed 52 tests. Each load invocation
wrote its own result file. The dashboard capture shows the sustained run followed
by a shorter burst.

| Check | Evidence |
|---|---|
| Sustained profile, 60 seconds | [Load driver JSON](terminal/python-live-metrics/sustained.json) |
| Burst profile, 15 seconds | [Load driver JSON](terminal/python-live-metrics/burst.json) |
| Hot-member profile, 8 seconds | [Load driver JSON](terminal/python-live-metrics/hot-member.json) |
| Prometheus scrape and Grafana dashboard | [Endpoint checks](terminal/python-live-metrics/monitoring.txt), [dashboard screenshot](screenshots/python-live-metrics.png) |

## One-command demo verification

Both runs reused the complete 51-million-event seed. The first started the
stack from stopped. The repeat reused the running containers. Each run
accepted 30,000 events and completed 600 reports with zero errors or dropped
requests. The seed progress table still showed 30 days and 51 million seed
events after both runs.

- [First 60-second demo run](terminal/demo-local/first-run.json)
- [Repeat 60-second demo run](terminal/demo-local/repeat-run.json)

## Earlier verification from the source project

| Checkpoint | Purpose | Status and evidence |
|---|---|---|
| Unit and integration tests on PostgreSQL 15 | Verify the minimum major version, tenant boundary, report arithmetic, and retry semantics | Passed. [Terminal output](terminal/test-postgresql-15.txt) |
| Unit and integration tests on PostgreSQL 17 | Run the same behavior tests on a newer major version | Passed. [Terminal output](terminal/test-postgresql-17.txt) |
| Integration setup in Compose | Execute the documented test database setup and pytest commands | Passed. [Terminal output](terminal/test-compose.txt) |
| Offline agent eval harness | Accept a grounded review and reject an unsupported metric | Passed. [Terminal output](terminal/evals.txt) |
| Compose startup | Check one-command setup and readiness | Passed. [Startup](terminal/compose-start.txt), [API smoke test](terminal/compose-api-smoke.txt) |
| OpenAPI reference | Verify the rendered local API surface | Passed. [Terminal output](terminal/openapi.txt), [screenshot](screenshots/openapi.png) |
| Full seed | Count PostgreSQL rows and reconcile the reporting counts | Passed. 51,000,000 generated events and exact raw/report reconciliation. [Terminal output](terminal/seed-50m.txt) |
| Lockfile and style | Verify dependency resolution, lint, and formatting | Passed. [Terminal output](terminal/static-checks.txt) |
| Mixed HTTP traffic | Verify concurrent writes and reads at 120 and 500 events/s | Passed. [Sustained](terminal/load-sustained.json), [burst](terminal/load-burst.json), [commands](terminal/benchmark-commands.txt) |
| Hot-member stress | Exercise concentrated writes with concurrent reports at 10× the offered rates | 1,200 events/s passed. The 5,000 events/s case dropped 72 requests. [Sustained stress](terminal/load-hot-member.json), [burst stress](terminal/load-hot-burst.json), [PostgreSQL waits](terminal/pg-waits-hot-burst.txt) |
| Report query plans | Compare row counts, query execution times, and exact totals | Passed. [Terminal output](terminal/report-query-plans.txt) |
| Seed retry | Re-run a committed day without adding its events again | Passed. Zero new rows and exact post-load reconciliation. [Terminal output](terminal/seed-resume.txt) |
| Project artifact review | Grade evidence cited by an independent review agent | Four cases and eight citation checks passed. The review includes a live report check. [Review](agent-review.json), [terminal output](terminal/agent-review.txt) |
