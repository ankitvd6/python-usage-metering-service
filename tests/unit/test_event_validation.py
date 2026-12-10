from datetime import UTC, datetime
from uuid import uuid4

import pytest
from pydantic import ValidationError

from usage_metering.models import UsageEvent


def test_event_timestamp_normalizes_to_utc():
    event = UsageEvent(
        event_id=uuid4(),
        member_id=1,
        occurred_at="2025-10-02T05:15:00+05:30",
        metric="api_requests",
        quantity=1,
    )

    assert event.occurred_at == datetime(2025, 10, 1, 23, 45, tzinfo=UTC)
    assert event.occurred_at.tzinfo is UTC


@pytest.mark.parametrize(
    ("field_name", "invalid_value"),
    [
        ("event_id", "invalid-uuid"),
        ("member_id", 0),
        ("member_id", 2_147_483_648),
        ("member_id", "1"),
        ("occurred_at", "2025-10-01T23:45:00"),
        ("occurred_at", "0001-01-01T00:00:00+01:00"),
        ("occurred_at", 1_759_362_300),
        ("metric", "unknown_metric"),
        ("quantity", 0),
        ("quantity", -1),
        ("quantity", 1_000_000_000_001),
        ("quantity", True),
        ("quantity", "4"),
        ("quantity", 1.5),
    ],
)
def test_event_rejects_invalid_input(field_name, invalid_value):
    event_data = {
        "event_id": uuid4(),
        "member_id": 1,
        "occurred_at": "2025-10-01T23:45:00Z",
        "metric": "api_requests",
        "quantity": 1,
    }
    event_data[field_name] = invalid_value

    with pytest.raises(ValidationError) as validation_error:
        UsageEvent.model_validate(event_data)

    assert validation_error.value.errors()[0]["loc"] == (field_name,)


def test_event_accepts_maximum_quantity_as_an_integer():
    event = UsageEvent(
        event_id=uuid4(),
        member_id=1,
        occurred_at="2025-10-01T23:45:00Z",
        metric="storage_written",
        quantity=1_000_000_000_000,
    )

    assert type(event.quantity) is int
    assert event.quantity == 1_000_000_000_000
