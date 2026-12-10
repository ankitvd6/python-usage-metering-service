"""Make sure the local demo has a complete seed and print its report end date."""

import os
import sys
from contextlib import redirect_stdout
from datetime import UTC, date, datetime, timedelta

import psycopg

from tools.seed import seed_database

SEED_DAYS = 30
EVENTS_PER_SEED_DAY = 1_700_000
ONE_DAY = timedelta(days=1)


def read_completed_seed_days(database_url: str) -> set[date]:
    with psycopg.connect(database_url) as connection:
        table_name = connection.execute(
            "SELECT to_regclass('public.benchmark_seed_days')"
        ).fetchone()[0]
        if table_name is None:
            return set()

        completed_days = connection.execute(
            """
            SELECT usage_date
            FROM public.benchmark_seed_days
            WHERE inserted_events = %s
            """,
            (EVENTS_PER_SEED_DAY,),
        ).fetchall()
        return {usage_date for (usage_date,) in completed_days}


def seed_window_dates(end_date: date) -> set[date]:
    return {end_date - timedelta(days=days_ago) for days_ago in range(1, SEED_DAYS + 1)}


def prepare_demo_seed(database_url: str, today_utc: date) -> date:
    completed_days = read_completed_seed_days(database_url)
    for last_day in sorted(completed_days, reverse=True):
        end_date = last_day + ONE_DAY
        if end_date <= today_utc and seed_window_dates(end_date) <= completed_days:
            print(
                f"Reusing 51,000,000 seeded events through {last_day}. Skipping seed.",
                file=sys.stderr,
            )
            return end_date

    end_date = today_utc
    if completed_days:
        first_day = min(completed_days)
        end_date = min(first_day + timedelta(days=SEED_DAYS), today_utc)

    print(f"Preparing 30 days of seed data through {end_date - ONE_DAY}.", file=sys.stderr)
    # Send progress to the terminal while the shell captures only the report end date.
    with redirect_stdout(sys.stderr):
        seed_database(database_url, end_date, SEED_DAYS)

    if not seed_window_dates(end_date) <= read_completed_seed_days(database_url):
        raise RuntimeError(
            "The demo seed did not complete all 30 days with the expected row count."
        )
    return end_date


def main() -> None:
    database_url = os.environ["USAGE_ADMIN_DATABASE_URL"]
    end_date = prepare_demo_seed(database_url, datetime.now(UTC).date())
    print(end_date.isoformat())


if __name__ == "__main__":
    main()
