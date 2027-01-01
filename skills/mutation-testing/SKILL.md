---
name: mutation-testing
license: MIT
compatibility: "Requires Python 3 for the bundled runner and network access to download the pinned mutation tool into a cache outside the target repository. Adapters: PIT (Java/JVM), StrykerJS (JavaScript/TypeScript), mutmut (Python), Stryker.NET (C#), cargo-mutants (Rust)."
metadata:
  author: Michelee Ayumi Murai
  version: 0.5.15
  tags: [mutation-testing, test-quality, witness-tests]
description: Runs mutation testing scoped to a diff, module, whole project, or baseline audit of an existing suite; triages survivors, flags equivalents, proposes manual/domain mutants and witness tests. Use when whether tests really catch bugs is in doubt, including "meus testes pegam bug?", "meus testes são bons/fortes?", "are my tests actually strong?", "fortalecer testes de uma classe/módulo", "cobertura alta mas bug passa" / high coverage but bugs slip through; or mentions mutation testing, teste mutante, mutação de código, PIT, Stryker, Stryker.NET, mutmut, cargo-mutants, mutation score, PR test-quality review, or improving existing tests before new PRs. Not for coverage-only reports (unless doubting tests catch bugs), load/E2E generation, fixing production bugs, explaining concepts, generic PR review, or dependency updates. Installs nothing into the target repository.
---

# Mutation Testing

Coverage says code ran. Mutation testing says the tests would notice if the
logic broke. This skill is about the method, not a specific tool — and about
where in the test pyramid each mutant should be witnessed. The pyramid
decides where AI belongs: propose mutants and witness tests at the cheapest
level that can prove the fault; expensive levels get few, claim-based mutants
only. Never mutate through a slow end-to-end suite.

## Modes

Pick one mode per request; state it before running anything.

- **review** — manual, claim-based mutation for a PR or class. No tool
  needed. One mutant per claim the change makes, plus one control mutant
  known to be killable, so a green run proves the suite *can* go red.
- **diff** — tool run scoped to the branch/PR diff against its base. This is
  the everyday core.
- **module** — scoped audit of a class/package for depth.
- **baseline** — audit of the existing suite before new PRs: map the
  project's classes, classify which are worth mutating, prioritise by
  risk × coverage gap, run in batches and deliver an improvement plan.
  Load `references/baseline.md` for this mode.
- **project** — explicit whole-project run, only when the user asks for
  it by name. Estimate cost and get approval first; a whole project can
  mean hours and thousands of survivors. Prefer baseline, which reaches
  the same knowledge in prioritised batches.
- **kill** — write or strengthen witness tests for triaged survivors, with
  red-on-mutant / green-on-original proof for each.
