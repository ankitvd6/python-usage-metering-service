# Advanced Run Guide

Use this guide to run individual services, inspect PostgreSQL, or change the
benchmark workload. The [main README](../README.md) has the submission summary.

## Start locally

Run this from the project folder with Docker and Docker Compose installed.

```sh
docker compose up --build --wait
```

This starts PostgreSQL, creates the schema and demo accounts, and waits for
the API to be ready. Open the [local API reference](http://127.0.0.1:8000/docs).
The Compose credentials are for local development.

## Run the full Docker demo

With Docker and `uv` ready, run this from the project folder.

```sh
./scripts/demo-local.sh
```

This starts the API, PostgreSQL, Prometheus, and Grafana. It seeds
51 million events or reuses the existing seed. Allow about 10 GB for
the first seed. The measured Docker seed took about ten minutes.
The demo offers 500 events/s and 10 reports/s for 60 seconds and
saves a JSON result in `benchmark-results/`.
[Docker Grafana dashboard](http://127.0.0.1:3002/d/python-usage-metering)

## Run the demo without Docker

The native demo runs on macOS and Linux. On a Mac with [Homebrew](https://brew.sh/), install
the tools and add the PostgreSQL 15 binaries to your shell's `PATH`.

```sh
brew install uv postgresql@15 prometheus grafana
export PATH="$(brew --prefix postgresql@15)/bin:$PATH"
export GRAFANA_HOME="$(brew --prefix grafana)/share/grafana"
```

The first command installs the tools. The exports select the PostgreSQL
15 binaries and point Grafana at its Homebrew files. The demo starts the
processes itself. Linux users can put the same tools on `PATH` using their
package manager or the downloads below.
[Homebrew PostgreSQL 15](https://formulae.brew.sh/formula/postgresql@15) ·
[Prometheus](https://prometheus.io/download/) ·
[Grafana](https://grafana.com/grafana/download)

From the project folder, start the full native demo.

```sh
./scripts/demo-native.sh
```

This starts PostgreSQL on port `55433` and FastAPI on port `8000`.
The first run seeds 51 million events. Later runs reuse the seed
in `.native-demo/`. The default test offers 500 events/s and 10 reports/s
for 60 seconds and saves a JSON report in `benchmark-results/`.

To run the verified 30-second workload, use the command below in place
of the default demo. With ten events per batch, 1,100 events/s produces
110 write requests/s. The ten report requests/s bring the total to 120.

```sh
./scripts/demo-native.sh --duration 30 --events-per-second 1100 --reads-per-second 10
```

On a Mac, open a second terminal and run this command to open the live
dashboard.

```sh
open 'http://127.0.0.1:3003/d/python-usage-metering'
```

Native Prometheus listens on port `9093`. When the benchmark finishes,
FastAPI and PostgreSQL stop. Open the **Completed run dashboard** link
printed in the terminal to see the exact test window. Press Ctrl+C in
the demo terminal when you finish reviewing. Later runs can show the
Prometheus samples from the last seven days.

Use `--no-monitoring` to run the benchmark and exit after saving the
report. Allow about 10 GB for the first seed. Set `API_PORT`,
`DATABASE_PORT`, `PROMETHEUS_PORT`, or `GRAFANA_PORT` if a port is in
use. Set `NATIVE_DEMO_DIR` to store the data elsewhere.

## Inspect the local PostgreSQL database

In IntelliJ, open **Database**, then choose **New → Data Source → PostgreSQL**.
Enter the settings below. Download the JDBC driver if IntelliJ prompts you,
then click **Test Connection**. Use the data source's **Read-only** option
for inspection. The demo admin can see all tenants in the local fixture.
[IntelliJ PostgreSQL setup](https://www.jetbrains.com/help/idea/postgresql.html)

| Setting | Native demo | Docker Compose |
|---|---|---|
| Host | `127.0.0.1` | `127.0.0.1` |
| Port | `55433` | `55432` by default |
| Database | `usage_metering` | `usage_metering` |
| User | `usage_admin` | `usage_admin` |
| Password | `usage-admin-local` | `usage-admin-local` |

If you set `DATABASE_PORT`, use that port in IntelliJ. The native and
Docker instances keep separate data. In either database, this query
shows sample usage events for tenant 1.

```sql
SELECT tenant_id, member_id, occurred_at, metric_id, quantity
FROM public.usage_events
WHERE tenant_id = 1
LIMIT 10;
```

To inspect the native database after the benchmark, run this from the
project folder. It starts just PostgreSQL with the existing demo data.

```sh
pg_ctl -D .native-demo/postgres -l .native-demo/postgres.log -w start \
  -o '-h 127.0.0.1 -p 55433 -c unix_socket_directories='
```

When you finish querying, stop that instance and keep the data on disk.

```sh
pg_ctl -D .native-demo/postgres -m fast -w stop
```

## Run tests locally

With Docker Compose and `uv` installed, run:

```sh
./scripts/test-local.sh
```

This starts PostgreSQL, prepares the separate `usage_test` database, and
runs all unit and PostgreSQL integration tests. You can repeat it to run
the suite again. See the [verification guide](verification.md) for
unit-only tests and database version checks.

## Run the load test locally

Start the service and follow the [seed command](load-testing.md#prepare-the-database-once)
once. Then run:

```sh
./scripts/load-test-local.sh
```

This sends concurrent reads and writes and saves the results in
`benchmark-results/`. See the [local load test guide](load-testing.md)
for workload profiles and overrides.

## Run a custom load test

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

## Watch live metrics

Start FastAPI, PostgreSQL, Prometheus, and Grafana together.

```sh
docker compose -f compose.yaml -f compose.observability.yaml up --build --wait
```

Open the [local Grafana dashboard](http://127.0.0.1:3002/d/python-usage-metering)
while the load test runs. The [metrics guide](live-metrics.md) explains
the throughput, p95 response time, and error charts. FastAPI exports
`usage_http_requests_total`, `usage_http_request_duration_seconds`, and
`usage_events_total`.

## Try the API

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

## Design and review notes

The [specification](../specs/NOJIRA-usage-metering/spec.md) defines the API and data rules.
The [project principles](../.specify/memory/constitution.md) explain how we balance
readability and correctness. Each commit groups one step of the assignment handoff.
