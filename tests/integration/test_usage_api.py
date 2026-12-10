from concurrent.futures import ThreadPoolExecutor
from threading import Barrier
from uuid import uuid4

import psycopg
import pytest
from conftest import (
    INGEST_TOKEN,
    ORGANIZATION_ADMIN_TOKEN,
    ORGANIZATION_MEMBER_TOKEN,
    PERSONAL_OWNER_TOKEN,
)
from fastapi.testclient import TestClient
from psycopg.errors import InsufficientPrivilege

from usage_metering.api import create_app

pytestmark = pytest.mark.integration


REPORT_DATES = {"start_date": "2025-10-01", "end_date": "2025-10-02"}


def bearer_headers(token):
    return {"Authorization": f"Bearer {token}"}


def make_event(
    *,
    member_id=1,
    occurred_at="2025-10-01T12:00:00Z",
    metric="api_requests",
    quantity=1,
):
    return {
        "event_id": str(uuid4()),
        "member_id": member_id,
        "occurred_at": occurred_at,
        "metric": metric,
        "quantity": quantity,
    }


def record_events(client, tenant_id, *events, token=INGEST_TOKEN):
    return client.post(
        f"/v1/tenants/{tenant_id}/events",
        headers=bearer_headers(token),
        json={"events": list(events)},
    )


def read_usage(client, tenant_id, token, dates=REPORT_DATES):
    return client.get(
        f"/v1/tenants/{tenant_id}/usage",
        headers=bearer_headers(token),
        params=dates,
    )


def api_request_total(quantity, event_count):
    return {
        "metric": "api_requests",
        "unit": "request",
        "quantity": quantity,
        "event_count": event_count,
    }


def test_health_and_openapi_contract(client):
    assert client.get("/health/ready").status_code == 200

    response = client.get("/openapi.json")
    assert response.status_code == 200
    api_paths = response.json()["paths"]
    assert "post" in api_paths["/v1/tenants/{tenant_id}/events"]
    assert "get" in api_paths["/v1/tenants/{tenant_id}/usage"]
    assert "get" in api_paths["/v1/tenants/{tenant_id}/usage/members"]


@pytest.mark.parametrize(
    ("token", "expected_status"),
    [
        (None, 401),
        ("unknown-token", 401),
        (ORGANIZATION_ADMIN_TOKEN, 403),
        (ORGANIZATION_MEMBER_TOKEN, 403),
        (INGEST_TOKEN, 403),
    ],
)
def test_personal_report_requires_its_own_report_token(
    client, test_tenants, token, expected_status
):
    headers = bearer_headers(token) if token is not None else {}
    response = client.get(
        f"/v1/tenants/{test_tenants.personal}/usage",
        headers=headers,
        params=REPORT_DATES,
    )

    assert response.status_code == expected_status


def test_organization_member_cannot_read_organization_reports(client, test_tenants):
    response = read_usage(client, test_tenants.organization, ORGANIZATION_MEMBER_TOKEN)

    assert response.status_code == 403


def test_personal_owner_cannot_read_member_reports(client, test_tenants):
    response = client.get(
        f"/v1/tenants/{test_tenants.personal}/usage/members",
        headers=bearer_headers(PERSONAL_OWNER_TOKEN),
        params=REPORT_DATES,
    )

    assert response.status_code == 403


@pytest.mark.parametrize(
    ("token", "expected_status"),
    [
        ("unknown-token", 401),
        (PERSONAL_OWNER_TOKEN, 403),
        (ORGANIZATION_ADMIN_TOKEN, 403),
    ],
)
def test_ingestion_requires_backend_token(client, test_tenants, token, expected_status):
    response = record_events(client, test_tenants.personal, make_event(), token=token)

    assert response.status_code == expected_status


def test_event_id_is_unique_within_its_tenant(client, test_tenants):
    event = make_event(quantity=7)
    same_id_other_tenant = {**event, "quantity": 12}

    assert record_events(client, test_tenants.personal, event).json() == {
        "accepted": 1,
        "duplicates": 0,
    }
    assert record_events(client, test_tenants.organization, same_id_other_tenant).json() == {
        "accepted": 1,
        "duplicates": 0,
    }

    personal_report = read_usage(client, test_tenants.personal, PERSONAL_OWNER_TOKEN)
    organization_report = read_usage(client, test_tenants.organization, ORGANIZATION_ADMIN_TOKEN)
    assert personal_report.status_code == 200
    assert organization_report.status_code == 200
    assert personal_report.json()["totals"] == [api_request_total(7, 1)]
    assert organization_report.json()["totals"] == [api_request_total(12, 1)]