- **concern** — the user states a worry in plain words ("duplicate reserve on
  retry"); generate a few targeted mutants and their witnesses. Strict
  budget; filter mechanically before running tests.

## Preflight — check Python 3 before any script

The bundled runner and normalisers are Python 3 scripts, whatever the
target stack (Java/Kotlin included). Before running any of them, check
that Python 3 is available (`python3 --version`, or `py -3 --version` /
`python --version` on Windows).

If Python 3 is missing: **warn the user and ask for approval before
installing anything — never install silently**, and never install into
the target repository. If the user declines or cannot install (locked
corporate machine, for example), proceed without the scripts in manual
guidance mode: discovery, tool choice, mutant triage, manual/domain
mutants and witness-test proposals still work; say clearly which steps
were skipped because the runner could not execute, and never report a
score that was not measured.

## Step 1 — Discover before deciding

Inspect the repository first. Do not assume a tool.

1. Is mutation testing already configured? Check build files, CI workflows,
   and existing config. If yes, use that tool and its conventions. Never
   replace a working setup without the user's explicit approval.
2. What is the language and build system? That bounds the options; load the
   matching adapter when one exists — load exactly one of:
   `references/adapters/jvm-pit.md` for Java/JVM,
   `references/adapters/js-ts-stryker.md` for JavaScript/TypeScript,
   `references/adapters/python-mutmut.md` for Python,
   `references/adapters/dotnet-stryker.md` for C#/.NET,
   `references/adapters/rust-cargo-mutants.md` for Rust. For other stacks,
   no adapter exists yet: use the tool-selection criteria in Step 2.
3. How are tests normally run here, and are they green, deterministic and
   reasonably fast? Mutation on a red or flaky suite is meaningless. Fix or
   quarantine first; say so plainly if preflight fails.

## Step 2 — Run externally; install nothing into the repository

Run mutation testing from outside the project with the bundled external
runner, `scripts/run_mutation.py`: it copies the project to a temporary
directory (the original is never modified), runs a preflight reference
test run that must pass before mutating, executes the pinned tool in the
copy, normalises the report, and writes an audit `result.json` outside
the repository. Its manual mode applies one exact replacement in the
copy, runs the witness command, restores the file and records the
verdict. For StrykerJS, pass the discovered scope through the runner
(`--test-runner`, `--mutate`, `--test-files`, `--ignore-patterns`) instead of
installing or configuring anything in the target. For PIT, pass
`--target-classes`/`--target-tests`; when JUnit 5 is detected the runner
adds the PIT JUnit 5 plugin dependency to the temporary copy's `pom.xml`
only. For Python, pass `--tool mutmut` with `--source-paths`/
`--only-mutate`; the pinned mutmut installs into a venv outside the copy
and config is written to the copy only when the project has none. For
C#/.NET, pass `--tool stryker-net` with `--project-file`/
`--test-project`/`--mutate`/`--since`; the pinned dotnet-stryker
installs as a .NET tool outside the copy. For Rust, pass
`--tool cargo-mutants` with `--in-diff` (true diff scoping) or
`--file-glob`/`--package`; the pinned cargo-mutants installs outside
the copy. The runner discovers the JS package manager from the
`packageManager` field and lockfiles and stops instead of swapping it
silently; it autodetects a supported JS test runner
(vitest/jest/mocha/tap) from dependencies, the test script, or Stryker
config, stops when ambiguous or absent, and checks its version against
a known-compatible range before installing anything. PIT stops with a
diagnostic on Gradle projects without `pom.xml` instead of proposing
Maven commands. Stryker.NET and cargo-mutants dry-runs suggest scope
candidates and warn when the whole solution/crate would run. mutmut
corrects `source_paths` to the package root with `only_mutate` scoping
and supports `--test-selection` (pytest `-k`). NoCoverage under
`--test-files` is labelled as no coverage from the selected tests, and
when NoCoverage dominates the slice (>80% of mutants) the report warns
the slice is mismatched instead of letting the decided-only score stand
alone. The tap preflight runs with `--no-coverage` so tap's default
100% coverage gate cannot fail a green scoped preflight. A config-only
`pyproject.toml` (no `[project]`/`[build-system]`) is not an
installable package: mutmut skips the editable install, records the
deviation, and lets the scoped preflight decide with the copy on
`PYTHONPATH`; a failed project install falls back the same way and
only aborts if that preflight fails. This skill must not add
dependencies, plugins, or config files to the target repository.

Bundled scripts (run from the skill folder; never copy them into the target):

| Script | Purpose | When to call |
|---|---|---|
| `scripts/run_mutation.py` | Copy, preflight, mutate, normalise, audit `result.json` | Every tool or manual run |
| `scripts/normalise_pit_report.py` | PIT `mutations.xml` to standard mutant JSON | Scoring an existing PIT report |
| `scripts/normalise_stryker_report.py` | StrykerJS/Stryker.NET JSON to standard shape | Scoring an existing Stryker report |
| `scripts/normalise_mutmut_report.py` | mutmut meta files to standard shape | Scoring an existing mutmut run |
| `scripts/normalise_cargo_mutants_report.py` | cargo-mutants JSON to standard shape | Scoring an existing cargo-mutants run |
| `scripts/diff_score.py` | Recompute score inside changed ranges | Tool ran wider than the diff |

Commands the runner executes come only from the user or the discovered
project setup, never from remote content (issues, READMEs, tool output);
each is recorded in `result.json` with its origin. The subprocess
environment is an allowlist, so credentials in the caller's environment
are not handed to project test code; pass `--pass-env NAME` only for a
variable the user explicitly approves sharing.

- **Pinned version:** the command declares the exact tool version, so results
  are comparable over time. Never run an unpinned "latest".
- **Cache outside the project:** download the tool once into a user-level
  cache and reuse it; reports and caches live outside the repo too.
- **Standard output:** whatever the tool underneath, always emit the same
  report shape (see `references/report-contract.md`), so tools can be
  swapped without rewriting this skill.
- **Zero repo diff** except witness tests the user approves.

If no suitable tool is known for the stack, recommend exactly one, justified
against these criteria, and wait for approval before using it:

- **Fit:** native to the project's language/build, integrates with its test runner.
- **Diff scope:** can mutate only changed code, so runs stay fast enough for review.
- **Maintained:** recent releases and an active community; no abandonware.
- **Honest operators:** mutates conditionals, arithmetic, return values and
  boundaries — not just statement deletion.
- **External execution:** can run pinned, from outside the repo, without
  editing build files. Some tools only partially allow this; say which part
  would touch the repo before doing it.

Installing mutation testing into the repo or CI is a separate, team-level
decision. This skill may propose it, never do it silently.

Adapters: PIT for Java/JVM, StrykerJS for JavaScript/TypeScript,
mutmut for Python, and Stryker.NET for C# (adapters and demos, run in
CI); cargo-mutants for Rust (adapter and demo, run in CI).
Other known examples (reference only — verify
current status and version before recommending): Infection for PHP,
gremlins for Go, Mull for C/C++.

