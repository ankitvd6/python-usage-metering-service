"""Load reproducible benchmark fixtures into a local PostgreSQL database."""

import argparse
import json
import os
from datetime import UTC, date, datetime, timedelta
from time import perf_counter

import psycopg
from psycopg.rows import dict_row

CREATE_PROGRESS_TABLE = """
CREATE TABLE IF NOT EXISTS benchmark_seed_days (
    usage_date date PRIMARY KEY,
    inserted_events bigint NOT NULL
)
"""

CREATE_PERSONAL_TENANTS = """
INSERT INTO tenants (tenant_id, account_kind)
SELECT tenant_id, 'personal'
FROM generate_series(1, 10000) AS personal(tenant_id)
ON CONFLICT (tenant_id) DO NOTHING
"""

CREATE_ORGANIZATIONS = """
INSERT INTO tenants (tenant_id, account_kind)
SELECT tenant_id, 'organization'
FROM generate_series(10001, 11000) AS organization(tenant_id)
ON CONFLICT (tenant_id) DO NOTHING
"""

CREATE_PERSONAL_MEMBERS = """
INSERT INTO tenant_members (tenant_id, member_id)
SELECT tenant_id, 1
FROM tenants
WHERE tenant_id BETWEEN 1 AND 10000
ON CONFLICT (tenant_id, member_id) DO NOTHING
"""

CREATE_ORGANIZATION_MEMBERS = """
INSERT INTO tenant_members (tenant_id, member_id)
SELECT tenant_id, member_id
FROM tenants
CROSS JOIN LATERAL generate_series(
    1, (ARRAY[50, 10, 100, 25, 65])[1 + (tenant_id - 10001) % 5]
) AS members(member_id)
WHERE tenant_id BETWEEN 10001 AND 11000
ON CONFLICT (tenant_id, member_id) DO NOTHING
"""

SEED_ONE_DAY = """
WITH seed_day AS (
    SELECT %s::date AS usage_date
),
seed_members AS (
    SELECT tenant_id, member_id,
           CASE WHEN tenant_id <= 10000
                THEN (ARRAY[5, 12, 23, 40])[1 + (tenant_id - 1) %% 4]
                ELSE (ARRAY[45, 12, 22, 34, 37])[1 + ((tenant_id - 10001) / 5) %% 5]
           END AS daily_event_count
    FROM tenant_members
    WHERE (tenant_id BETWEEN 1 AND 10000 AND member_id = 1)
       OR (tenant_id BETWEEN 10001 AND 11000
           AND member_id BETWEEN 1 AND (ARRAY[50, 10, 100, 25, 65])[1 + (tenant_id - 10001) %% 5])
),
numbered_events AS (
    SELECT tenant_id, member_id, usage_date, event_number,
           (tenant_id * 15485863::bigint + member_id * 13007 + event_number * 7919
            + (usage_date - date '2000-01-01') * 4231::bigint) %% 2147483647 AS event_mix
    FROM seed_members
    CROSS JOIN seed_day
    CROSS JOIN LATERAL generate_series(1, daily_event_count) AS events(event_number)
),
typed_events AS (
    SELECT tenant_id, member_id, usage_date, event_number, event_mix,
           CASE WHEN (event_mix / 97) %% 100 < 70 THEN 1
                WHEN (event_mix / 97) %% 100 < 90 THEN 2
                ELSE 3
           END AS metric_id,
           CASE WHEN (event_mix / 17) %% 100 < 85 THEN 32400 + event_mix %% 32400
                ELSE event_mix %% 86400
           END AS second_of_day
    FROM numbered_events
),
inserted_events AS (
    INSERT INTO usage_events (tenant_id, event_id, member_id, occurred_at, metric_id, quantity)
    SELECT tenant_id,
           md5('benchmark-v1:' || (usage_date - date '2000-01-01') || ':'
               || tenant_id || ':' || member_id || ':' || event_number)::uuid,
           member_id,
           (usage_date::timestamp AT TIME ZONE 'UTC') + second_of_day * interval '1 second',
           metric_id,
           CASE metric_id
                WHEN 1 THEN 1 + CASE WHEN event_mix %% 10 = 0 THEN event_mix %% 24 ELSE 0 END
                WHEN 2 THEN 5 + event_mix %% 100000
                WHEN 3 THEN 1024 + event_mix %% 20971520
           END
    FROM typed_events
    RETURNING tenant_id, member_id, metric_id, quantity
),
added_totals AS (
    SELECT tenant_id, member_id, metric_id, sum(quantity) AS quantity, count(*) AS event_count
    FROM inserted_events
    GROUP BY tenant_id, member_id, metric_id
),
updated_daily_usage AS (
    INSERT INTO daily_usage (tenant_id, usage_date, member_id, metric_id, quantity, event_count)
    SELECT tenant_id, usage_date, member_id, metric_id, quantity, event_count
    FROM added_totals
    CROSS JOIN seed_day
    ORDER BY tenant_id, member_id, usage_date, metric_id
    ON CONFLICT (tenant_id, member_id, usage_date, metric_id) DO UPDATE
    SET quantity = daily_usage.quantity + excluded.quantity,
        event_count = daily_usage.event_count + excluded.event_count
)
INSERT INTO benchmark_seed_days (usage_date, inserted_events)
SELECT usage_date, (SELECT sum(event_count) FROM added_totals)
FROM seed_day
RETURNING inserted_events
"""

