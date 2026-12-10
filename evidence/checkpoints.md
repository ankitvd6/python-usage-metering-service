# Verification checkpoints

The four-case benchmark is the current performance check. Earlier runs
remain available for comparison. The project uses GitHub Spec Kit v1.4.9. The requirements
and acceptance checks are in the [spec folder](../specs/NOJIRA-usage-metering).

## Four-case benchmark verification

| Checkpoint | Evidence |
|---|---|
| Environment, seed, and run order | [Environment](terminal/benchmark-suite/setup.txt), [commands](terminal/benchmark-suite/commands.txt), [exit statuses](terminal/benchmark-suite/status.txt) |
| Warm-up | [Warm-up result](terminal/benchmark-suite/warmup.json) |
| Sustained load | [60-second result](terminal/benchmark-suite/sustained.json) |
| Burst load | [30-second result](terminal/benchmark-suite/burst.json) |
| Hot-member load | [30-second result](terminal/benchmark-suite/hot-member.json) |
| Hot-member saturation | [120-second result](terminal/benchmark-suite/hot-member-saturation.json), [PostgreSQL waits](terminal/benchmark-suite/postgres-waits.txt) |
| Event reconciliation | [Counters before](terminal/benchmark-suite/events-before.txt), [counters after](terminal/benchmark-suite/events-after.txt), [seed after](terminal/benchmark-suite/seed-after.txt), [raw and daily counts](terminal/benchmark-suite/database-after.json) |
| Unit and PostgreSQL integration tests | [55 passed](terminal/benchmark-suite/tests.txt) |
| Agent eval reference cases | [Eval output](terminal/benchmark-suite/evals.txt) |

## Native monitoring verification

The native demo reused the 51-million-event seed on PostgreSQL 15.20.
It ran 110 write requests/s and 10 report requests/s for 30 seconds.
Grafana showed 33,000 accepted events after FastAPI stopped. The load
driver completed 3,300 writes and 300 report requests with zero drops
or errors. [Load report](terminal/native-monitoring/load.json) ·
[Completed dashboard](screenshots/native-monitoring.png)

## Original submission verification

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

## Hot-member stress rerun

| Check | Evidence |
|---|---|
| Seed count and PostgreSQL version | [Setup](terminal/python-stress-rerun/setup.txt) |
| 5,000 events/s and 100 reports/s for 30 seconds | [Load report](terminal/python-stress-rerun/hot-member-30s.json), [PostgreSQL wait samples](terminal/python-stress-rerun/postgres-waits-30s.txt) |
| Same offered rates for 120 seconds | [Load report](terminal/python-stress-rerun/hot-member-120s.json), [PostgreSQL wait samples](terminal/python-stress-rerun/postgres-waits-120s.txt) |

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
