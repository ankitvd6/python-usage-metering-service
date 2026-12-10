from collections import defaultdict
from collections.abc import Iterator
from contextlib import contextmanager
from datetime import date

from psycopg import Connection, IsolationLevel, sql
from psycopg_pool import ConnectionPool

from usage_metering.models import (
    METRIC_IDS,
    METRIC_UNITS,
    METRICS_BY_ID,
    MemberUsage,
    MetricTotal,
    RecordEventsResult,
    ReportDates,
    UsageEvent,
)


class EventConflict(Exception):
    """An event ID belongs to an event with different fields."""


def configure_connection(connection: Connection) -> None:
    # The replay lookup needs a new snapshot after the INSERT has waited.
    connection.isolation_level = IsolationLevel.READ_COMMITTED
    with connection.transaction():
        connection.execute("SET statement_timeout = '10s'")
        connection.execute("SET TIME ZONE 'UTC'")


@contextmanager
def tenant_connection(pool: ConnectionPool, tenant_id: int) -> Iterator[Connection]:
    with pool.connection() as connection:
        # The final argument makes the tenant setting expire at commit or rollback.
        connection.execute("SELECT set_config('usage.tenant_id', %s, true)", (str(tenant_id),))
        yield connection


def lookup_account_kind(connection: Connection, tenant_id: int) -> str | None:
    account = connection.execute(
        "SELECT account_kind FROM tenants WHERE tenant_id = %s", (tenant_id,)
    ).fetchone()
    return account[0] if account is not None else None


def bulk_value_placeholders(row_count: int, column_count: int) -> sql.Composable:
    row = sql.SQL("({})").format(sql.SQL(", ").join([sql.Placeholder()] * column_count))
    return sql.SQL(", ").join([row] * row_count)


def insert_new_events(
    connection: Connection, tenant_id: int, events: list[UsageEvent]
) -> list[UsageEvent]:
    # A consistent order avoids cycles when two batches overlap.
    events_in_id_order = sorted(events, key=lambda event: event.event_id)
    parameters = []
    for event in events_in_id_order:
        parameters.extend(
            (
                tenant_id,
                event.event_id,
                event.member_id,
                event.occurred_at,
                METRIC_IDS[event.metric],
                event.quantity,
            )
        )
    insert_events_query = sql.SQL(
        """
        INSERT INTO usage_events (tenant_id, event_id, member_id, occurred_at, metric_id, quantity)
        VALUES {}
        ON CONFLICT (tenant_id, event_id) DO NOTHING
        RETURNING event_id
        """
    ).format(bulk_value_placeholders(len(events), 6))
    inserted_event_ids = {row[0] for row in connection.execute(insert_events_query, parameters)}

    new_events = [event for event in events if event.event_id in inserted_event_ids]
    replayed_events = [event for event in events if event.event_id not in inserted_event_ids]
    if replayed_events:
        validate_replayed_events(connection, tenant_id, replayed_events)
    return new_events


def validate_replayed_events(
    connection: Connection, tenant_id: int, events: list[UsageEvent]
) -> None:
    event_ids = [event.event_id for event in events]
    saved_events = connection.execute(
        """
        SELECT event_id, member_id, occurred_at, metric_id, quantity
        FROM usage_events
        WHERE tenant_id = %s AND event_id = ANY(%s)
        """,
        (tenant_id, event_ids),
    )
    saved_values_by_id = {row[0]: row[1:] for row in saved_events}
    for event in events:
        submitted_values = (
            event.member_id,
            event.occurred_at,
            METRIC_IDS[event.metric],
            event.quantity,
        )
        if saved_values_by_id.get(event.event_id) != submitted_values:
            raise EventConflict(f"Event {event.event_id} already has different values.")