def test_equivalent_timestamp_retry_counts_once(client, test_tenants):
    original = make_event(quantity=3, occurred_at="2025-10-01T18:30:00Z")
    retry = {**original, "occurred_at": "2025-10-02T00:00:00+05:30"}

    assert record_events(client, test_tenants.personal, original).json() == {
        "accepted": 1,
        "duplicates": 0,
    }
    assert record_events(client, test_tenants.personal, retry).json() == {
        "accepted": 0,
        "duplicates": 1,
    }

    assert read_usage(client, test_tenants.personal, PERSONAL_OWNER_TOKEN).json()["totals"] == [
        api_request_total(3, 1),
    ]


def test_conflicting_retry_rolls_back_new_events_in_the_same_batch(client, test_tenants):
    original = make_event(quantity=4)
    new_event = make_event(quantity=9)
    conflict = {**original, "quantity": 8}
    tenant_id = test_tenants.personal
    assert record_events(client, tenant_id, original).status_code == 200

    rejected_batch = record_events(client, tenant_id, new_event, conflict)

    assert rejected_batch.status_code == 409
    assert read_usage(client, tenant_id, PERSONAL_OWNER_TOKEN).json()["totals"] == [
        api_request_total(4, 1),
    ]
    assert record_events(client, tenant_id, new_event).json() == {
        "accepted": 1,
        "duplicates": 0,
    }


@pytest.mark.parametrize("invalid_batch_kind", ["empty", "too_many", "repeated_id"])
def test_rejects_invalid_batch_sizes_and_repeated_ids(client, test_tenants, invalid_batch_kind):
    if invalid_batch_kind == "empty":
        events = []
    elif invalid_batch_kind == "too_many":
        events = [make_event() for _ in range(501)]
    else:
        duplicate = make_event()
        events = [duplicate, duplicate]

    response = record_events(client, test_tenants.personal, *events)

    assert response.status_code == 422
    assert read_usage(client, test_tenants.personal, PERSONAL_OWNER_TOKEN).json()["totals"] == []


def test_missing_tenant_membership_rolls_back_the_batch(client, test_tenants):
    valid_event = make_event()
    other_tenants_member = make_event(member_id=2)
    tenant_id = test_tenants.personal

    response = record_events(client, tenant_id, valid_event, other_tenants_member)

    assert response.status_code == 422
    assert read_usage(client, tenant_id, PERSONAL_OWNER_TOKEN).json()["totals"] == []
    assert record_events(client, tenant_id, valid_event).json()["accepted"] == 1


def test_ingestion_rejects_unknown_tenant(client, test_tenants):
    unknown_tenant_id = 2_000_000_000
    response = record_events(client, unknown_tenant_id, make_event())

    assert response.status_code == 422


def test_reports_use_utc_start_inclusive_and_end_exclusive(client, test_tenants):
    tenant_id = test_tenants.personal
    before_start = make_event(occurred_at="2025-10-01T00:30:00+01:00", quantity=100)
    at_start = make_event(occurred_at="2025-10-01T00:00:00Z", quantity=7)
    before_end = make_event(occurred_at="2025-10-02T00:30:00+01:00", quantity=11)
    at_end = make_event(occurred_at="2025-10-02T00:00:00Z", quantity=1000)
    assert (
        record_events(client, tenant_id, before_start, at_start, before_end, at_end).status_code
        == 200
    )

    response = read_usage(client, tenant_id, PERSONAL_OWNER_TOKEN)

    assert response.status_code == 200
    assert response.json() == {
        "tenant_id": tenant_id,
        **REPORT_DATES,
        "totals": [api_request_total(18, 2)],
    }


def test_organization_reports_keep_metrics_and_units_separate(client, test_tenants):
    tenant_id = test_tenants.organization
    compute = make_event(member_id=2, metric="compute_time", quantity=1800)
    storage = make_event(member_id=2, metric="storage_written", quantity=1_000_000_000_000)
    assert record_events(client, tenant_id, make_event(), compute, storage).status_code == 200

    response = read_usage(client, tenant_id, ORGANIZATION_ADMIN_TOKEN)

    assert response.status_code == 200
    totals_by_metric = {total["metric"]: total for total in response.json()["totals"]}
    assert totals_by_metric == {
        "api_requests": api_request_total(1, 1),
        "compute_time": {
            "metric": "compute_time",
            "unit": "millisecond",
            "quantity": 1800,
            "event_count": 1,
        },
        "storage_written": {
            "metric": "storage_written",
            "unit": "byte",
            "quantity": 1_000_000_000_000,
            "event_count": 1,
        },
    }