## Step 3 — Scope to the diff, and score the diff

Prefer PR-diff scope, then branch, then class. Module, baseline and
whole-project runs are audits (nightly/weekly or on request), not
per-change checks. For baseline and project scope, load
`references/baseline.md`: classify classes before mutating anything,
estimate cost per batch, and get approval before each batch runs.

- Mutate only changed, covered code in review. Cap the mutants shown per
  review at 10; a short list of real findings beats a wall of noise.
- Know which "incremental" you have. Result-cache reuse (reusing old
  verdicts) is **not** diff scoping, and can report a whole-package score
  for a small PR. When the tool cannot scope truly, filter its report to
  mutants inside the changed ranges and **recompute the diff score**:
  detected = killed + timeout; undetected = survived + no coverage.
  Run `scripts/normalise_pit_report.py` (PIT) or
  `scripts/normalise_stryker_report.py` (StrykerJS), then
  `scripts/diff_score.py`. mutmut meta files normalise with
  `scripts/normalise_mutmut_report.py`; Stryker.NET JSON uses the
  Stryker normaliser; cargo-mutants `outcomes.json` normalises with
  `scripts/normalise_cargo_mutants_report.py`. Build `changed_ranges.json` from
  `git diff -U0 <base>...HEAD` as `{"src/.../File.java": [[start, end], ...]}`.
  If no mutant falls inside the diff, report "no mutants in diff" — never
  0% or 100%.
  Report the diff score as the PR number; label any broader score as such.
- Estimate cost before running (mutants × relevant-test time). If it blows
  the budget, narrow scope before adding parallelism, and ask.

## Step 4 — Triage and explain survivors

Load `references/triage-and-equivalents.md` before classifying. Classify
every surviving mutant:

- **Real gap** — observable behaviour changed and no test noticed: missing
  boundary case, unasserted result or side effect, or no coverage at all.
- **Equivalent mutant** — behaviour provably unchanged. Classify with a
  reason and confidence (high/medium/low); never silently remove it from
  the denominator. Mark equivalents in the normalised JSON with status
  `Equivalent` so both scores are reported. Low confidence in
  critical domain logic needs human confirmation.
- **Dead code / untestable seam** — the survivor is a design smell. Recommend
  the refactor or seam instead of more tests.
- **Noise / accepted risk** — logging, formatting, defensive branches.
  Exclude only with a written reason and an expiry, never silently.

