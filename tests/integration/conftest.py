import os
from dataclasses import dataclass
from secrets import randbelow

import psycopg
import pytest
from fastapi.testclient import TestClient

from usage_metering.api import create_app
from usage_metering.settings import ReportPrincipal, Settings

INGEST_TOKEN = "test-ingest-token"
PERSONAL_OWNER_TOKEN = "test-personal-owner-token"
ORGANIZATION_ADMIN_TOKEN = "test-organization-admin-token"
ORGANIZATION_MEMBER_TOKEN = "test-organization-member-token"


@dataclass(frozen=True)
class DatabaseUrls:
    service: str
    owner: str


@dataclass(frozen=True)
class TestTenants:
    personal: int
    organization: int


@pytest.fixture(scope="session")
def database_urls():
    service_url = os.getenv("USAGE_TEST_DATABASE_URL")
    owner_url = os.getenv("USAGE_TEST_ADMIN_DATABASE_URL")
    if not service_url and not owner_url:
        pytest.skip("Set both USAGE_TEST_DATABASE_URL and USAGE_TEST_ADMIN_DATABASE_URL.")
    if not service_url or not owner_url:
        pytest.fail("Both test database URLs are required.")
    return DatabaseUrls(service=service_url, owner=owner_url)


@pytest.fixture
def test_tenants(database_urls):
    personal_tenant_id = 1_000_000_000 + 2 * randbelow(100_000_000)
    organization_tenant_id = personal_tenant_id + 1
    tenants = TestTenants(personal=personal_tenant_id, organization=organization_tenant_id)
    with psycopg.connect(database_urls.owner) as connection:
        connection.execute(
            """
            INSERT INTO tenants (tenant_id, account_kind)
            VALUES (%s, 'personal'), (%s, 'organization')
            """,
            (tenants.personal, tenants.organization),
        )
        connection.execute(
            """
            INSERT INTO tenant_members (tenant_id, member_id)
            VALUES (%s, 1), (%s, 1), (%s, 2), (%s, 3)
            """,
            (
                tenants.personal,
                tenants.organization,
                tenants.organization,
                tenants.organization,
            ),
        )

    try:
        yield tenants
    finally:
        tenant_ids = [tenants.personal, tenants.organization]
        with psycopg.connect(database_urls.owner) as connection:
            connection.execute("DELETE FROM daily_usage WHERE tenant_id = ANY(%s)", (tenant_ids,))
            connection.execute("DELETE FROM usage_events WHERE tenant_id = ANY(%s)", (tenant_ids,))
            connection.execute(
                "DELETE FROM tenant_members WHERE tenant_id = ANY(%s)", (tenant_ids,)
            )
            connection.execute("DELETE FROM tenants WHERE tenant_id = ANY(%s)", (tenant_ids,))


@pytest.fixture
def service_settings(database_urls, test_tenants):
    return Settings(
        database_url=database_urls.service,
        ingest_token=INGEST_TOKEN,
        report_tokens={
            PERSONAL_OWNER_TOKEN: ReportPrincipal(
                tenant_id=test_tenants.personal, role="personal_owner"
            ),
            ORGANIZATION_ADMIN_TOKEN: ReportPrincipal(
                tenant_id=test_tenants.organization, role="organization_admin"
            ),
            ORGANIZATION_MEMBER_TOKEN: ReportPrincipal(
                tenant_id=test_tenants.organization, role="organization_member"
            ),
        },
    )


@pytest.fixture
def client(service_settings):
    with TestClient(create_app(service_settings)) as test_client:
        yield test_client
