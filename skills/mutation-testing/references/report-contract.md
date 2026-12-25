# Report contract

Whatever tool runs underneath, this skill always emits the same shape, so
tools can be swapped without rewriting consumers. Machine form: JSON aligned
with the mutation-testing report schema (statuses Killed, Survived,
NoCoverage, Timeout, RuntimeError, CompileError, Ignored, plus
Equivalent and Suspicious when adjudicated/observed — never fold
Suspicious into Killed, and never drop Equivalent silently). Human form: a
short Markdown summary for the PR. Strip any inlined source text before
posting publicly.

The bundled scripts cover only the mutant list, counts and scores; the agent
fills in the remaining fields.

## Required fields

- `mode`: review | diff | module | baseline | project | kill | concern
  (manual tool runs also record `mode`; a reasoned-only verdict is
  labelled unverified)
- `control`: control mutant and verdict when one ran; a surviving
  control is a finding and invalidates proven claim verdicts
- `tool`: name and exact pinned version (or `manual`)
- `scope`: diff base ref and changed ranges, or module/class audited
- `counts`: mutants by status
- `diff_score`: detected / (detected + undetected) within changed
  ranges only, where detected = killed + timeout and undetected =
  survived + no coverage. The denominator excludes Equivalent,
  Suspicious, CompileError, RuntimeError and Ignored, each reported
  in `counts` and labelled next to the score; state numerator and
  denominator explicitly (e.g. `33/40`), never a bare percentage.
  With no mutant in the diff, report "no mutants in diff", not 0/100%
- `broader_score`: only when a wider run happened, always labelled with its scope
- `survivors`: ranked top list, capped at 10 shown per review (counts
  always report the full total; say when the list is capped) — — file, line, operator or domain claim, fault
  story, witness sketch, pyramid level, triage class
- `equivalents`: each with reason, confidence, and who adjudicated
- `suppressions`: each with reason and expiry
- `witnesses`: tests added/strengthened, each with red-on-mutant /
  green-on-original proof
- `runtime`: wall time and mutant count, so cost stays visible
- `repo_diff`: confirmation that only approved witness tests changed
- baseline/project only: `classification` (mutate / skip / manual-only
  per area, with reasons), `batches` (scope, estimate, approval, score
  per batch), `plan` (top gaps and improvement order). A partial
  baseline is labelled partial; batch scores are never extrapolated
  to the whole project

## PR comment shape

1. One line: mode, tool + version, diff score, survivor count.
2. Ranked survivors as findings, not a score lecture.
3. Equivalents and suppressions in one collapsed line each.
4. What was proven: witnesses with red/green evidence.
