# distributed-qa-ai

**AI-assisted quality engineering for distributed systems — the test pyramid decides where AI belongs.**

Most AI testing tools generate more tests. distributed-qa-ai asks a different question first:
*which layer of the pyramid should catch this risk, and what should the AI do there?*

Built from real-world practice in fintech quality engineering, distributed-qa-ai is a collection
of reusable **skills** that teach AI agents (Kiro, Claude Code, GitHub Copilot, Codex)
to plan and refine tests the way a senior QA engineer does — across E2E, contract,
mutation, load, and chaos testing.

## The problem

AI assistants write tests fast, but they tend to:

- push everything to slow, flaky E2E tests because that is the most visible layer;
- generate scenarios without asking which risk each layer actually covers;
- treat coverage numbers as quality, even when assertions are weak;
- ignore the failure modes that matter in distributed systems: retries, idempotency,
  partial failures, contract drift, and cascading timeouts.

## The idea

Every skill in this repo starts from the pyramid:

| Layer | Question the AI must answer | Skills |
|---|---|---|
| Unit / mutation | Do my assertions actually catch broken logic? | `mutation-testing` |
| Contract | Will provider and consumer still agree after this change? | `contract-testing` |
| Integration / E2E | Does the user journey survive real dependencies? | `e2e-planning` (planned) |
| Load | Where does it break first under pressure? | `load-planning` (planned) |
| Chaos | What happens when a dependency lies, lags, or dies? | `chaos-planning` (planned) |

## Skills

Available:

- **mutation-testing**: scope PIT or another tool to a diff, triage surviving
  mutants and propose manual mutants where tools fall short.
- **contract-testing**: consumer-driven contract testing for HTTP APIs and
  events, with breaking-change checks.

Planned: `chaos-planning`, `load-planning`, `e2e-planning` and refinement
skills per test type.

## Usage

Copy a folder from `skills/` into your agent's skills directory (for Claude
Code, `.claude/skills/` in your project), then ask for the task, for example:
"run mutation testing on this PR".

## Demo

Fictional payment examples (no real company data) for mutation testing:

```bash
python -m pip install pytest
python demo/manual-mutation/run_mutants.py
mvn -f demo/pit-payment-example/pom.xml test-compile org.pitest:pitest-maven:mutationCoverage
```

## Tests

```bash
python -m unittest discover -s tests
```

## Status

Early draft. Skills are being sanitized from production use and published one by one,
each with examples and evaluation notes.

## Author

Michelee Ayumi Murai — Senior Software Quality Engineer, fintech.
AI applied to QA: Kiro & GitHub Copilot.

## License

MIT
