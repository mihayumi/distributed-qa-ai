# Benchmark — mutation-testing skill

Date: 2026-12-25 (checks run). Version at time of checks: 0.4.0. Current
skill version: 0.5.11. Metadata aligned on 2026-12-29 — version and counts
corrected to match the repository; no check was re-run.

## Method (honest scope)

This benchmark combines deterministic checks run on 2026-12-25 with
previously recorded scoped evaluations on public repositories. It is
**not** a live with-skill vs without-skill model run: the behavioral
evals in `evals/evals.json` (19 cases, including negatives and
near-misses) are defined and ready, but that live comparison has not
been run or published yet. No number below comes from it.

Deterministic checks run on 2026-12-25:

- Unit tests: `python -m unittest discover tests` passes in CI.
- Frontmatter valid (name, description, license, compatibility,
  metadata); `skills.json` description and version in sync.
- Security scan of skill files and bundled scripts: no PII, secrets,
  suspicious unicode (format/private-use characters) found. One known
  pattern: the runner executes user-supplied witness/test commands with
  `shell=True` inside a temporary copy — commands come from the user
  or the discovered project setup, never from remote content.
- Trigger queries: 28 labelled queries in `evals/trigger-queries.json`.
  A deterministic keyword proxy over the description triggers scored
  TP=11, FP=0, FN=2, TN=11 (92% accuracy) on the 24-query set it was
  run on; the 4 queries added since were not re-scored. The 2 false
  negatives are positive queries with no trigger keyword ("boundary
  condition" and "test quality of this pull request" phrasing
  variants). This is a proxy measurement, not a live model trigger
  rate.

Scoped public-repository evaluations recorded earlier (temporary
copies, slice only, no endorsement): Dinero.js 88.46%, Cockatiel
92.86%, Joda-Money 93.75% raw, Gson 40%, Zod 76.62% (2026-12-23);
python-humanize slice via mutmut: 185 killed / 46 survived / 148
suspicious, suspicious never counted as killed (2026-12-25).
rust-urlencoding slice via cargo-mutants: 35 killed / 3 survived /
1 unviable, unviable never counted as killed (2026-12-25).

## Dimensions (NVIDIA SkillEvaluator shape)

| Dimension | Evidence | Status |
|---|---|---|
| Security | Approval gates, external runner, zero repo diff, anti-gaming rules, scan above | Strong; `shell=True` scope documented |
| Correctness | Unit test suite, normalisers, diff-score recomputation, demos for PIT/StrykerJS/mutmut/Stryker.NET/cargo-mutants run in CI | Proven for tested adapters |
| Discoverability | Description with WHAT+WHEN+triggers; 28 labelled trigger queries, 92% keyword-proxy accuracy (proxy scored on 24) | Measured by proxy only |
| Effectiveness | Scoped evals on 7 public repositories; survivor triage method | Runner proven; live with/without-skill comparison pending |
| Efficiency | Diff-scoped runs, capped survivor lists, pinned tools cached outside the repo | By design; no timing benchmark published |

## Known gaps

- Live with-skill vs without-skill behavioral run: pending.
- Trigger rate is still reported by the keyword proxy only. A live-model harness now exists (`evals/measure_trigger.py`, run manually via the `trigger-eval` workflow with `ANTHROPIC_API_KEY`); no run has been published yet.
- Adapters beyond PIT, StrykerJS, mutmut, Stryker.NET and cargo-mutants: method only, untested.
- Unit test count is not restated here because it drifted between this file and CI; take it from the CI log.
