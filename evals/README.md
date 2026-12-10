# Agent review evals

The four cases check whether a review agent can judge evidence about tenant isolation, retry behavior, measured performance, and local setup with 10× growth reasoning. Each case has a short rubric in [cases.json](cases.json). These evals grade the review. API and database tests check the service itself.

The harness uses deterministic assertions and runs locally. It accepts JSON from any review agent. The harness does not start a model or require a model credential. [Pydantic Evals](https://pydantic.dev/docs/ai/evals/getting-started/quick-start/)

## Check the harness

Run this command from the project root to check that the four reference answers pass.

```bash
uv run --group evals python -m evals.review --demo reference
```

Run this command to check that an invented throughput measurement fails. Expect exit code 1 for this demonstration.

```bash
uv run --group evals python -m evals.review --demo overclaim
```

Both demonstrations use example answers and synthetic evidence. They measure the harness behavior.

## Evaluate a review agent

Generate the fixture task. Give the output to the review agent without the grader or the example answers.

```bash
uv run --group evals python -m evals.review --prompt
```

Save the agent's JSON as `agent-review.json`. Grade the verdicts and evidence quotes against the fixtures.

```bash
uv run --group evals python -m evals.review --answers agent-review.json
```

To review the actual submission, generate the project task and give a separate review agent access to the project files it lists.

```bash
uv run --group evals python -m evals.review --prompt --project .
```

Save that agent's JSON as `project-review.json`. Check the evidence quotes against local files and require the cited sources to support coverage on each verified case.

```bash
uv run --group evals python -m evals.review --answers project-review.json --project .
```

Check the findings and verdicts in project mode against the four human checks in [cases.json](cases.json). A matching quote proves that the source contains those words. A reviewer still decides whether the source supports the conclusion.
