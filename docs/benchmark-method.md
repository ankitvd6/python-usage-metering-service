# Benchmark method

Run the tests against a dedicated local database. The seed writes synthetic
data into the reserved tenant range 1 through 11000. The HTTP benchmark adds
new events on every run. Keep the seed and benchmark logs beside each other.

## Dataset

Use the service's PostgreSQL schema and its database-owner connection. Set
`USAGE_ADMIN_DATABASE_URL` to the owner connection string for the local test
database. Run this command from the project root with its Python dependencies
installed:

```sh
python -m tools.seed --end-date 2026-12-10
```

This creates 30 complete days before the specified UTC date. The default
dataset has 51 million events. It includes 10,000 personal tenants and 1,000
organizations. Organization membership varies from 10 to 100 people. Personal
accounts have one member. The generator uses five organization activity tiers,
four personal tiers, a UTC business-hours peak, and three metrics with
different units and quantities.

Each day commits in one transaction. Its progress record commits with the raw
events and report totals. Repeat the same command after an interruption to skip
days that committed. After all days finish, the command updates PostgreSQL
planner statistics and checks that the stored events and report counts agree.
The output includes the exact counts, database size, table and index sizes, and
PostgreSQL durability settings.

Add `--days 1` to make a shorter smoke seed. Use a fixed `--end-date` for
comparisons. Keep the host, database settings, day range, and traffic profile
fixed when repeating a measurement.

## Concurrent HTTP traffic

Run the cases one at a time against the same seeded database. Set
`API_PORT` if the local API uses a port other than 8000. Use the day
after the last seeded UTC day as the exclusive report end date. The
commands below pin that date to the recorded seed. Change it for a
different seed. The driver offers write and read traffic independently.

```sh
./scripts/load-test-local.sh --profile sustained --duration 8 --report-end-date 2026-12-10
./scripts/load-test-local.sh --profile sustained --report-end-date 2026-12-10
./scripts/load-test-local.sh --profile burst --report-end-date 2026-12-10
./scripts/load-test-local.sh --profile hot-member --report-end-date 2026-12-10
./scripts/load-test-local.sh --profile hot-member --events-per-second 5000 --duration 120 --report-end-date 2026-12-10
```

The first command warms up the service. The other four commands run these
cases in order.

| Case | Duration | Offered events/s | Offered reports/s | Write distribution |
|---|---:|---:|---:|---|
| Sustained load | 60 s | 120 | 10 | Spread across tenants and members |
| Burst load | 30 s | 500 | 10 | Spread across tenants and members |
| Hot-member load | 30 s | 1,200 | 100 | One member of one organization |
| Hot-member saturation | 120 s | 5,000 | 100 | One member of one organization |

The hot-member load case offers 10 times the sustained write and report
rates. The saturation case offers more writes to the same member and
uses the same report rate to show where the service falls behind.

Each write request carries up to ten events. The spread profile directs
40% of requests to one organization across several members and spreads
the rest across personal and organization accounts. The report mix is
40% personal seven-day totals, 40% organization seven-day totals, and
20% 30-day organization reports grouped by member. All requests go
through FastAPI with separate credentials for writes and reports.

## What the result shows

- **Offered traffic** is the work the benchmark attempts to schedule. Each
  traffic group has a bounded client queue. The result counts requests that
  the queue could not accept.
- **Achieved traffic** is the successful work divided by elapsed time, including
  the time needed to finish queued requests. A write counts only after the API
  confirms the expected number of new events.
- **Peak in-flight requests** counts the highest number of simultaneous HTTP
  operations in each client traffic group. The mixed peak counts overlapping
  requests while at least one read and one write are in progress.
- **Latency** runs from the planned arrival time to the validated response. It
  includes waiting in the client queue. The result reports p50, p95, and p99 for
  successful requests, with a separate error count. A p95 of 20 ms means that
  at least 95% of successful requests finished within 20 ms.
- **Pass criteria** require all requests to succeed, all writes to acknowledge
  every offered event, request overlap, and zero client queue drops. The default p95 limits are
  500 ms for writes and 250 ms for reports. These are benchmark targets for this
  assignment.

Record the PostgreSQL version, the machine, the dataset size, and the exact
commands with each result. Warm caches and a same-host HTTP client can affect
the results. Run a separate experiment to measure network latency, cold
starts, long-running database maintenance, or sustained throughput at a higher
rate.

## Compare the report plans

```sh
USAGE_DATABASE_URL=postgresql://usage_demo_app:usage-app-local@127.0.0.1:55432/usage_metering \
uv run python -m tools.compare_report --tenant-id 10001 \
  --start-date 2026-11-09 --end-date 2026-12-09
```

This runs PostgreSQL's `EXPLAIN (ANALYZE, BUFFERS)` for the service's daily
totals query and a raw-event query for the same report. It checks that the
quantities and event counts agree. Compare the rows scanned and execution
times for this tenant and range. Run it after the timed HTTP tests.
