"""Compare the daily and raw-event PostgreSQL plans for the same report."""

import argparse
import os
from datetime import UTC, date, datetime, time

import psycopg

DAILY_TOTALS = """
SELECT metric_id, sum(quantity), sum(event_count)
FROM daily_usage
WHERE tenant_id = %s AND usage_date >= %s AND usage_date < %s
GROUP BY metric_id
ORDER BY metric_id
"""

RAW_EVENT_TOTALS = """
SELECT metric_id, sum(quantity), count(*)
FROM usage_events
WHERE tenant_id = %s AND occurred_at >= %s AND occurred_at < %s
GROUP BY metric_id
ORDER BY metric_id
"""


def compare_report(database_url: str, tenant_id: int, start_date: date, end_date: date) -> None:
    start_time = datetime.combine(start_date, time.min, tzinfo=UTC)
    end_time = datetime.combine(end_date, time.min, tzinfo=UTC)
    with psycopg.connect(database_url) as connection:
        connection.execute("SET TRANSACTION ISOLATION LEVEL REPEATABLE READ READ ONLY")
        connection.execute("SELECT set_config('usage.tenant_id', %s, true)", (str(tenant_id),))
        print(f"Tenant {tenant_id}. UTC date range [{start_date}, {end_date}).")
        daily_parameters = (tenant_id, start_date, end_date)
        raw_parameters = (tenant_id, start_time, end_time)

        for label, query, parameters in (
            ("Daily totals plan", DAILY_TOTALS, daily_parameters),
            ("Raw events plan", RAW_EVENT_TOTALS, raw_parameters),
        ):
            print(f"\n{label}")
            for (plan_line,) in connection.execute(
                "EXPLAIN (ANALYZE, BUFFERS, TIMING OFF) " + query,
                parameters,
            ):
                print(plan_line)

        daily_totals = connection.execute(DAILY_TOTALS, daily_parameters).fetchall()
        raw_totals = connection.execute(RAW_EVENT_TOTALS, raw_parameters).fetchall()
        if not daily_totals or daily_totals != raw_totals:
            raise RuntimeError("The report totals are empty or do not match the raw events.")
        print("\nBoth queries returned the same totals.")
        for metric_id, total_quantity, event_count in daily_totals:
            print(f"Metric {metric_id}: quantity {total_quantity}, events {event_count}")
        print(f"All metric event counts: {sum(row[2] for row in daily_totals)}")


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--database-url", default=os.environ.get("USAGE_DATABASE_URL"))
    parser.add_argument("--tenant-id", type=int, default=10001)
    parser.add_argument("--start-date", type=date.fromisoformat, required=True)
    parser.add_argument("--end-date", type=date.fromisoformat, required=True)
    arguments = parser.parse_args()
    if not arguments.database_url:
        parser.error("Set USAGE_DATABASE_URL or pass --database-url.")
    if not 1 <= (arguments.end_date - arguments.start_date).days <= 31:
        parser.error("Select a report range of 1 to 31 days.")
    compare_report(
        arguments.database_url, arguments.tenant_id, arguments.start_date, arguments.end_date
    )


if __name__ == "__main__":
    main()
