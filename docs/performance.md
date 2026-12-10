# Performance results

## Benchmark setup

FastAPI and PostgreSQL 15.20 ran in Docker Compose with Prometheus and
Grafana enabled. The load driver ran on the same Apple M2 Pro host with
32 GiB of RAM. The four cases ran in sequence after an eight-second
warm-up.

The existing fixture contained **51 million events over 30 UTC days**
across 10,000 personal tenants and 1,000 organizations. Every case used
the same exclusive report end date of December 10, 2026. The report
traffic queried those historical totals while writes added new events.
The driver used batches of ten, eight write workers, eight read workers,
and a queue of 200 requests per traffic group. The
[benchmark method](benchmark-method.md) describes the report mix and
pass criteria. [Environment](../evidence/terminal/benchmark-suite/setup.txt) ·
[Commands](../evidence/terminal/benchmark-suite/commands.txt)

## Concurrent HTTP results

| Case | Duration | Offered events/s | Offered reports/s | Achieved events/s | Achieved reports/s | Write p95 | Report p95 | Write batches dropped | Result |
|---|---:|---:|---:|---:|---:|---:|---:|---:|---|
| [Sustained load](../evidence/terminal/benchmark-suite/sustained.json) | 60 s | 120 | 10 | 120 | 10 | 33.95 ms | 33.31 ms | 0 | Passed |
| [Burst load](../evidence/terminal/benchmark-suite/burst.json) | 30 s | 500 | 10 | 500 | 10 | 33.25 ms | 37.43 ms | 0 | Passed |
| [Hot-member load](../evidence/terminal/benchmark-suite/hot-member.json) | 30 s | 1,200 | 100 | 1,200 | 100 | 225.17 ms | 229.46 ms | 0 | Passed |
| [Hot-member saturation](../evidence/terminal/benchmark-suite/hot-member-saturation.json) | 120 s | 5,000 | 100 | 3,565.56 | 99.71 | 851.13 ms | 166.73 ms | 17,088 | Missed target |

All HTTP requests sent by the driver succeeded, and the driver dropped
zero report requests. Achieved throughput includes the time needed to
finish queued requests. The p95 values include client queue time and
the HTTP round trip.

Across the four cases, the API accepted **487,320 new events**.
Prometheus recorded **488,280** including the **960**
warm-up events. The seed still showed 30 completed days and 51 million
historical events. A PostgreSQL count after the run matched
**52,323,791** raw events with the same total in daily usage.
The verification index links the
[run evidence](../evidence/checkpoints.md#four-case-benchmark-verification).
The local unit and PostgreSQL integration suite passed **55 tests**.
[Test output](../evidence/terminal/benchmark-suite/tests.txt)

## Why the reports are fast

For organization 10001 over the 30-day seed window, PostgreSQL summed 4,500
daily total rows in **1.159 ms**. The raw-event query summed 67,500 matching
events in **48.004 ms** and filtered out 194,550 rows for the same tenant
outside the report's dates. The raw index supports deduplication and tenant
lookup. The daily index also narrows the scan by date. The queries returned
the same counts and quantities for all three metrics. These are execution
times for one PostgreSQL plan comparison on this dataset.
[Query plans and reconciliation](../evidence/terminal/report-query-plans.txt)

## Where writes saturate

In the hot-member saturation case, the driver offered 5,000 events/s
to one member. The service accepted **3,565.56 events/s** and
completed **99.71 reports/s**. The driver's write queue filled.
When the queue was full, the driver dropped the next scheduled write
batch before making an HTTP request. Those batches contained
**170,880 events** in total.

PostgreSQL samples captured transaction lock waits. Concurrent writes
for the same member, day, and metric update the same totals row.
Those updates can wait for another transaction to commit. The samples
show contention during the run. Measuring a separate load generator
and timing each layer would help quantify what limits throughput.
[PostgreSQL wait samples](../evidence/terminal/benchmark-suite/postgres-waits.txt)

## First likely limit at 10× data

At 510 million events, the measured 6.81 GiB layout projects to
roughly 68 GiB before transaction logs and temporary files. This is a
storage estimate from the earlier native run, and the load tests used
the 51-million-event fixture. [Size measurements](../evidence/terminal/seed-50m.txt)

With writes spread across tenants, the PostgreSQL write path would
likely hit its limit first as the event index grows and commits
generate more write-ahead log traffic. With writes concentrated on
one member, contention on the daily totals can limit throughput
earlier. Report queries read daily totals over bounded date ranges.

With more time, test a 510-million-event fixture with a separate
load generator. Measure write-ahead log throughput, transaction lock
duration, cache misses, and connection pool wait time.

## Earlier measurements

The [verification index](../evidence/checkpoints.md) retains the
original submission runs, the one-command demo checks, earlier stress
reruns, and the native PostgreSQL measurements. Use the four cases
above for the current comparison.
