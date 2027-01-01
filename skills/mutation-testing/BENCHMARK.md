# Benchmark — mutation-testing skill

Date: 2027-01-01 (SkillEvaluator checks re-run). Skill version:
0.5.16. Tool: NVIDIA SkillEvaluator 1.5.0
(`pip install skillevaluator==1.5.0`).

## NVIDIA SkillEvaluator, 2027-01-01

Commands:

```bash
skillevaluator quality-check skills/mutation-testing --min-score 80
skillevaluator tier1 skills/mutation-testing --no-llm
```

- Quality-check (static): **98.8/100, grade A** — Correctness 100,
  Discoverability 95, Reliability 100, Efficiency 100. The only
  remaining finding is description length (711 chars vs a 200-char
  scanner maximum), kept deliberately for PT/EN trigger routing (v0.5.15:
  83.0/B; v0.5.14 read 84.5/B inflated by invalid YAML). Reached by
  adding Purpose/Prerequisites/Limitations/Troubleshooting, moving
  adapter and breadth/exhaustive detail to `references/` (SKILL.md
  under 5,000 estimated tokens), shortening the description while
  preserving its PT/EN trigger phrases and negatives, and adding
  error handling to the mutmut normaliser. The labelled trigger
  queries were re-scored with the same deterministic keyword proxy
  before and after the description change: unchanged. This is a
  static authoring score, not evidence the skill helps an agent.
- Tier 1 complete (`--no-llm`): **10 of 12 checks passed, 1 N/A**
  (v0.5.14: 8 of 12). Schema, semantic version, harness
  compatibility, PII, licence, secrets, unicode, quality, script
  lint and code hygiene pass. Still failing: Security Scan and Code
  Risk Analysis, on the runner's deliberate `shell=True` for
  user/project test commands and Bandit's XML warning (the parser
  rejects DOCTYPE/entities before parsing; Bandit cannot see that).
  Publication eligibility is therefore still not claimed.
- Tier 2 (dedup) and Tier 3 (live with/without Skill Lift) were not
  run: they need an embeddings/model provider and sandbox that were
  not configured. No Skill Lift number exists yet; the prepared
  protocol is `tools/behavioral-eval.md`.
- CI gate: a `skill-gate` job (real YAML parse with PyYAML, package
  tests, `quality-check --min-score 80` with the pinned tool) is
  prepared in the repository working copy but was not yet accepted
  into `.github/workflows/ci.yml` when v0.5.15 was pushed: the
  GitHub App lacks workflow-file permission. Until that job lands,
  the gate runs locally, not in CI. The strict-YAML and package
  tests themselves are in `tests/test_skill_package.py` and run in
  the existing python CI job (frontmatter test skips there without
  PyYAML).

Earlier deterministic checks (2026-12-25, skill v0.4.0) are kept
below for history; they are not current-version evidence.

## Method (honest scope)

This benchmark combines deterministic checks run on 2026-12-25 with
previously recorded scoped evaluations on public repositories. It is
**not** a live with-skill vs without-skill model run: the behavioral
evals in `evals/evals.json` (19 cases, including negatives and
near-misses) are defined and ready, but that live comparison has not
been run or published yet. No number below comes from it.

Deterministic checks run on 2026-12-25:

- Unit tests: `python -m unittest discover tests` passes in CI.
- Frontmatter fields present (name, description, license,
  compatibility, metadata). Note: this check was lenient and missed
  the invalid-YAML bug fixed in v0.5.15; the strict parse is now a
  CI gate.
- Security scan of skill files and bundled scripts: no PII, secrets,
  suspicious unicode (format/private-use characters) found.
- Known pattern, hardened in v0.5.15: the runner executes
  witness/test commands with `shell=True` inside a temporary copy,
  only from the user or the discovered project setup, never from
  remote content; each command's origin is recorded in
  `result.json`. The subprocess environment is an allowlist
  (toolchain/locale variables; `--pass-env NAME` only for variables
  the user explicitly approves sharing), XML from the target project
  is parsed only after rejecting DOCTYPE/entities, and the
  API-key trigger tool lives in `tools/`, outside the installed
  skill package.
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
| Security | Approval gates, external runner, zero repo diff, anti-gaming rules, env allowlist, hardened XML, scan above | Hardened in v0.5.15; residual `shell=True` risk documented and Tier 1 security scan still fails on it, so not claimed as passed |
| Correctness | Unit test suite, normalisers, diff-score recomputation, CI demos: mutmut/Stryker.NET/cargo-mutants through the runner, PIT/StrykerJS tool-direct with bundled normalisers | Proven for tested adapters, by the stated method per adapter |
| Discoverability | Description with WHAT+WHEN+triggers; 28 labelled trigger queries, 92% keyword-proxy accuracy (proxy scored on 24) | Measured by proxy only |
| Effectiveness | Scoped evals on 7 public repositories; survivor triage method | Runner proven; live with/without-skill comparison pending |
| Efficiency | Diff-scoped runs, capped survivor lists, pinned tools cached outside the repo | By design; no timing benchmark published |

## Known gaps

- Live with-skill vs without-skill behavioral run: pending.
  Protocol and dataset prepared in `tools/behavioral-eval.md`;
  no provider run has been executed or published.
- Trigger rate is still reported by the keyword proxy only. A live-model harness now exists (`tools/measure_trigger.py`, outside the installed package, run manually via the `trigger-eval` workflow with `ANTHROPIC_API_KEY`); no run has been published yet.
- Adapters beyond PIT, StrykerJS, mutmut, Stryker.NET and cargo-mutants: method only, untested.
- Unit test count is not restated here because it drifted between this file and CI; take it from the CI log.
