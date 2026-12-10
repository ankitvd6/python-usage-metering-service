BEGIN;

CREATE TABLE tenants (
    tenant_id integer PRIMARY KEY CHECK (tenant_id > 0),
    account_kind text NOT NULL CHECK (account_kind IN ('personal', 'organization'))
);

CREATE TABLE tenant_members (
    tenant_id integer NOT NULL REFERENCES tenants (tenant_id),
    member_id integer NOT NULL CHECK (member_id > 0),
    PRIMARY KEY (tenant_id, member_id)
);

CREATE TABLE usage_events (
    tenant_id integer NOT NULL,
    event_id uuid NOT NULL,
    member_id integer NOT NULL,
    occurred_at timestamptz NOT NULL CHECK (isfinite(occurred_at)),
    metric_id smallint NOT NULL CHECK (metric_id IN (1, 2, 3)),
    quantity bigint NOT NULL CHECK (quantity BETWEEN 1 AND 1000000000000),
    PRIMARY KEY (tenant_id, event_id),
    FOREIGN KEY (tenant_id, member_id) REFERENCES tenant_members (tenant_id, member_id)
);

CREATE TABLE daily_usage (
    tenant_id integer NOT NULL,
    usage_date date NOT NULL,
    member_id integer NOT NULL,
    metric_id smallint NOT NULL CHECK (metric_id IN (1, 2, 3)),
    quantity numeric NOT NULL CHECK (quantity > 0 AND quantity = trunc(quantity)),
    event_count bigint NOT NULL CHECK (event_count > 0),
    PRIMARY KEY (tenant_id, member_id, usage_date, metric_id),
    FOREIGN KEY (tenant_id, member_id) REFERENCES tenant_members (tenant_id, member_id)
) WITH (fillfactor = 85);

CREATE INDEX daily_usage_by_tenant_and_date ON daily_usage (tenant_id, usage_date);

DO $$
BEGIN
    IF NOT EXISTS (SELECT FROM pg_roles WHERE rolname = 'usage_app') THEN
        CREATE ROLE usage_app NOLOGIN;
    END IF;
END
$$;

GRANT USAGE ON SCHEMA public TO usage_app;
GRANT SELECT ON tenants TO usage_app;
GRANT SELECT, INSERT ON usage_events TO usage_app;
GRANT SELECT, INSERT, UPDATE (quantity, event_count) ON daily_usage TO usage_app;

ALTER TABLE tenants ENABLE ROW LEVEL SECURITY;
ALTER TABLE usage_events ENABLE ROW LEVEL SECURITY;
ALTER TABLE daily_usage ENABLE ROW LEVEL SECURITY;

CREATE POLICY read_request_tenant ON tenants TO usage_app
    USING (tenant_id = nullif(current_setting('usage.tenant_id', true), '')::integer);

CREATE POLICY access_request_events ON usage_events TO usage_app
    USING (tenant_id = nullif(current_setting('usage.tenant_id', true), '')::integer);

CREATE POLICY access_request_daily_usage ON daily_usage TO usage_app
    USING (tenant_id = nullif(current_setting('usage.tenant_id', true), '')::integer);

COMMIT;
