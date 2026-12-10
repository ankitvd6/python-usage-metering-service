# Acceptance checks

| Scenario | Expected result | Verification |
|---|---|---|
| Producer records a valid batch | HTTP 200 after commit. The report shows the exact event count and quantity. | PostgreSQL integration test |
| Producer retries from two workers | Exactly one insert per tenant and UUID. Each accepted event increases the report once. | Concurrent integration test |
| Replay changes an event | HTTP 409. A new event in the same request is rolled back. | Negative integration test |
| Caller uses another tenant ID or the wrong role | HTTP 403. Runtime SQL also filters other tenants and fails closed without a tenant context. | Authorization and row policy tests |
| Caller asks for a report spanning time boundaries | UTC date boundaries, member pagination, and metric units follow the contract. | Unit and integration tests |
| Reviewer starts the system | Compose health checks pass and the API responds. | Startup and API smoke check |
| Seeder creates the historical dataset | At least 50 million events across 11,000 tenants. Raw and daily counts agree. | Seed and SQL evidence |
| Concurrent traffic exercises seeded system | 120 and 500 events/s under the stated workloads with concurrent reads. Record results even if targets are missed. | HTTP load report |
| Reviewer validates the delivery claims | Four short review cases cite file or run evidence. A replay verifies the scoring harness. | Agent Evals |

The [benchmark method](../../docs/benchmark-method.md#concurrent-http-traffic)
includes the hot-member and saturation cases. See the
[verification index](../../evidence/checkpoints.md#four-case-benchmark-verification)
for the current load results.