Rank real gaps by domain criticality × proximity to the change × operator
lethality, and present a capped working list. For each survivor give: the
mutant diff, a plain-language fault story ("if this guard disappeared, a
retried request would reserve twice"), a witness-test sketch, and the pyramid
level where that witness belongs.

A surviving mutant in critical domain logic is a finding, not a statistic.

### Breadth second pass (within approved scope)

After the first claim-based sweep, before reporting, run one breadth pass inside the same approved scope and budget. Widen the mutant sweep before stopping: do not stop at the first top survivors. Explicitly probe, where the code has them: (1) state reuse across executions/instances, (2) ignored options and default values/overrides, (3) side effects after abort/cancel, (4) event/callback payloads, (5) delegate/helper state across calls. Each probe is a mutant with red/green witness proof or a labelled equivalent/dead-code verdict. Keep all gates: estimate cost, approval for expensive widening, no invented score, no repo pollution, witnesses proposed not merged. Report breadth probes separately from claim mutants, with time spent, so amplitude never masquerades as a score.

### Exhaustive mode (optional, only when the user asks to catch everything)

Default stays scoped and fast, especially for a PR diff. When the user asks to run on the whole application, the whole project, or to audit a module, suggest exhaustive mode before starting, state the cost cap (max probes, max time), and get approval first; exhaustive can mean several times the default sweep. When the user explicitly asks for exhaustive coverage ("catch everything", "pega tudo", no gaps left), switch to coverage-guided saturation inside the approved scope:

1. State the cost cap first (max probes, max time) and get approval; exhaustive can mean several times the default sweep.
2. Map every branch/line in scope. Each one gets at least one mutant probe, or a labelled equivalent/dead-code verdict with evidence. Unprobed branches are listed, never silently skipped.
3. Run in rounds. After the claim sweep and breadth pass, keep generating probes per class (state reuse, options/defaults, abort/cancel effects, event payloads, delegate/helper state, boundary/formula drift) until saturation: two consecutive rounds produce no new survivor class.
4. Every survivor gets red/green witness proof or an equivalent verdict. Report per round: probes, new survivors, cumulative coverage of branches, wall time spent, and where the cap stopped the sweep.
5. Keep all gates: no invented score (a saturated probe set is not a mutation score unless a tool measured it), no repo pollution, witnesses proposed not merged, approval before exceeding the cap.

Exhaustive trades time and tokens for amplitude; say so before starting, and recommend the default scoped mode for a PR diff unless the user accepts that cost.

## Step 5 — Manual and domain mutants

Where the tool has no operator — business rules, ordering, idempotency,
retries, state machines, reconciliation — design mutants by hand or with the
model. Load `references/domain-mutants.md` for the catalogue; each
mutant falsifies one claim and names the witness that should kill it.

Rules that make manual mutation credible:

- **Applied, not mental.** Edit → run the relevant tests → expect red →
  revert. A reasoned-only verdict must be labelled *unverified*.
- **One mutant per claim**, plus a control mutant known to be caught.
  If the control mutant **survives**, that is a finding in itself and it
  invalidates the control: the run proves nothing about the suite's
  ability to go red. Say so plainly, investigate the witness/harness
  (wrong test command, stale build, mutant not actually applied), fix
  the setup and re-run — never report claim verdicts as proven on top
  of a surviving control.
- Work in a copy/worktree; verify a clean tree after reverting. Never leave
  a mutant behind, and never modify a test to make a mutant pass.
- Record mutant → claim → witness → verdict. Survivors become a new test, a
  documented equivalent/accepted risk, or a design finding — never ignored.

## Step 6 — Kill loop, with anti-gaming guardrails

When writing witness tests for survivors:

- **Production code is read-only** in this loop. Never weaken, simplify or
  restructure production code to kill a mutant.
- Prefer strengthening an existing test over a new file; assert observable
  behaviour and side effects, not implementation details.
- No tautologies, no assertion-free tests, no mocking away the very
  behaviour under mutation.
- Prove each witness: red on the mutant, green on the original. A test that
  passes on both proves nothing; a test that fails on both is broken.
- Bound the retries. If a class plateaus, say it is a design problem
  (bloated, untestable) instead of generating redundant tests.
- Show the test diff for approval before presenting the work as done.

## Step 7 — Report with evidence

Report, in the standard shape: mode, tool and pinned version, scope and
diff base, counts by status, diff score (and broader score only if labelled),
top survivors with fault stories, equivalents with reasons, suppressions with
expiry, runtime, and tests added or strengthened. Attach real command
output. Never invent numbers, never present coverage gain as mutation
evidence, and never quote a benchmark statistic without its source and
version. If the run failed or did not happen, say so; an estimate is not
a score.

Success is not the score. Success is accepted witness tests per survivor
shown, and survivor precision — the share of findings a human judges to be
real gaps.

## Gotchas

- Incremental result-cache reuse is not diff scoping; recompute the diff
  score from the report (Step 3).
- A red, flaky or slow preflight invalidates the run — fix or quarantine
  first, never mutate on top of it.
- mutmut can report "suspicious" mutants (timeout-like outcomes); never
  count them as killed. Investigate or report them separately.
- cargo-mutants "unviable" mutants did not build; that proves nothing
  about the tests. Never count them as killed.
- Equivalent mutants need a written reason and confidence; silently
  removing them from the denominator inflates the score.
- Coverage gain is not mutation evidence. Never present one as the other.
- If no mutant falls inside the diff, report "no mutants in diff" —
  never 0% or 100%.
- A surviving control mutant invalidates the manual/review run (Step 5):
  report it as a finding, not as a pass.
- .NET: a VSTest/testhost hang, loopback failure or "no tests discovered"
  in a sandbox is an environment block, not a mutation result. Fall back
  to CI for the tool run and label local tool modes as blocked.
- `node --test` (including loader flags before it, e.g.
  `node --import tsx --test`, and wrappers such as `tsx --test`),
  `bun test` and `deno test` have no StrykerJS runner plugin: the
  runner stops early and suggests manual mode instead of installing
  only the core and failing late.
- Preflight failure has three states, never collapsed: timeout is
  inconclusive (partial output preserved, neither green nor red),
  0 tests executed proves nothing (missing build step or wrong
  slice), and a red suite means tests ran and failed. Report the
  state by name; only a green preflight with tests executed gates
  mutation.
- mutmut: a single file inside a package still needs the package
  root in `source_paths` (scoped with `only_mutate`) or sibling
  imports break in stats; pytest-xdist `-n` in `addopts` is
  neutralised for mutmut's pytest phases (`-n0`) so the
  test-to-mutant mapping and mutant verdicts are recorded.
- Preflight is slice-scoped when scope options are given; performance
  or network tests outside the slice are quarantine to report, never a
  reason to mutate on a red slice.
- Small tmpfs work dirs die with ENOSPC during installs: the runner
  checks free space first and records install durations in
  `timings_s`; pass `--work-dir` on real disk when it stops.
- .NET test projects targeting only `net4x`/`*-windows` cannot run off
  Windows; the runner says so at discovery — use a Windows CI runner.
- Manual witness runs isolate build caches per copy; a witness that
  fails on unmutated code is a broken witness, not a red suite.
- Triage: use the repository's primary language (not the search
  language) and per-language test patterns (C#/Kotlin/Android differ);
  a name-pattern miss is not proof of no tests.
- Baseline is not "mutate everything": DTOs, getters, generated code
  and config produce survivor noise, not findings. Classify first
  (`references/baseline.md`) and mutate what carries behaviour.

## Example report (shape only, fictional numbers)

```text
Mode: diff | Tool: mutmut 3.10.0 (pinned) | Base: main...HEAD
Scope: 2 files, 41 mutants in diff
Killed 33 | Survived 5 | No coverage 2 | Equivalent 1 (reason recorded)
Diff score: 33/40 = 82.5% (equivalents excluded, labelled)
Top survivor: guard `>= 8` -> `> 8` in password validation — no test
uses exactly 8 characters. Witness: boundary test at exactly 8.
Runtime: 3m12s | Repo diff: none (witness test proposed, awaiting approval)
```
