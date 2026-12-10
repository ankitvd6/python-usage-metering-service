BEGIN;

-- Development credentials for the localhost Compose stack.
DO $$
BEGIN
    IF NOT EXISTS (SELECT FROM pg_roles WHERE rolname = 'usage_demo_app') THEN
        CREATE ROLE usage_demo_app LOGIN PASSWORD 'usage-app-local' IN ROLE usage_app;
    END IF;
END
$$;

INSERT INTO tenants (tenant_id, account_kind) VALUES
    (1, 'personal'), (2, 'personal'), (10001, 'organization'), (10002, 'organization');

INSERT INTO tenant_members (tenant_id, member_id) VALUES (1, 1), (2, 1);

INSERT INTO tenant_members (tenant_id, member_id)
SELECT 10001, member_id FROM generate_series(1, 50) AS members(member_id);

INSERT INTO tenant_members (tenant_id, member_id)
SELECT 10002, member_id FROM generate_series(1, 10) AS members(member_id);

COMMIT;
