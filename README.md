# Python Usage Metering Service

## Run the demo

With Docker running and `uv` installed, run this from the project folder.

```sh
./scripts/demo-local.sh
```

This starts FastAPI, PostgreSQL, Prometheus, and Grafana. The first run
seeds 51 million events. The recorded seed took about 10 minutes. Later runs
reuse the seed. The test offers **500 events/s and 10 report requests/s for
60 seconds**. Watch the [Grafana dashboard](http://127.0.0.1:3002/d/python-usage-metering)
and find each run's JSON result in `benchmark-results/`.

For a Docker-free demo, use the [native PostgreSQL command](#run-the-demo-without-docker).

For submission review, see the [design decisions](docs/design.md),
[measured results](#measured-results), and [growth limits](#growth-limits-and-next-steps).

## Tell us

### How you know it's fast
 - I am emitting metrics from my FastAPI server. Some of the key metrics I am emitting are Total duration to complete the request (`usage_http_request_duration_seconds`), number of incoming requests (`usage_http_requests_total`), events written in DB per seconds or say writes/sec (`usage_events_total`)

### What would break first if traffic and data grew 10×
 - Write throughput is the first likely limit. When I increased load, concurrent writes updated the same row in DB, started capturing the row lock and increasing wait time. With writes spread across different data rows things will improve.

### Numbers you measured
I seeded **~51 million usage events across 11,000 tenants** and ran concurrent writes and reports through FastAPI. The API and PostgreSQL 15 ran in Docker (Docker on Rancher in Macbook Pro M2 machine)

Achieved different loads variations write load of 120/s, 500/s, 1,200/s and 3,500/s and recorded the P95 response times during each case

## Advanced Run Guide

Follow these steps when you want to run individual parts of the project,
change the workload, or review the implementation.

The SaaS backend records completed work. Personal account owners can read
their totals. Organization administrators can also read totals by member.
The service uses FastAPI, Python 3.12, and PostgreSQL 15 or later.

### Start locally

Run this from the project folder with Docker and Docker Compose installed.

```sh
docker compose up --build --wait
```

This starts PostgreSQL, creates the schema and demo accounts, and waits for
the API to be ready. Open the [local API reference](http://127.0.0.1:8000/docs).
The Compose credentials are for local development.

### Run the demo without Docker

On macOS or Linux, install `uv` and put the PostgreSQL 15+ server and
client tools (`initdb`, `pg_ctl`, `psql`), `prometheus`, and `grafana`
on your `PATH`. Run this from the project folder to start the native stack.

```sh
./scripts/demo-native.sh
```

The script starts PostgreSQL on port `55433` and FastAPI on port
`8000`. The first run seeds 51 million events. Later runs reuse the seed
in `.native-demo/`. The default test offers 500 events/s and 10 reports/s
for 60 seconds and saves a JSON report in `benchmark-results/`.

Open the [native Grafana dashboard](http://127.0.0.1:3003/d/python-usage-metering)
to watch the workload. Native Prometheus listens on port `9093`.
After the benchmark, FastAPI and PostgreSQL stop. The terminal prints a
dashboard link pinned to the run. Press Ctrl+C when you finish reviewing
the charts. The next demo can display the saved Prometheus samples from
the last seven days.

To run a 30-second test at 120 HTTP requests/s, offer 1,100 events/s in
batches of ten and send 10 report requests/s.

```sh
./scripts/demo-native.sh --duration 30 --events-per-second 1100 --reads-per-second 10
```

Use `--no-monitoring` to run the same benchmark and exit automatically
after saving the report. Allow about 10 GB for the first seed. Set
`API_PORT`, `DATABASE_PORT`, `PROMETHEUS_PORT`, or `GRAFANA_PORT` if a
port is in use. Set `NATIVE_DEMO_DIR` to store the data elsewhere. If the
script cannot find Grafana's installation directory, set `GRAFANA_HOME`
to the directory containing `conf/defaults.ini`.
[PostgreSQL downloads](https://www.postgresql.org/download/) ·
[Prometheus downloads](https://prometheus.io/download/) ·
[Grafana downloads](https://grafana.com/grafana/download)

### Run tests locally

With Docker Compose and `uv` installed, run:

```sh
./scripts/test-local.sh
```

This starts PostgreSQL, prepares the separate `usage_test` database, and
runs all unit and PostgreSQL integration tests. You can repeat it to run
the suite again. See the [verification guide](docs/verification.md) for
unit-only tests and database version checks.

### Run the load test locally

Start the service and follow the [seed command](docs/load-testing.md#prepare-the-database-once)
once. Then run:

```sh
./scripts/load-test-local.sh
```

This sends concurrent reads and writes and saves the results in
`benchmark-results/`. See the [local load test guide](docs/load-testing.md)
for workload profiles and overrides.

### Run a custom load test

This offers 1,000 events and 10 report requests per second for one minute.
The `sustained` profile spreads writes across tenants and members.

```sh
./scripts/load-test-local.sh \
  --profile sustained \
  --events-per-second 1000 \
  --reads-per-second 10 \
  --duration 60 \
  --write-workers 16 \
  --read-workers 8
```

- `--events-per-second` and `--reads-per-second` set the offered rates.
  With the default batch of 10 events, 1,000 events/s means about 100 write
  requests/s.
- `--duration` sets the traffic window in seconds. Use `600` for ten minutes.
- `--write-workers` and `--read-workers` set how many requests of each type
  the load driver can handle at once. The workers are asynchronous tasks.
- Use `--profile hot-member` to send all writes to one member. For an older
  seed, set `--report-end-date` to the day after the last seeded UTC day.

Run `./scripts/load-test-local.sh --help` to list all options.

### Watch live metrics

Start FastAPI, PostgreSQL, Prometheus, and Grafana together.

```sh
docker compose -f compose.yaml -f compose.observability.yaml up --build --wait
```

Open the [local Grafana dashboard](http://127.0.0.1:3002/d/python-usage-metering)
while the load test runs. The [metrics guide](docs/live-metrics.md) explains
the throughput, p95 response time, and error charts.

### Try the API

```sh
curl -fsS -X POST http://127.0.0.1:8000/v1/tenants/1/events \
  -H 'Authorization: Bearer demo-ingest-token' \
  -H 'Content-Type: application/json' \
  --data '{"events":[{"event_id":"7d465c55-8531-4cb5-b052-718e07c0817d","member_id":1,"occurred_at":"2026-12-09T08:00:00Z","metric":"api_requests","quantity":3}]}'
```

This submits one completed event. Repeat the command to verify that a replay
returns `"accepted":0` and `"duplicates":1`.

```sh
curl -fsS 'http://127.0.0.1:8000/v1/tenants/1/usage?start_date=2026-12-09&end_date=2026-12-10' \
  -H 'Authorization: Bearer demo-personal-token'
```

This reads the personal tenant's total for one UTC day. Tenant `10001` uses
`demo-org-token` for its total and member reports. The end date is exclusive.

### Key decisions

- PostgreSQL gives each tenant and event UUID one durable record. The service
  counts an identical retry once and rejects a changed payload for the same ID.
- The service saves new events and updates the daily totals in one transaction.
  Reports sum those stored totals. Successful writes are visible immediately
  to the next report.
- A report token fixes the tenant and role. PostgreSQL also restricts the
  runtime connection to the request tenant.
- The HTTP API accepts 1–500 events per write and 1–31 UTC days per report.

Read the [design and business flow](docs/design.md), [verification commands](docs/verification.md),
and [benchmark method](docs/benchmark-method.md).

### Measured results

One local benchmark session used **51 million seeded events across 11,000
tenants** on PostgreSQL 15.20. The unit and PostgreSQL integration suite
passed **55 tests** during that benchmark verification.

| Case | Duration | Events/s achieved | Reports/s achieved | Write p95 | Report p95 | Result |
|---|---:|---:|---:|---:|---:|---|
| [Sustained load](evidence/terminal/benchmark-suite/sustained.json) | 60 s | 120 | 10 | 33.95 ms | 33.31 ms | Passed |
| [Burst load](evidence/terminal/benchmark-suite/burst.json) | 30 s | 500 | 10 | 33.25 ms | 37.43 ms | Passed |
| [Hot-member load](evidence/terminal/benchmark-suite/hot-member.json) | 30 s | 1,200 | 100 | 225.17 ms | 229.46 ms | Passed |
| [Hot-member saturation](evidence/terminal/benchmark-suite/hot-member-saturation.json) | 120 s | 3,565.56 | 99.71 | 851.13 ms | 166.73 ms | Missed target |

The hot-member saturation case offered 5,000 events/s. The load driver
dropped 17,088 write batches before sending them. Every request
the driver sent succeeded. The p95 figures include time in the driver's
queue.

The [performance report](docs/performance.md) describes the test setup and
query plans. The [verification index](evidence/checkpoints.md) links to
the raw results and earlier runs.

### Growth limits and next steps

The first observed limit was write throughput for one busy member.
Concurrent transactions updated the same rows and PostgreSQL
recorded transaction lock waits. With traffic spread across tenants and
510 million events, the expected first limit is PostgreSQL write
throughput as the event index grows and commits generate more transaction
log traffic. The 510-million-event case is an estimate.
[Performance analysis](docs/performance.md#first-likely-limit-at-10-data)

With more time, I would run a multi-hour test on a 510-million-event
fixture with a separate load generator and measure lock waits, log flushes,
and connection pool waits. For production, I would connect the SaaS identity
provider and verify delivery lag through the producer's outbox.
[Design follow-ups](docs/design.md#with-more-time)

### Design and review notes

The [specification](specs/NOJIRA-usage-metering/spec.md) defines the API and data rules.
The [project principles](.specify/memory/constitution.md) explain how we balance
readability and correctness. Each commit groups one step of the assignment handoff.
