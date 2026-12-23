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
| Integration / E2E | Does the user journey survive real dependencies? | `e2e-planning` |
| Load | Where does it break first under pressure? | `load-planning` |
| Chaos | What happens when a dependency lies, lags, or dies? | `chaos-planning` |

Refinement skills per test type turn a raw task ("test the checkout") into a scoped,
layer-aware test plan with explicit risks, data needs, and exit criteria.

## Skills

- **mutation-testing** — run PIT on a PR, branch, or class; AI triages surviving
  mutants and proposes manual mutants where tools fall short.
- **contract-testing** — implement consumer-driven contract tests for HTTP APIs and
  events, with breaking-change checks in CI.
- **chaos-planning** — design chaos experiments for distributed flows: latency,
  partial outages, duplicate deliveries, clock skew.
- **load-planning** — load test strategy following the pyramid: what to load, what
  to mock, and which signals matter beyond response time.
- **e2e-planning** — journey-level scenarios that stay few, stable, and valuable.

## Demo

`demo/` contains a fictional payments API (no real company data) with planted bugs,
showing how contract and mutation testing catch defects that E2E misses.

## Status

Early draft. Skills are being sanitized from production use and published one by one,
each with examples and evaluation notes.

## Author

Michelee Ayumi Murai — Senior Software Quality Engineer, fintech.
AI applied to QA: Kiro & GitHub Copilot.

## License

MIT
