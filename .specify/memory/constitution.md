# Usage metering project principles

1. Preserve meter accuracy. A committed event counts once per tenant.
2. Restrict tenant reads at the API and database layers.
3. Keep Python and SQL easy to read. Use names that explain the business action.
4. Use PostgreSQL as the durable record. Prove write and report behavior together.
5. Record actual startup, test, seed, and load evidence. Label forecasts as estimates.
6. Store requirements, acceptance criteria, work items, and proof in the project.

Version 1.0.0 · Adopted 2026-12-09
