from contextlib import asynccontextmanager
from secrets import compare_digest
from typing import Annotated

from fastapi import FastAPI, HTTPException, Path, Query, Request, Security
from fastapi.responses import JSONResponse
from fastapi.security import HTTPAuthorizationCredentials, HTTPBearer
from psycopg import Connection, OperationalError
from psycopg.errors import ForeignKeyViolation
from psycopg_pool import ConnectionPool, PoolTimeout, TooManyRequests

from usage_metering.database import (
    EventConflict,
    configure_connection,
    lookup_account_kind,
    read_member_totals,
    read_tenant_totals,
    record_events,
    tenant_connection,
)
from usage_metering.metrics import UsageMetrics
from usage_metering.models import (
    MAX_TENANT_OR_MEMBER_ID,
    MemberReportQuery,
    MemberUsageReport,
    RecordEventsResult,
    ReportDates,
    TenantUsageReport,
    UsageEventBatch,
)
from usage_metering.settings import ReportPrincipal, Settings

bearer_scheme = HTTPBearer(auto_error=False)
BearerCredential = Annotated[HTTPAuthorizationCredentials | None, Security(bearer_scheme)]
TenantId = Annotated[int, Path(gt=0, le=MAX_TENANT_OR_MEMBER_ID)]


def authenticate(
    credential: HTTPAuthorizationCredentials | None, settings: Settings
) -> ReportPrincipal | None:
    if credential is not None:
        submitted_token = credential.credentials.encode("utf-8")
        if compare_digest(submitted_token, settings.ingest_token.encode("utf-8")):
            return None  # A producer token has no report principal.
        for report_token, principal in settings.report_tokens.items():
            if compare_digest(submitted_token, report_token.encode("utf-8")):
                return principal

    raise HTTPException(
        status_code=401,
        detail="A valid bearer token is required.",
        headers={"WWW-Authenticate": "Bearer"},
    )


def authorize_report(principal: ReportPrincipal | None, tenant_id: int, *, members: bool) -> str:
    if principal is not None and principal.tenant_id == tenant_id:
        if principal.role == "organization_admin":
            return "organization"
        if principal.role == "personal_owner" and not members:
            return "personal"
    raise HTTPException(status_code=403, detail="This token cannot read the requested report.")


def require_account_kind(connection: Connection, tenant_id: int, account_kind: str) -> None:
    if lookup_account_kind(connection, tenant_id) != account_kind:
        raise HTTPException(status_code=403, detail="This token cannot read the requested report.")


def create_app(settings: Settings | None = None) -> FastAPI:
    service_settings = settings if settings is not None else Settings.from_environment()
    pool = ConnectionPool(
        service_settings.database_url,
        configure=configure_connection,
        min_size=2,
        max_size=service_settings.database_pool_size,
        max_waiting=64,
        timeout=2,
        open=False,
    )

    @asynccontextmanager
    async def lifespan(app: FastAPI):
        try:
            pool.open(wait=True, timeout=10)
            yield
        finally:
            pool.close()

    app = FastAPI(title="Usage metering", version="1.0.0", lifespan=lifespan)
    metrics = UsageMetrics(app) if service_settings.metrics_enabled else None

    @app.exception_handler(OperationalError)
    @app.exception_handler(PoolTimeout)
    @app.exception_handler(TooManyRequests)
    def database_unavailable(request: Request, error: Exception) -> JSONResponse:
        return JSONResponse(
            status_code=503,
            content={"detail": "The usage database is temporarily unavailable."},
            headers={"Retry-After": "1"},
        )

    @app.get("/health/ready")
    def check_readiness() -> dict[str, str]:
        with pool.connection() as connection:
            connection.execute("SELECT 1")
        return {"status": "ready"}

    @app.post("/v1/tenants/{tenant_id}/events")
    def ingest_events(
        tenant_id: TenantId, batch: UsageEventBatch, credential: BearerCredential
    ) -> RecordEventsResult:
        if authenticate(credential, service_settings) is not None:
            raise HTTPException(status_code=403, detail="A producer token is required.")
        try:
            result = record_events(pool, tenant_id, batch.events)
        except EventConflict as error:
            raise HTTPException(status_code=409, detail=str(error)) from error
        except ForeignKeyViolation as error:
            raise HTTPException(
                status_code=422, detail="Every event member must belong to the requested tenant."
            ) from error

        if metrics is not None:
            metrics.accepted_events.inc(result.accepted)
            metrics.duplicate_events.inc(result.duplicates)
        return result

    @app.get("/v1/tenants/{tenant_id}/usage")
    def get_tenant_usage(
        tenant_id: TenantId, dates: Annotated[ReportDates, Query()], credential: BearerCredential
    ) -> TenantUsageReport:
        principal = authenticate(credential, service_settings)
        account_kind = authorize_report(principal, tenant_id, members=False)
        with tenant_connection(pool, tenant_id) as connection:
            require_account_kind(connection, tenant_id, account_kind)
            totals = read_tenant_totals(connection, tenant_id, dates)
        return TenantUsageReport(
            tenant_id=tenant_id, start_date=dates.start_date, end_date=dates.end_date, totals=totals
        )

    @app.get("/v1/tenants/{tenant_id}/usage/members")
    def get_member_usage(
        tenant_id: TenantId,
        query: Annotated[MemberReportQuery, Query()],
        credential: BearerCredential,
    ) -> MemberUsageReport:
        principal = authenticate(credential, service_settings)
        account_kind = authorize_report(principal, tenant_id, members=True)
        with tenant_connection(pool, tenant_id) as connection:
            require_account_kind(connection, tenant_id, account_kind)
            members, next_after_member_id = read_member_totals(
                connection, tenant_id, query, query.after_member_id, query.limit
            )
        return MemberUsageReport(
            tenant_id=tenant_id,
            start_date=query.start_date,
            end_date=query.end_date,
            members=members,
            next_after_member_id=next_after_member_id,
        )

    return app
