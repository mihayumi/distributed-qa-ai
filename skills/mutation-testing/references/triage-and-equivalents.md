# Survivor triage and equivalent mutants

## Triage classes

Every surviving mutant lands in exactly one class:

| Class | Meaning | Action |
|---|---|---|
| Real gap — boundary | A boundary case is untested | Add the boundary witness |
| Real gap — unasserted | Code runs, result/side effect never asserted | Strengthen assertion |
| Real gap — no coverage | Changed code never executed by tests | Add coverage with assertions, or delete the code |
| Equivalent | Behaviour provably unchanged | Record reason + confidence; keep visible |
| Dead code | Unreachable or unused | Recommend deletion |
| Untestable seam | No seam to observe the behaviour | Recommend refactor/seam; do not fake it with mocks |
| Accepted risk / noise | Logging, formatting, defensive branch | Suppress with written reason + expiry date |

## Ranking

Rank real gaps by: domain criticality (critical-domain/auth/state first) × proximity to
the change (changed line > touched file > elsewhere) × operator lethality
(conditionals and return values outrank statement deletion). Present a
capped list — roughly the top 7–15 — each with mutant diff, fault story,
witness sketch and pyramid level. The rest go in the full report, not the PR
comment.

## Equivalent mutants: filter mechanically first

Most equivalents are trivial. Before any model judgement, strip and compare:

1. Identical after removing comments and formatting → equivalent, mechanical.
   Keep whitespace that changes meaning, such as Python indentation.
2. Duplicate of another mutant → dedupe, keep one.
3. Does not compile → invalid, not equivalent; count separately.
4. Only changes a log message or other unobserved string → likely equivalent;
   still record the reason. Exception text or error codes that callers or API
   clients rely on are observable behaviour, not equivalent.

Only then classify the remainder with the model, outputting a probability
and a one-line reason per mutant. High-confidence equivalents are bucketed
separately; low-confidence ones and anything in critical domain logic go to a
human adjudication queue. Never silently delete equivalents from the
denominator — report score with and without them, labelled.

## Thresholds without gaming

- No universal percentage. Use a ratchet: no regression on changed code.
- Tier targets: critical-domain/auth/state-machine code high; glue and generated code
  excluded with reasons.
- Suppression budget: every exclusion has a reason and an expiry; expired
  suppressions resurface.
- Watch Goodhart signals: assertion-free tests, tautologies, exclusions of
  hard files, threshold-lowering, deleting code paths to raise the score.
- A plateau on a bloated class is a design finding, not a test-count problem.

## Message-string bucket

Survivors on error/warning message lines (tests assert the exception
type, not the prose) are bucketed separately as
`message_string_survivors` before quoting a headline score. They are
low-value by default; only witness one when the message itself is a
contract (API error text, CLI output users parse).
