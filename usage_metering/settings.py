import os
from typing import Literal

from pydantic import BaseModel, Field, TypeAdapter, model_validator

from usage_metering.models import PositiveIdentifier


class ReportPrincipal(BaseModel):
    tenant_id: PositiveIdentifier
    role: Literal["personal_owner", "organization_admin", "organization_member"]


class Settings(BaseModel):
    database_url: str = Field(min_length=1, repr=False)
    ingest_token: str = Field(min_length=1, repr=False)
    report_tokens: dict[str, ReportPrincipal] = Field(repr=False)
    database_pool_size: int = Field(default=16, ge=2, le=64)

    metrics_enabled: bool = False

    @model_validator(mode="after")
    def require_separate_credentials(self) -> "Settings":
        if self.ingest_token in self.report_tokens or "" in self.report_tokens:
            raise ValueError("Use distinct, nonempty ingest and report tokens.")
        return self

    @classmethod
    def from_environment(cls) -> "Settings":
        required_names = ("USAGE_DATABASE_URL", "USAGE_INGEST_TOKEN", "USAGE_REPORT_TOKENS")
        missing_names = [name for name in required_names if not os.environ.get(name)]
        if missing_names:
            raise RuntimeError(f"Missing service configuration: {', '.join(missing_names)}")

        report_tokens = TypeAdapter(dict[str, ReportPrincipal]).validate_json(
            os.environ["USAGE_REPORT_TOKENS"]
        )
        return cls(
            database_url=os.environ["USAGE_DATABASE_URL"],
            ingest_token=os.environ["USAGE_INGEST_TOKEN"],
            report_tokens=report_tokens,
            database_pool_size=os.environ.get("USAGE_DATABASE_POOL_SIZE", "16"),
            metrics_enabled=os.environ.get("USAGE_METRICS_ENABLED", "false"),
        )
