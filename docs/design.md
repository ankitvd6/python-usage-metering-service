# Usage metering design

## Purpose and scope

The service records work that a SaaS product completes. The provider sends
events. A personal account owner reads account totals. An organization admin
reads organization totals and member totals. A metric has one unit, so a
report never adds bytes to milliseconds or requests. [API contract](../specs/NOJIRA-usage-metering/spec.md)

## Business flow

1. The SaaS backend records completed work and its usage event in the same
   transaction in the SaaS database. The event keeps the same UUID on every
   delivery attempt. A background worker sends saved events in batches. This
   is the upstream integration contract.
2. The usage API checks the producer token, validates each event, and opens
   one database transaction for the tenant. PostgreSQL checks each member's
   tenant and records each new event. The API compares any replay against
   the saved values. A conflict cancels the whole batch.
3. In the same transaction, the service adds the new events to daily totals
   grouped by member and metric. The API acknowledges the batch after
   PostgreSQL commits. If the sender misses the response, it sends the same IDs.
4. A report token identifies one tenant and role. The reporting API reads
   the daily totals for the requested UTC dates. A late event updates the
   day when the work happened. Readers see the result after the write commits.
   [Service entry point](../usage_metering/api.py), [database operations](../usage_metering/database.py)

## Important decisions

| Decision | Reason and trade-off |
|---|---|
| Store each event under the pair of tenant ID and event UUID. | PostgreSQL can enforce deduplication across concurrent retries and across calendar days. The raw log and its unique index grow with every accepted event. |
| Maintain daily member totals in the write transaction. | A report sums days and members instead of individual events. This provides immediate consistency and avoids a second process. Concurrent writers can wait on a busy member/day/metric row. |
| Use UTC calendar dates with an exclusive end. | Daily totals answer the exact requested range. This also gives late events and offset timestamps one consistent day boundary. Arbitrary hourly ranges would need another query path. |
| Scope report tokens to a tenant and role. | The API checks authorization. PostgreSQL row policies also filter tenant rows under the application role. The demo uses configured tokens. Deployment needs a trusted identity provider and secret management. |
| Keep a small metric catalog. | A metric has a stable unit. A finite catalog bounds the number of totals returned per member. New metrics require an explicit catalog change. |

[Database schema](../db/001-schema.sql), [transaction behavior in PostgreSQL 15](https://www.postgresql.org/docs/15/transaction-iso.html), [PostgreSQL row policies](https://www.postgresql.org/docs/15/ddl-rowsecurity.html)

## Approaches considered

Raw-event totals make the write path smaller. A monthly report then reads a
row for each event in the range. A background rollup can smooth write peaks
and combine more updates, but needs a durable checkpoint, recovery, and
freshness monitoring. Transactional daily totals keep the service small
and the acknowledged data visible immediately.

## Growth limits

At 10× traffic from one busy tenant, writers can queue on the same
member/day/metric rows. At 10× uniformly distributed traffic and retained data,
the single PostgreSQL writer must maintain a much larger event index and flush
more transaction log data. Larger organizations can also increase the number of
daily rows summed per total. Use load evidence to evaluate which limit applies.

## Correctness details

A retry compares the saved member, timestamp, metric, and quantity as a group.
The service only does the replay lookup if PostgreSQL skipped an event ID. It
reads that row in a new statement after the insert, so the lookup can see a
concurrent writer's commit. The service uses a stable order for both event IDs
and daily total rows to reduce deadlocks. A late or retried event has the same
identity even if the report covers a different day. [Database operations](../usage_metering/database.py)

Daily quantities use exact PostgreSQL numbers because the sum can exceed the
size of one event's integer column. The API returns integer quantities.
Clients that parse large numbers need an integer type that preserves their
precision. Member pages read the current committed state each time. A new
member with an ID before a cursor can appear on a new report run.
[Schema](../db/001-schema.sql), [report models](../usage_metering/models.py)

## With more time

1. Connect the SaaS identity provider and manage service credentials outside
   the application environment. Add a request-size limit at the gateway.
2. Measure completion-to-report lag through the real producer outbox. Alert
   on the oldest undelivered event and record database pool wait, transaction
   log volume, and lock wait time.
3. Run a multi-hour test on separate load-generator and database machines.
   Include uneven tenant growth, cold caches, long retention, and database
   maintenance. Test recovery and backup restore under the same workload.
4. If report rows become a write bottleneck, test a background rollup that groups
   more events per update. Preserve event identity and add explicit progress so
   operators can measure the delay between a committed event and its report.
