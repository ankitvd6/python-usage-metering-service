# Usage metering project principles

1. **Correctness is required.** Preserve the API and data rules. A committed
   event counts once per tenant. Verify tenant isolation, exact totals, and
   concurrent retries and rollback with tests.
2. **Optimize for the reader.** Aim for 10 out of 10 in understandability.
   Code can be less compact or clever when the clearer version is easier to
   follow. Preserve correctness and check performance for work that affects it.
3. **Name things for what they do.** A function, variable, or file name should
   explain its purpose and its place in the business flow. Prefer a longer,
   descriptive name when that makes the code clearer.
4. **Keep the flow visible.** Use straightforward Python and SQL. Write out
   steps when a compact expression hides important behavior. Explain why a
   choice exists when the code alone cannot show it.
5. **Write specs and instructions for people.** Use plain language. Name the
   actor, action, and expected result. State what each command does.
6. **Support claims with evidence.** Record tests and measured results. Label
   forecasts as estimates.

Version 1.1.0 · Adopted 2026-12-10