def add_events_to_daily_usage(
    connection: Connection, tenant_id: int, new_events: list[UsageEvent]
) -> None:
    totals_by_member_day_and_metric: dict[tuple[int, date, int], tuple[int, int]] = {}
    for event in new_events:
        total_key = (event.member_id, event.occurred_at.date(), METRIC_IDS[event.metric])
        previous_quantity, previous_count = totals_by_member_day_and_metric.get(total_key, (0, 0))
        totals_by_member_day_and_metric[total_key] = (
            previous_quantity + event.quantity,
            previous_count + 1,
        )

    parameters = []
    for (member_id, usage_date, metric_id), (quantity, event_count) in sorted(
        totals_by_member_day_and_metric.items()
    ):
        parameters.extend((tenant_id, member_id, usage_date, metric_id, quantity, event_count))
    update_daily_usage_query = sql.SQL(
        """
        INSERT INTO daily_usage (tenant_id, member_id, usage_date, metric_id, quantity, event_count)
        VALUES {}
        ON CONFLICT (tenant_id, member_id, usage_date, metric_id)
        DO UPDATE SET quantity = daily_usage.quantity + excluded.quantity,
                      event_count = daily_usage.event_count + excluded.event_count
        """
    ).format(bulk_value_placeholders(len(totals_by_member_day_and_metric), 6))
    connection.execute(update_daily_usage_query, parameters)


def record_events(
    pool: ConnectionPool, tenant_id: int, events: list[UsageEvent]
) -> RecordEventsResult:
    with tenant_connection(pool, tenant_id) as connection:
        new_events = insert_new_events(connection, tenant_id, events)
        if new_events:
            add_events_to_daily_usage(connection, tenant_id, new_events)
    return RecordEventsResult(accepted=len(new_events), duplicates=len(events) - len(new_events))


def metric_total(metric_id: int, quantity: int, event_count: int) -> MetricTotal:
    metric = METRICS_BY_ID[metric_id]
    return MetricTotal(
        metric=metric,
        unit=METRIC_UNITS[metric],
        quantity=int(quantity),
        event_count=int(event_count),
    )


def read_tenant_totals(
    connection: Connection, tenant_id: int, dates: ReportDates
) -> list[MetricTotal]:
    rows = connection.execute(
        """
        SELECT metric_id, sum(quantity), sum(event_count)
        FROM daily_usage
        WHERE tenant_id = %s AND usage_date >= %s AND usage_date < %s
        GROUP BY metric_id
        ORDER BY metric_id
        """,
        (tenant_id, dates.start_date, dates.end_date),
    )
    return [
        metric_total(metric_id, quantity, event_count) for metric_id, quantity, event_count in rows
    ]


def read_member_totals(
    connection: Connection,
    tenant_id: int,
    dates: ReportDates,
    after_member_id: int,
    page_size: int,
) -> tuple[list[MemberUsage], int | None]:
    # Pick one extra member to see whether there is another page.
    rows = connection.execute(
        """
        WITH selected_members AS (
            SELECT DISTINCT member_id
            FROM daily_usage
            WHERE tenant_id = %s AND usage_date >= %s AND usage_date < %s AND member_id > %s
            ORDER BY member_id
            LIMIT %s
        )
        SELECT usage.member_id, usage.metric_id, sum(usage.quantity), sum(usage.event_count)
        FROM daily_usage AS usage
        JOIN selected_members ON selected_members.member_id = usage.member_id
        WHERE usage.tenant_id = %s AND usage.usage_date >= %s AND usage.usage_date < %s
        GROUP BY usage.member_id, usage.metric_id
        ORDER BY usage.member_id, usage.metric_id
        """,
        (
            tenant_id,
            dates.start_date,
            dates.end_date,
            after_member_id,
            page_size + 1,
            tenant_id,
            dates.start_date,
            dates.end_date,
        ),
    )

    totals_by_member = defaultdict(list)
    for member_id, metric_id, quantity, event_count in rows:
        totals_by_member[member_id].append(metric_total(metric_id, quantity, event_count))

    page = [
        MemberUsage(member_id=member_id, totals=totals)
        for member_id, totals in totals_by_member.items()
    ]
    if len(page) > page_size:
        page.pop()
        return page, page[-1].member_id
    return page, None
