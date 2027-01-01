# Behavioral eval: with skill vs without skill (protocol, not yet run)

Status as of 2027-01-01: **prepared, not executed.** No provider/model
run is published for the current version, so there is no Skill Lift
number to claim. This file is the harness contract so the run, when a
provider is available, is comparable instead of improvised.

## Dataset

`skills/mutation-testing/evals/evals.json` — 19 cases with
`expected_output` and verifiable `assertions`, including negatives and
near-misses. Trigger accuracy is separate:
`skills/mutation-testing/evals/trigger-queries.json` (28 labelled
queries), measured on a live model by `tools/measure_trigger.py`
(manual `trigger-eval` workflow; needs `ANTHROPIC_API_KEY`). The
keyword-proxy number in BENCHMARK.md is not a trigger rate.

## Protocol (agentskills.io / NVIDIA Tier 3 shape)

1. Freeze the skill version under test (record version + commit) and
   the model id; both arms use the same model, prompts, fixtures and
   assertion set.
2. Arm A: agent with the skill installed. Arm B: same agent without
   it (or against the previous frozen version for a regression run).
3. Run each case at least 2-3 times per arm; record per assertion
   PASS/FAIL with the evidence excerpt, plus wall time and tokens.
4. Report pass rate per arm, the delta (Skill Lift), time/token delta,
   and every failure verbatim. A case that cannot run (missing
   toolchain/provider) is recorded as not-run, never as passed.
5. Human-review assertion grading before publishing; an LLM judge may
   draft grades but does not publish them alone.
6. Publish results in BENCHMARK.md with date, skill version, model,
   repetitions and cost. Until then BENCHMARK.md must keep saying the
   live comparison is pending.
