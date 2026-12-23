# How this skill was built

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
combined fintech domain mutants, diff-true scoring, equivalent-mutant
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

- Fictional payment demos for Java (PIT) and TypeScript (StrykerJS), run in
  CI on every push.
- Script tests for the report normaliser and diff scorer.
- Eval scenarios checking that an agent actually follows the skill:
  diff scoping, survivor triage, equivalent classification, and refusing
  to install tooling or invent a score. The evals found real gaps — the
  input format of the scripts was only in their docstrings — and the skill
  text was fixed before publication.

## What is next

Field reports from other QA engineers, more language adapters, and new
skills published one by one, each with examples and CI.

---

*A personal project by Michelee Ayumi Murai, Senior Software Quality
Engineer. It contains no employer code or data; all examples are fictional.*
