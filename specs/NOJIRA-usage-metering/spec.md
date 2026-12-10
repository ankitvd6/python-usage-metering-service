# Usage metering specification

## Record completed work

A trusted producer sends 1–500 events for one tenant to
`POST /v1/tenants/{tenant_id}/events`. Each event has a stable UUID, a member ID,
an offset-aware time, a registered metric, and a positive integer quantity.
The metric determines the unit. Personal accounts are provisioned with one
member. Organization accounts have one or more members.

The service commits the new events and adjusts daily totals together. An
identical replay returns success and increases the duplicate count. Reusing
an ID with changed data returns 409 and rolls back the batch. A UUID can
exist independently in two tenants. Repeated UUIDs within one request and
invalid events or memberships return 422. Report credentials cannot write.

## Read a report

Personal account owners and organization administrators can get totals from
`GET /v1/tenants/{tenant_id}/usage`. Organization administrators can get member
breakdowns from `GET /v1/tenants/{tenant_id}/usage/members`.

Every report uses an inclusive UTC start date and exclusive UTC end date.
Any interval of 1–31 calendar days is valid. Reports reflect the committed
usage available when the query begins. Member pages use the last member ID
as the continuation cursor and return members with usage in the range.

Report tokens select the tenant and role. The requested tenant must match.
An organization member cannot read these reports. An invalid credential
returns 401. A valid credential with insufficient scope returns 403.
PostgreSQL row policies apply the request tenant to runtime reads and writes.

## Data and ownership

- `tenants` and `tenant_members` define tenancy and valid event subjects.
- `usage_events` is the source record, keyed by tenant and event UUID.
- `daily_usage` holds one total per tenant, member, UTC day, and metric.
- The synthetic seeder uses a separate owner connection and checkpoints its
  work per day. The runtime pool uses the restricted service role.