def test_member_pagination_keeps_all_metrics_for_each_member(client, test_tenants):
    tenant_id = test_tenants.organization
    assert (
        record_events(
            client,
            tenant_id,
            make_event(member_id=2, quantity=17),
            make_event(member_id=1, quantity=3),
            make_event(member_id=1, metric="compute_time", quantity=120),
        ).status_code
        == 200
    )
    path = f"/v1/tenants/{tenant_id}/usage/members"
    headers = bearer_headers(ORGANIZATION_ADMIN_TOKEN)

    first_page = client.get(path, headers=headers, params={**REPORT_DATES, "limit": 1})
    assert first_page.status_code == 200
    first_page_body = first_page.json()
    assert first_page_body["next_after_member_id"] == 1
    assert [member["member_id"] for member in first_page_body["members"]] == [1]
    assert {total["metric"] for total in first_page_body["members"][0]["totals"]} == {
        "api_requests",
        "compute_time",
    }

    second_page = client.get(
        path,
        headers=headers,
        params={
            **REPORT_DATES,
            "limit": 1,
            "after_member_id": first_page_body["next_after_member_id"],
        },
    )
    assert second_page.status_code == 200
    assert second_page.json()["members"] == [{"member_id": 2, "totals": [api_request_total(17, 1)]}]
    assert second_page.json()["next_after_member_id"] is None


@pytest.mark.parametrize(
    ("dates", "expected_status"),
    [
        ({"start_date": "2025-10-01", "end_date": "2025-11-01"}, 200),
        ({"start_date": "2025-10-01", "end_date": "2025-11-02"}, 422),
        ({"start_date": "2025-10-01", "end_date": "2025-10-01"}, 422),
        ({"start_date": "2025-10-02", "end_date": "2025-10-01"}, 422),
        ({"start_date": "2025-02-29", "end_date": "2025-03-02"}, 422),
        ({"start_date": "2025-10-01"}, 422),
    ],
)
def test_report_date_range_validation(client, test_tenants, dates, expected_status):
    response = read_usage(client, test_tenants.personal, PERSONAL_OWNER_TOKEN, dates)

    assert response.status_code == expected_status


def test_concurrent_writers_count_retries_once_and_keep_distinct_events(client, test_tenants):
    tenant_id = test_tenants.organization
    concurrent_writers = 8
    shared_event = make_event(quantity=9)
    start_together = Barrier(concurrent_writers)

    def submit_batch(writer_number):
        new_event = make_event(quantity=writer_number)
        start_together.wait(timeout=10)
        response = record_events(client, tenant_id, shared_event, new_event)
        assert response.status_code == 200
        return response.json()

    with ThreadPoolExecutor(max_workers=concurrent_writers) as executor:
        responses = list(executor.map(submit_batch, range(1, concurrent_writers + 1), timeout=30))

    assert sum(result["accepted"] for result in responses) == concurrent_writers + 1
    assert sum(result["duplicates"] for result in responses) == concurrent_writers - 1
    expected_quantity = 9 + sum(range(1, concurrent_writers + 1))
    assert read_usage(client, tenant_id, ORGANIZATION_ADMIN_TOKEN).json()["totals"] == [
        api_request_total(expected_quantity, concurrent_writers + 1),
    ]


