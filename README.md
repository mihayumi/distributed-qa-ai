# distributed-qa-ai

[![ci](https://github.com/mihayumi/distributed-qa-ai/actions/workflows/ci.yml/badge.svg)](https://github.com/mihayumi/distributed-qa-ai/actions/workflows/ci.yml)

**AI-assisted quality engineering for distributed systems — the test pyramid decides where AI belongs.**

Most AI testing tools generate more tests. distributed-qa-ai asks a different question first:
*which layer of the pyramid should catch this risk, and what should the AI do there?*

A personal project, informed by my experience in fintech quality engineering, distributed-qa-ai is a collection
of reusable **skills** that teach AI agents (Kiro, Claude Code, GitHub Copilot, Codex)
to plan and refine tests the way a senior QA engineer does — starting with
mutation testing.

## Quick start

With Node.js (installer only):

```bash
npx skills add mihayumi/distributed-qa-ai
```

Without Node.js: clone this repo and copy the `skills/mutation-testing`
folder into your agent's skills folder, for example `~/.agents/skills/`
(see Manual install below). Node is not needed to use the skill — a
a Java/Maven project runs with PIT through the runner. Kotlin or
Gradle projects use the project's own PIT configuration or manual
mutants: the runner does not drive Gradle, and stops with a
diagnostic instead of proposing Maven commands.

**Requires Python 3** for the bundled runner scripts (any stack, including
Java/Kotlin). If Python 3 is missing, the skill asks before installing
anything and can still guide manually without the scripts.

Then ask your agent: "do the tests in this PR really catch bugs?"

![Stryker finds a boundary gap, a new test closes it](docs/demo.svg)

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

## Skills

Available:

- **mutation-testing**: scope PIT or another tool to a diff, triage surviving
  mutants and propose manual mutants where tools fall short. Modes: review,
  diff, module, baseline (audit the existing suite and plan improvements
  before new PRs), project (explicit whole-project run, cost-approved),
  kill and concern.


## Manual install (no Node.js needed)

Clone this repo and copy the `skills/mutation-testing` folder into your
agent's skills folder — for example `~/.agents/skills/`, or a directory
below — then ask for the task, for example: "run mutation testing on
this PR".

| Agent | Skills directory |
|---|---|
| Claude Code | `.claude/skills/` |
| Kiro | `.kiro/skills/` |
| GitHub Copilot | `.github/skills/` |
| Codex | `.agents/skills/` (user-level: `~/.agents/skills/`) |

The skills are AI-agnostic (open Agent Skills format) and run mutation tools
externally with a pinned version — nothing is installed into your repository.

## What a finding looks like

From the TypeScript demo: every test passes, yet one mutant survives.

> **Survivor**: `src/reservation.ts:19`, `>` changed to `>=` in the remaining-seats check.
> Fault story: a customer could not reserve exactly the remaining seats, and no
> test would notice. Witness: reserve exactly the remaining seats and expect zero left.

Survivors are reported as review findings with a fault story and the cheapest
witness test, not as a score to chase.

## Language support

| Stack | Status |
|---|---|
| Java/Maven (PIT) | Adapter and demo in CI (tool run directly, report normalised by the bundled script) |
| JavaScript / TypeScript (StrykerJS) | Adapter and demo in CI (tool run directly, report normalised by the bundled script) |
| Python (mutmut) | Adapter and demo in CI, through the external runner |
| C# / .NET (Stryker.NET) | Adapter and demo in CI, through the external runner |
| Rust (cargo-mutants) | Adapter and demo in CI, through the external runner |
| Other languages | Method applies (manual mutation); no tested adapter yet |

## Demo

Fictional reservation examples (no real company data) for mutation testing. For TypeScript, see
[demo/stryker-payment-example](demo/stryker-payment-example/README.md).

```bash
python -m pip install pytest==8.3.4
python demo/manual-mutation/run_mutants.py
mvn -f demo/pit-payment-example/pom.xml test-compile org.pitest:pitest-maven:mutationCoverage
```

## Tests

```bash
python -m unittest discover -s tests
```

## Feedback

Tried it? Open an issue with a field report: which stack and agent you
tested, what worked, and where the skill made the agent stumble. See
[CONTRIBUTING.md](CONTRIBUTING.md).

## Status

Early draft of a personal project. It contains no employer code or data; all
examples are fictional. Skills are published one by one, with examples.
The version in `skills.json` (0.5.15) is the current `main` version and
what the install command above fetches; the latest tagged GitHub
release is v0.5.5 and lags behind `main`.

## Author

Michelee Ayumi Murai — Senior Software Quality Engineer, fintech.

## License

MIT
