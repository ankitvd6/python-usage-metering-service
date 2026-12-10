# Performance results

## Earlier native PostgreSQL run

## Dataset and environment

The seed created **51,000,000 synthetic events** over 30 complete UTC days from
9 November through 8 December 2026. The data covered 10,000 personal tenants,
1,000 organizations, and 60,000 tenant-member pairs. The seeder took 960 seconds
with verification. An earlier HTTP smoke test added 360 events. PostgreSQL
counted **51,000,360 raw rows** and **51,000,360 events in daily totals** before
the timed tests. [Seed output](../evidence/terminal/seed-50m.txt)

The database occupied **6.81 GiB**. The raw event table and its unique index
occupied 6.14 GiB. The daily totals and their indexes occupied 0.66 GiB for
5.36 million rows. These figures exclude the transaction log and temporary
storage. [Size measurements](../evidence/terminal/seed-50m.txt)

The load generator, one Uvicorn process, and native PostgreSQL 15.20 ran on
the same Apple M2 Pro machine with 32 GB RAM. The API used a pool of up to 16
connections. PostgreSQL used 512 MiB of shared buffers, with `fsync` and
`synchronous_commit` enabled. Compose startup was verified separately.
The synthetic dataset varies tenant size, workload, time of day, and metric
mix. Each day has the same total event count.

## Concurrent HTTP measurements

Each write request contained ten events. The load driver sent reports
and writes independently. Its default report mix used personal seven-day
totals, organization seven-day totals, and organization member reports
covering 30 days. The measurement includes queueing time. The figures
below are from a five-second warm-up followed by one run per profile.

| Workload | Duration | Achieved events/s | Achieved reports/s | Write p95 | Report p95 | Peak mixed requests | Result |
|---|---:|---:|---:|---:|---:|---:|---|
| [Sustained](../evidence/terminal/load-sustained.json) | 60 s | 120 | 10 | 29.68 ms | 29.19 ms | 8 | Passed |
| [Burst](../evidence/terminal/load-burst.json) | 30 s | 500 | 10 | 27.41 ms | 30.76 ms | 8 | Passed |
| [Hot member at 10× sustained rates](../evidence/terminal/load-hot-member.json) | 30 s | 1,200 | 100 | 29.89 ms | 32.95 ms | 16 | Passed |
| [Hot member at 10× burst rate](../evidence/terminal/load-hot-burst.json) | 30 s | 4,970.48 | 99.89 | 422.14 ms | 80.61 ms | 16 | Missed the 5,000 events/s target |

The first three runs had zero request errors and zero queue drops. The
driver rejected 72 write requests before sending them in the last run,
which represents 720 events. There were zero report drops and zero HTTP
errors. The last run's write p99 was 454.63 ms.
[Benchmark commands](../evidence/terminal/benchmark-commands.txt)

## Why the reports are fast

For organization 10001 over the 30-day seed window, PostgreSQL summed 4,500
daily total rows in **1.159 ms**. The raw-event query summed 67,500 matching
events in **48.004 ms** and filtered out 194,550 rows for the same tenant
outside the report's dates. The raw index supports deduplication and tenant
lookup. The daily index also narrows the scan by date. The queries returned
the same counts and quantities for all three metrics. These are execution
times for one PostgreSQL plan comparison on this dataset.
[Query plans and reconciliation](../evidence/terminal/report-query-plans.txt)

## First limit at 10× traffic and data

The first limit observed was write throughput for one busy member.
At 5,000 offered events/s, write p95 rose above 400 ms and the load driver's
bounded write queue filled. Reports continued to serve almost 100 requests/s.
PostgreSQL samples caught transaction lock waits and writes to the transaction
log during the run. Both are consistent with pressure on the single write
path. A separate load generator and per-layer timing would help isolate the limit.
[Wait samples](../evidence/terminal/pg-waits-hot-burst.txt)

At 510 million events, a similar storage layout would occupy roughly 68 GiB
before the transaction log and temporary files. With traffic spread across
tenants, the first likely limit is still the PostgreSQL writer. It has to
maintain a bigger event index and flush its transaction log while requests
compete for cached pages. At high traffic concentrated on one member, the
daily row updates can also serialize. Report date windows keep report scans
bounded, and the daily rows grow with the number of active members and
metrics rather than with events per member.

The traffic stress tests used the 51-million-event fixture. The 510-million-
event estimate needs a larger run. Measure transaction-log throughput,
write lock duration, cache misses, and pool wait times during that run.

After all load runs, PostgreSQL counted 51,208,440 raw and reported
events, which matches the successful write acknowledgments plus the
pre-test count. A seed retry added zero rows for its committed day.
[Post-load reconciliation](../evidence/terminal/seed-resume.txt)


## Fresh Compose run from the submission checkout

The service and PostgreSQL 15.20 ran together in Docker Compose on the same
host as the HTTP driver. The seed created 51 million events for the 30 UTC
days ending before 10 December 2026. PostgreSQL counted **51,000,001**
raw and reported events before load and **51,161,871** after load. The
increase matches the API acknowledgments from all profiles, including warm-up.

| Workload | Events/s achieved | Reports/s achieved | Write p95 | Report p95 | Result |
|---|---:|---:|---:|---:|---|
| Sustained | 120 | 10 | 34.95 ms | 34.52 ms | Passed |
| Burst | 500 | 10 | 34.75 ms | 40.19 ms | Passed |
| One busy member | 1,200 | 100 | 34.80 ms | 38.36 ms | Passed |
| One busy member, burst | 3,385.1 | 98.87 | 735.15 ms | 136.70 ms | Missed target |

The 5,000-events/s stress profile recorded 4,729 dropped write batches and 0 request errors. These are measurements from one local run.
[Seed](../evidence/terminal/submission/seed.txt) ·
[Load profiles](../evidence/terminal/submission/load-commands.txt) ·
[Post-load count](../evidence/terminal/submission/post-load.txt)
