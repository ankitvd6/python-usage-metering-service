# Usage metering service

The SaaS provider needs a durable record of completed work. Personal account owners
need an account total. Organization administrators need an organization total and
a breakdown by member. Each total describes a metric and its unit.

Start locally with FastAPI and PostgreSQL 15 or later. Include reproducible data,
tests, and measurements for a time-boxed backend assignment. The SaaS product,
its outbox worker, account provisioning, and billing are integration boundaries.

## Success criteria

- Seed at least 50 million realistic events across 10,000 personal accounts and
  1,000 organizations. Check raw and summarized counts.
- Test 120 incoming events per second and a 500-per-second burst alongside 10
  reads per second. Report achieved rates, errors, and latency on a named setup.
- Show reports within five minutes under normal delivery and document the
  first likely limit at 10× data and traffic.
- Start the API and database with one Compose command. Keep a short README
  and a design document that explains the business flow and decisions.
- Deliver a new Git repository with a clear commit history and verification evidence.
