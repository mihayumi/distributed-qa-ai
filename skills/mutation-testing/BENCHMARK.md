# Benchmark — mutation-testing skill

Date: 2026-12-25. Version: 0.2.0.

## Method (honest scope)

This benchmark combines deterministic checks run on 2026-12-25 with
previously recorded scoped evaluations on public repositories. It is
**not** a live with-skill vs without-skill model run: the behavioural
evals in `evals/evals.json` (12 cases, including negatives and
near-misses) are defined and ready, but that live comparison has not
been run or published yet. No number below comes from it.

Deterministic checks run for this version:

- Unit tests: 36 passing (`python -m unittest discover tests`).
- Frontmatter valid (name, description, license, compatibility,
  metadata); `skills.json` description and version in sync.
- Security scan of skill files and bundled scripts: no PII, secrets,
  suspicious unicode (format/private-use characters) found. One known
  pattern: the runner executes user-supplied witness/test commands with
  `shell=True` inside a temporary copy — commands come from the user
  or the discovered project setup, never from remote content.
- Trigger queries: 20 labelled queries in `evals/trigger-queries.json`.
  A deterministic keyword proxy over the description triggers scored
  TP=7, FP=0, FN=3, TN=10 (85% accuracy). The 3 false negatives are
  positive queries with no trigger keyword ("boundary condition",
  "manual mutants", "test quality of this pull request" phrasing
  variants). This is a proxy measurement, not a live model trigger
  rate.

Scoped public-repository evaluations recorded earlier (temporary
copies, slice only, no endorsement): Dinero.js 88.46%, Cockatiel
92.86%, Joda-Money 93.75% raw, Gson 40%, Zod 76.62% (2026-12-23);
python-humanize slice via mutmut: 185 killed / 46 survived / 148
suspicious, suspicious never counted as killed (2026-12-25).

## Dimensions (NVIDIA SkillEvaluator shape)

| Dimension | Evidence | Status |
|---|---|---|
| Security | Approval gates, external runner, zero repo diff, anti-gaming rules, scan above | Strong; `shell=True` scope documented |
| Correctness | 36 unit tests, normalisers, diff-score recomputation, demos for PIT/StrykerJS/mutmut; Stryker.NET adapter+demo unit-tested, CI proof pending | Proven for tested adapters |
| Discoverability | Description with WHAT+WHEN+triggers; 20 labelled trigger queries, 85% keyword-proxy accuracy | Measured by proxy only |
| Effectiveness | Scoped evals on 6 public repositories; survivor triage method | Runner proven; live with/without-skill comparison pending |
| Efficiency | Diff-scoped runs, capped survivor lists, pinned tools cached outside the repo | By design; no timing benchmark published |

## Known gaps

- Live with-skill vs without-skill behavioural run: pending.
- mutmut demo CI job: snippet prepared, workflow edit is the owner's.
- Stryker.NET: adapter and demo present, end-to-end CI proof pending.
- Adapters beyond PIT, StrykerJS, mutmut and Stryker.NET: method only, untested.