VERIFY_DATASET = """
SELECT version() AS postgresql_version,
       (SELECT count(*) FROM usage_events) AS raw_events,
       (SELECT count(*) FROM tenants WHERE account_kind = 'personal') AS personal_tenants,
       (SELECT count(*) FROM tenants WHERE account_kind = 'organization') AS organization_tenants,
       (SELECT count(*) FROM tenant_members) AS tenant_members,
       (SELECT sum(event_count)::bigint FROM daily_usage) AS reported_events,
       (SELECT count(*) FROM daily_usage) AS daily_total_rows,
       pg_database_size(current_database()) AS database_bytes,
       pg_total_relation_size('usage_events') AS raw_table_and_index_bytes,
       pg_total_relation_size('daily_usage') AS daily_totals_and_index_bytes,
       current_setting('fsync') AS fsync,
       current_setting('synchronous_commit') AS synchronous_commit
"""


def prepare_seed_database(connection):
    # One connection holds this lock until it closes, even between day commits.
    acquired = connection.execute("SELECT pg_try_advisory_lock(611970314) AS acquired").fetchone()[
        "acquired"
    ]
    if not acquired:
        raise RuntimeError("Another seed process is already running on this database.")

    with connection.transaction():
        connection.execute(CREATE_PROGRESS_TABLE)
        connection.execute(CREATE_PERSONAL_TENANTS)
        connection.execute(CREATE_ORGANIZATIONS)
        mismatched_tenants = connection.execute(
            """
            SELECT count(*) AS mismatches FROM tenants
            WHERE (tenant_id BETWEEN 1 AND 10000 AND account_kind <> 'personal')
               OR (tenant_id BETWEEN 10001 AND 11000 AND account_kind <> 'organization')
            """
        ).fetchone()["mismatches"]
        if mismatched_tenants:
            raise RuntimeError("The seed tenant IDs overlap existing accounts of a different kind.")
        connection.execute(CREATE_PERSONAL_MEMBERS)
        connection.execute(CREATE_ORGANIZATION_MEMBERS)


def seed_usage_date(connection, usage_date):
    started = perf_counter()
    with connection.transaction():
        completed_day = connection.execute(
            "SELECT inserted_events FROM benchmark_seed_days WHERE usage_date = %s",
            (usage_date,),
        ).fetchone()
        if completed_day is not None:
            print(
                f"{usage_date}: already committed ({completed_day['inserted_events']:,} events)",
                flush=True,
            )
            return completed_day["inserted_events"], False

        inserted_events = connection.execute(SEED_ONE_DAY, (usage_date,)).fetchone()[
            "inserted_events"
        ]

    print(
        f"{usage_date}: committed {inserted_events:,} events in {perf_counter() - started:.1f}s",
        flush=True,
    )
    return inserted_events, True


def seed_database(database_url, end_date, days):
    started = perf_counter()
    first_date = end_date - timedelta(days=days)
    new_events = 0
    seeded_window_events = 0
    with psycopg.connect(database_url, autocommit=True, row_factory=dict_row) as connection:
        prepare_seed_database(connection)
        for day_offset in range(days):
            usage_date = first_date + timedelta(days=day_offset)
            inserted_events, newly_inserted = seed_usage_date(connection, usage_date)
            seeded_window_events += inserted_events
            if newly_inserted:
                new_events += inserted_events

        for table_name in ("tenants", "tenant_members", "usage_events", "daily_usage"):
            # This fixed allowlist contains only application table names.
            connection.execute(f"ANALYZE {table_name}")

        print(
            "Counting stored rows and comparing daily totals. This scans the dataset.", flush=True
        )
        measurement = connection.execute(VERIFY_DATASET).fetchone()

    elapsed = perf_counter() - started
    if measurement["raw_events"] != measurement["reported_events"]:
        raise RuntimeError("Stored event count disagrees with the daily report event count.")
    print(
        json.dumps(
            {
                "start_date_utc_inclusive": first_date.isoformat(),
                "end_date_utc_exclusive": end_date.isoformat(),
                "seeded_window_events": seeded_window_events,
                "new_events": new_events,
                "elapsed_seconds_including_verification": round(elapsed, 2),
                **measurement,
            },
            indent=2,
        ),
        flush=True,
    )


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--database-url", default=os.environ.get("USAGE_ADMIN_DATABASE_URL"))
    parser.add_argument("--end-date", type=date.fromisoformat, default=datetime.now(UTC).date())
    parser.add_argument(
        "--days", type=int, default=30, help="Number of complete UTC days to create."
    )
    arguments = parser.parse_args()
    if not arguments.database_url:
        parser.error(
            "Set USAGE_ADMIN_DATABASE_URL or pass --database-url for the local test database."
        )
    if not 1 <= arguments.days <= 90:
        parser.error("--days must be between 1 and 90.")
    if arguments.end_date > datetime.now(UTC).date():
        parser.error("--end-date must be today or earlier in UTC.")
    seed_database(arguments.database_url, arguments.end_date, arguments.days)


if __name__ == "__main__":
    main()
