# Python Usage Metering Service

A FastAPI and PostgreSQL service that records usage events and lets
each tenant query its own totals.

## Setup instructions

1. Install and start Docker with Compose. [Docker Desktop for Mac](https://docs.docker.com/desktop/setup/install/mac-install/) · [Other platforms](https://docs.docker.com/desktop/)
2. Clone or download this repository, then open its folder in a terminal.
   Start the API and database with this command.

   ```sh
   docker compose up --build --wait
   ```

   Open the [API docs](http://127.0.0.1:8000/docs) when startup finishes.
3. For the full benchmark demo, [install uv](https://docs.astral.sh/uv/getting-started/installation/)
   and run this from the same folder.

   ```sh
   ./scripts/demo-local.sh
   ```

   The first run seeds 51 million events. Allow about 10 minutes and
   10 GB of free space. Later runs reuse the seed. Watch the one-minute
   run in [Grafana](http://127.0.0.1:3002/d/python-usage-metering).

For [setup without Docker](docs/advanced-run-guide.md#run-the-demo-without-docker),
[IntelliJ database access](docs/advanced-run-guide.md#inspect-the-local-postgresql-database),
tests, and custom workloads, see the [Advanced Run Guide](docs/advanced-run-guide.md).

## Key decisions

- The API accepts batched events. PostgreSQL keys events by tenant and UUID,
  so identical retries count once and conflicting retries reject the batch.
- A single transaction stores new events and updates daily totals. Reports
  read those totals as soon as the write commits.
- Report tokens bind callers to a tenant and role. PostgreSQL row policies
  enforce the same tenant boundary.

See the [design and business flow](docs/design.md) and the
[design and review notes](docs/advanced-run-guide.md#design-and-review-notes).

## Numbers measured

I tested concurrent reads and writes on **51 million seeded events across
11,000 tenants** in Docker Compose on an Apple M2 Pro with PostgreSQL 15.20.
The p95 figures include time in the load driver's queue and the HTTP
round trip.

| Case | Duration | Events/s achieved | Reports/s achieved | Write p95 | Report p95 | Result |
|---|---:|---:|---:|---:|---:|---|
| [Sustained load](evidence/terminal/benchmark-suite/sustained.json) | 60 s | 120 | 10 | 33.95 ms | 33.31 ms | Passed |
| [Burst load](evidence/terminal/benchmark-suite/burst.json) | 30 s | 500 | 10 | 33.25 ms | 37.43 ms | Passed |
| [Hot-member load](evidence/terminal/benchmark-suite/hot-member.json) | 30 s | 1,200 | 100 | 225.17 ms | 229.46 ms | Passed |
| [Hot-member saturation](evidence/terminal/benchmark-suite/hot-member-saturation.json) | 120 s | 3,565.56 | 99.71 | 851.13 ms | 166.73 ms | Missed target |

At 5,000 offered events/s to one member, the driver dropped 17,088 write
batches before sending them. Every request sent succeeded. PostgreSQL's
raw and daily event counts agreed at **52,323,791** after the suite.
[Performance report](docs/performance.md) · [Verification evidence](evidence/checkpoints.md)

### Growth limits and extra time

The first observed limit was write throughput for one busy member.
Concurrent writes updated the same daily totals rows, and PostgreSQL
recorded transaction lock waits. At 510 million events, a larger index
and more transaction log writes would likely put pressure on the
single PostgreSQL writer. That scale is an estimate.

With more time, I'd run a multi-hour test on a 510-million-event fixture
with a separate load generator and measure locks, log flushes, and
connection pool waits. [Design follow-ups](docs/design.md#with-more-time)
