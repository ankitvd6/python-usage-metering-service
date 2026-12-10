# Local load testing

Start FastAPI and PostgreSQL before running the load test. See the
[local startup command](advanced-run-guide.md#start-locally).

## Prepare the database once

Use Docker Compose and `uv` from the project folder. Seed 30 complete UTC
days ending yesterday. This creates 51 million synthetic events on a fresh
database. Wait for the seed to print its verification result.

```sh
USAGE_ADMIN_DATABASE_URL="postgresql://usage_admin:usage-admin-local@127.0.0.1:${DATABASE_PORT:-55432}/usage_metering" \
  uv run --locked --python 3.12 python -m tools.seed
```

Add `--days 1` for a smaller dataset of 1.7 million events on a fresh
database. The seeder supports 1–90 complete UTC days per invocation. It
reuses completed seed days. A normal Docker restart keeps the seed and
load-test writes in the named PostgreSQL volume. A smaller seed option
adds or reuses days. It leaves existing days in place.

## Run and tune the workload

```sh
./scripts/load-test-local.sh
```

This sends writes and queries in parallel with the sustained profile. The
script first checks API readiness and reads each of the three report types
to verify that the selected report window has data. If the seed is older,
pass `--report-end-date YYYY-MM-DD` with the day after its last seeded UTC
day. That date is exclusive.

| Profile | Duration | New events/s | Reports/s | Write distribution |
|---|---:|---:|---:|---|
| `sustained` | 60 s | 120 | 10 | Many tenants and members |
| `burst` | 30 s | 500 | 10 | Many tenants and members |
| `hot-member` | 30 s | 1,200 | 100 | One member of one organization |

```sh
./scripts/load-test-local.sh --profile burst --duration 45 --events-per-second 300 --reads-per-second 20
```

This runs for 45 seconds and offers 13,500 new events and 900 reads.
Duration controls how long the test schedules traffic. Rate controls how
much traffic the test offers each second. The driver then waits for
queued requests to finish. The seed provides historical rows for reads.
Use `--help` to see the other options, including batch size and worker counts.

The [benchmark method](benchmark-method.md#concurrent-http-traffic) shows all
four measured cases, including the two-minute hot-member saturation run.

You can repeat runs without reseeding. Each event uses a fresh UUID and the
API checks that the full batch was accepted. Writes stay in PostgreSQL.
Each completed run prints a JSON report and saves it to a new file in
`benchmark-results/`. A run that misses its targets still saves its report
and exits with a nonzero status. Run one test at a time when comparing
results. Concurrent tests share the API and database.
