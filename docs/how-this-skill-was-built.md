# How this skill was built

First written 2026-12-23; updated 2027-01-01 to match the current
skill (v0.5.15). Where this page and BENCHMARK.md disagree,
BENCHMARK.md is the dated evidence record.

## The problem I kept seeing

AI assistants write tests fast. They also push everything to slow, flaky
E2E tests, treat coverage as quality, and ignore the failure modes that
matter in distributed systems: retries, idempotency, partial failures,
contract drift, cascading timeouts.

My starting question was different: *which layer of the test pyramid should
catch this risk, and what should the AI do there?*

## What I studied

Before writing anything, I researched how mutation testing with AI is done
in industry and in the literature:

- **Meta (ACH)** — LLM-generated mutants from a described concern, an
  equivalence agent, and LLM-written killing tests, run at scale.
- **Google (Mutagenesis)** — mutation scoped to changed, covered lines,
  with caps, and survivors treated as review findings, not a score.
- **Microsoft** — lightweight manual mutation inside a test-generation
  agent.
- **Anthropic** — the open Agent Skills format, which is why this skill is
  AI-agnostic and runs in Claude Code, Kiro, Copilot and Codex.
- **NVIDIA** — a public in-repo manual-mutation skill with strict
  apply/revert discipline.

The gap I found: public mutation skills are mostly generic recipes. None
combined domain mutants, diff-true scoring, equivalent-mutant
classification and a verified kill loop in one AI-agnostic skill.

## The design decisions

1. **The pyramid decides where AI belongs.** Mutation lives at the unit
   layer; the witness test goes to the cheapest level that can prove the
   fault. Never mutate through a slow E2E suite.
2. **Diff-true scoring.** Cache-reuse "incremental" modes can report a
   whole-package score for a small PR. This skill filters the report to
   the changed ranges and recomputes the score from the data.
3. **Manual mutants by claim.** Where tools have no operator — idempotency,
   retries, state machines, reconciliation — the skill designs one mutant
   per claim, plus a control mutant, applied and reverted, never mental.
4. **Nothing installed into your repo.** Tools run externally with a pinned
   version. Installing into the project or CI is a separate team decision.
5. **Evidence, never invented numbers.** If the run did not happen, the
   report says so. An estimate is not a score.

## How it was validated

- Fictional reservation demos in CI on every push: Python (mutmut),
  C# (Stryker.NET) and Rust (cargo-mutants) through the external
  runner; Java/Maven (PIT) and JavaScript/TypeScript (StrykerJS) with
  the tool run directly and its report normalised by the bundled
  scripts. Kotlin/Gradle is not driven by the runner: those projects
  use their own PIT configuration or manual mutants.
- Unit tests for the runner, normalisers, diff scorer and skill
  package (82 tests at v0.5.15).
- Daily eval rounds on public repositories (metadata triage plus deep
  runs on real slices, temporary copies), feeding regression fixes.
- NVIDIA SkillEvaluator 1.5.0 on 2027-01-01: quality-check 83.0/100
  (grade B), Tier 1 complete 10 of 12 checks passed; the security
  scan still fails on the deliberate `shell=True` scope, and no live
  with-skill vs without-skill Skill Lift has been measured yet. See
  `skills/mutation-testing/BENCHMARK.md` for method and limits.
- Eval scenarios (19 cases, including negatives) checking that an
  agent follows the skill: diff scoping, survivor triage, equivalent
  classification, refusing to install tooling or invent a score. The
  live behavioral comparison is prepared (`tools/behavioral-eval.md`)
  but not yet run or published.

## What is next

Field reports from other QA engineers, the live with/without-skill
comparison, more language adapters only when asked for, and new skills
published one by one, each with examples and CI. The version on
`main` (0.5.15) is ahead of the latest tagged release (v0.5.5).

---

*A personal project by Michelee Ayumi Murai, Senior Software Quality
Engineer. It contains no employer code or data; all examples are fictional.*
