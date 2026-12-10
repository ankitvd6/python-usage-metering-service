from datetime import UTC, date, datetime
from enum import StrEnum
from typing import Annotated
from uuid import UUID

from pydantic import AwareDatetime, BaseModel, ConfigDict, Field, field_validator, model_validator

MAX_TENANT_OR_MEMBER_ID = 2_147_483_647
MAX_EVENTS_PER_BATCH = 500
MAX_EVENT_QUANTITY = 1_000_000_000_000
MAX_REPORT_DAYS = 31

PositiveIdentifier = Annotated[int, Field(gt=0, le=MAX_TENANT_OR_MEMBER_ID)]
MemberIdentifier = Annotated[int, Field(strict=True, gt=0, le=MAX_TENANT_OR_MEMBER_ID)]


class UsageMetric(StrEnum):
    API_REQUESTS = "api_requests"
    COMPUTE_TIME = "compute_time"
    STORAGE_WRITTEN = "storage_written"


# Stored metric IDs are part of the data format. Keep them stable.
METRIC_IDS = {
    UsageMetric.API_REQUESTS: 1,
    UsageMetric.COMPUTE_TIME: 2,
    UsageMetric.STORAGE_WRITTEN: 3,
}
METRIC_UNITS = {
    UsageMetric.API_REQUESTS: "request",
    UsageMetric.COMPUTE_TIME: "millisecond",
    UsageMetric.STORAGE_WRITTEN: "byte",
}
METRICS_BY_ID = {metric_id: metric for metric, metric_id in METRIC_IDS.items()}


class UsageEvent(BaseModel):
    model_config = ConfigDict(extra="forbid")

    event_id: UUID
    member_id: MemberIdentifier
    occurred_at: AwareDatetime
    metric: UsageMetric
    quantity: Annotated[int, Field(strict=True, gt=0, le=MAX_EVENT_QUANTITY)]

    @field_validator("occurred_at", mode="before")
    @classmethod
    def require_date_time_input(cls, value: object) -> object:
        if isinstance(value, datetime):
            return value
        if isinstance(value, str) and "T" in value.upper():
            return value
        raise ValueError("Use an ISO date-time with a UTC offset.")

    @field_validator("occurred_at")
    @classmethod
    def use_utc(cls, occurred_at: datetime) -> datetime:
        try:
            return occurred_at.astimezone(UTC)
        except OverflowError as error:
            raise ValueError("The time is outside the supported UTC date range.") from error


class UsageEventBatch(BaseModel):
    model_config = ConfigDict(extra="forbid")

    events: Annotated[list[UsageEvent], Field(min_length=1, max_length=MAX_EVENTS_PER_BATCH)]

    @field_validator("events")
    @classmethod
    def require_distinct_event_ids(cls, events: list[UsageEvent]) -> list[UsageEvent]:
        if len({event.event_id for event in events}) != len(events):
            raise ValueError("Each event ID must appear once in a batch.")
        return events


class RecordEventsResult(BaseModel):
    accepted: int
    duplicates: int


class ReportDates(BaseModel):
    start_date: date
    end_date: date

    @model_validator(mode="after")
    def validate_date_range(self) -> "ReportDates":
        number_of_days = (self.end_date - self.start_date).days
        if not 1 <= number_of_days <= MAX_REPORT_DAYS:
            raise ValueError("The report range must cover 1 to 31 UTC days.")
        return self


class MemberReportQuery(ReportDates):
    after_member_id: Annotated[int, Field(ge=0, le=MAX_TENANT_OR_MEMBER_ID)] = 0
    limit: Annotated[int, Field(ge=1, le=200)] = 100


class MetricTotal(BaseModel):
    metric: UsageMetric
    unit: str
    quantity: int
    event_count: int


class TenantUsageReport(ReportDates):
    tenant_id: int
    totals: list[MetricTotal]


class MemberUsage(BaseModel):
    member_id: int
    totals: list[MetricTotal]


class MemberUsageReport(ReportDates):
    tenant_id: int
    members: list[MemberUsage]
    next_after_member_id: int | None
