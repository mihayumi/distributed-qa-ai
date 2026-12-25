# Baseline mode — audit the existing suite before new PRs

Use when the user wants to improve the unit tests that already exist —
"where do we start?", "which classes are worth mutating?", "make the
suite stronger before we open new PRs" — or asks for a whole-project
run. The deliverable is a plan, not a single score: score by area, top
gaps, and the order in which to fix them.

## 1. Map and classify before mutating anything

Inventory the project's classes/modules and classify each:

- **Mutate** — behaviour lives here: business rules, calculations,
  conditionals and boundaries, state machines, ordering, idempotency,
  retries, error handling with observable effects.
- **Skip** — no behaviour to falsify: DTOs and plain data holders,
  getters/setters, generated code, framework/config wiring, constants,
  trivial delegations. Mutating these manufactures survivors that teach
  nothing and bury the real findings.
- **Manual/domain only** — behaviour the tool's operators cannot reach
  (see `domain-mutants.md`): name the claim and its witness instead of
  forcing a tool run.

State the classification with a one-line reason per area, and let the
user correct it before any run. Their domain knowledge outranks the
heuristic.

## 2. Prioritise by risk × coverage gap

Rank mutate-worthy areas by domain criticality × coverage/assertion gap
× change frequency when known. Critical and weakly tested first; easy
and already strong last. A baseline that starts with the easiest class
optimises the score, not the suite.

## 3. Estimate cost, approve, run in batches

- Estimate each batch before running: expected mutants × relevant-test
  time, from a small pilot slice when the estimate is a guess. Say the
  estimate is an estimate.
- Get explicit approval for the batch plan (areas, order, budget)
  before the first run, and again before expanding beyond it.
- Run batch by batch through the existing adapters and the external
  runner — same rules as every mode: pinned tool, copy outside the
  repo, green deterministic preflight, nothing installed in the target.
- Stop conditions: budget reached, preflight red/flaky, or survivors
  repeating a pattern already reported. Report partial results as
  partial; never extrapolate a batch score to the whole project.

## 4. Turn survivors into a plan

Triage survivors as usual (`triage-and-equivalents.md`), then deliver:

1. **Score by area** — each batch labelled with its exact scope; no
   blended whole-project number unless the whole project actually ran.
2. **Top gaps** — ranked real gaps with fault stories, capped to a
   working list a human can act on.
3. **Witness tests proposed** — for each important survivor, the test
   that should kill it, at the cheapest pyramid level. When the user
   approves writing them, prove each one red on the mutant and green
   on the original (kill mode rules; production code read-only).
4. **Improvement order** — the sequence to work through before new PRs,
   with the expected effect of each step stated as a hypothesis, not a
   promised score.

## Whole-project scope

`project` mode is baseline without the prioritisation shortcut: every
mutate-worthy class, in batches, same cost estimate and approval gate.
Recommend baseline first; run the whole project only when the user
still asks for it after seeing the estimate. Never mutate through a
slow end-to-end suite, whatever the scope.