def test_database_filters_raw_events_and_daily_usage_by_transaction_tenant(
    database_urls, client, test_tenants
):
    for tenant_id in (test_tenants.personal, test_tenants.organization):
        assert record_events(client, tenant_id, make_event()).status_code == 200

    all_test_tenants = [test_tenants.personal, test_tenants.organization]
    with psycopg.connect(database_urls.service, autocommit=True) as connection:
        with connection.transaction():
            connection.execute(
                "SELECT set_config('usage.tenant_id', %s, true)",
                (str(test_tenants.personal),),
            )
            visible_events = connection.execute(
                "SELECT tenant_id FROM usage_events WHERE tenant_id = ANY(%s)",
                (all_test_tenants,),
            ).fetchall()
            visible_rollups = connection.execute(
                "SELECT tenant_id FROM daily_usage WHERE tenant_id = ANY(%s)",
                (all_test_tenants,),
            ).fetchall()
            assert visible_events == [(test_tenants.personal,)]
            assert visible_rollups == [(test_tenants.personal,)]

        assert (
            connection.execute(
                "SELECT tenant_id FROM usage_events WHERE tenant_id = ANY(%s)",
                (all_test_tenants,),
            ).fetchall()
            == []
        )
        assert (
            connection.execute(
                "SELECT tenant_id FROM daily_usage WHERE tenant_id = ANY(%s)",
                (all_test_tenants,),
            ).fetchall()
            == []
        )


def test_database_rejects_cross_tenant_writes(database_urls, test_tenants):
    with (
        psycopg.connect(database_urls.service) as connection,
        pytest.raises(InsufficientPrivilege),
        connection.transaction(),
    ):
        connection.execute(
            "SELECT set_config('usage.tenant_id', %s, true)", (str(test_tenants.personal),)
        )
        connection.execute(
            """
            INSERT INTO usage_events
                (tenant_id, event_id, member_id, occurred_at, metric_id, quantity)
            VALUES (%s, %s, 1, '2025-10-01T12:00:00Z', 1, 1)
            """,
            (test_tenants.organization, uuid4()),
        )


def test_daily_quantity_remains_exact_above_postgresql_bigint(client, database_urls, test_tenants):
    tenant_id = test_tenants.organization
    historical_quantity = 2**63
    historical_event_count = 9_223_373
    next_quantity = 1_000_000_000_000

    # Represent a large tenant's history without generating millions of raw events in this test.
    with psycopg.connect(database_urls.owner) as connection:
        connection.execute(
            """
            INSERT INTO daily_usage
                (tenant_id, usage_date, member_id, metric_id, quantity, event_count)
            VALUES (%s, '2025-10-01', 1, 3, %s, %s)
            """,
            (tenant_id, historical_quantity, historical_event_count),
        )

    event = make_event(metric="storage_written", quantity=next_quantity)
    assert record_events(client, tenant_id, event).status_code == 200
    response = read_usage(client, tenant_id, ORGANIZATION_ADMIN_TOKEN)

    assert response.status_code == 200
    assert response.json()["totals"] == [
        {
            "metric": "storage_written",
            "unit": "byte",
            "quantity": historical_quantity + next_quantity,
            "event_count": historical_event_count + 1,
        }
    ]


def test_prometheus_reports_requests_and_committed_events(client, service_settings, test_tenants):
    assert client.get("/metrics").status_code == 404
    service_settings.metrics_enabled = True
    events_path = "/v1/tenants/{tenant_id}/events"
    event = make_event()
    with TestClient(create_app(service_settings)) as monitored_client:
        assert record_events(monitored_client, test_tenants.personal, event).status_code == 200
        assert record_events(monitored_client, test_tenants.personal, event).status_code == 200
        changed_event = {**event, "quantity": 2}
        assert (
            record_events(
                monitored_client, test_tenants.personal, make_event(), changed_event
            ).status_code
            == 409
        )
        assert (
            read_usage(monitored_client, test_tenants.personal, PERSONAL_OWNER_TOKEN).status_code
            == 200
        )
        assert monitored_client.get("/health/ready").status_code == 200

        response = monitored_client.get("/metrics")
        assert response.status_code == 200
        assert response.headers["content-type"].startswith("text/plain")
        assert 'usage_events_total{outcome="accepted"} 1.0' in response.text
        assert 'usage_events_total{outcome="duplicate"} 1.0' in response.text
        assert (
            f'usage_http_requests_total{{method="POST",route="{events_path}",status="200"}} 2.0'
            in response.text
        )
        assert (
            f'usage_http_requests_total{{method="POST",route="{events_path}",status="409"}} 1.0'
            in response.text
        )
        assert 'route="/v1/tenants/{tenant_id}/usage"' in response.text
        assert "usage_http_request_duration_seconds_bucket" in response.text
        assert str(test_tenants.personal) not in response.text
        assert 'route="/health/ready"' not in response.text
        assert 'route="/metrics"' not in response.text

    with TestClient(create_app(service_settings)) as fresh_client:
        assert 'usage_events_total{outcome="accepted"} 0.0' in fresh_client.get("/metrics").text
