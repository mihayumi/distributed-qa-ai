# Adapter: JavaScript / TypeScript (StrykerJS)

Tested with `@stryker-mutator/core` 10.1.1, the Vitest runner 10.1.1,
Vitest 4.1.12 and Node.js 22. Jest, Mocha and other runners are untested;
the runner checks the declared test-runner version against a
known-compatible range before installing and stops on unknown or
incompatible versions instead of downgrading the project.

## Detect an existing setup

Look for `stryker.config.*` or `@stryker-mutator/*` in `package.json`. If
present, use the project's version and config.

## Run without touching the repository

Stryker needs its packages inside the project's `node_modules`, so work on a
temporary copy of the committed code. Uncommitted changes are not included.

Use the bundled external runner. It copies the project, installs project
dependencies and the pinned Stryker packages only in that copy, requires a
green preflight, scopes the run, normalises the report and leaves the
original repository untouched:

```bash
python3 scripts/run_mutation.py --project . --tool stryker \
  --out /tmp/mutation-result \
  --preflight "npx vitest run src/reservation.test.ts" \
  --test-runner vitest \
  --mutate "src/reservation.ts:9-27" \
  --test-files "src/reservation.test.ts" \
  --ignore-patterns "docs,examples"
```

Repeat `--mutate`, `--test-files` and `--ignore-patterns`, or pass
comma-separated values. Agent metadata directories are ignored by default
because they can contain symlinked directories that mutation sandboxes may
not copy; they are not needed to run target tests. Use `--ignore-scripts`
when dependency lifecycle scripts are not needed for the test run. If the
system temporary directory is too small for `node_modules`, pass
`--work-dir` with a directory on a larger filesystem; the copy is still
temporary and is removed after the run unless `--keep-copy` is set.

The package manager is discovered, never assumed: the `packageManager`
field in `package.json` first, then the lockfile (`package-lock.json`,
`pnpm-lock.yaml`, `yarn.lock`, `bun.lockb`). Installation in the copy
uses that manager's frozen-lockfile command (`npm ci`,
`pnpm install --frozen-lockfile`, `yarn install --frozen-lockfile` or
`--immutable` for Yarn 2+, `bun install --frozen-lockfile`), and the
default preflight and tool install follow the same manager. If the
declared manager disagrees with the lockfile, is unknown, or is not
installed, the runner stops with the deviation recorded — it never
swaps managers silently. When no `packageManager` field is declared,
the plan records that absence as a warning (manager inferred from the
lockfile, or npm by documented default when there is no signal at
all) so the inference is visible, never silent. `--package-manager` is the explicit override
and is recorded as a deviation in `result.json`. Likewise, an unknown
or known-incompatible test-runner version stops the run before anything
is installed; `--allow-incompatible-test-runner` overrides explicitly
and is recorded.

Dependency installation and tests execute project code: use a sandbox
without credentials for code you do not trust.

## Scope to the diff

Pass the changed files or line ranges to `--mutate`, comma-separated. Get them
with `git diff -U0 <base>...HEAD`. A range only selects mutants that fit
entirely inside it. `--incremental` reuses earlier results and is not diff
scoping.

## Normalise and score

The runner writes the normalised mutants and counts to `result.json` in the
`--out` directory. For a manual Stryker run, its JSON report is written to
`reports/mutation/mutation.json` and can be normalised separately:

```bash
python3 scripts/normalise_stryker_report.py reports/mutation/mutation.json > mutants.json
python3 scripts/diff_score.py mutants.json ranges.json
```

`ranges.json` looks like `{"src/reservation.ts": [[9, 27]]}`. A mutant counts
when its first line is in a range, so also check multi-line expressions that
start above a changed line.

## Runner notes (evidence-based)

- tap has an official runner plugin; verify a plugin exists before
  stopping as "unknown runner". Its default preflight uses
  `--no-coverage`: tap's default 100% coverage gate must not fail a
  scoped preflight whose tests are green.
- node:test has no Stryker runner: fall back to manual claim mutants,
  labelled small-n. This includes wrappers (`tsx --test`,
  `ts-node --test`) and loader forms (`node --import tsx --test`);
  the runner names them at discovery and suggests the manual witness
  instead of failing late with a generic error.
- Declared runner is not always the used runner: inspect test
  imports/scripts, not only devDependencies.
- pnpm isolated layout: the runner writes a minimal
  `stryker.config.mjs` with `appendPlugins` in the copy only.
- TypeScript >=7 requires Stryker >=10.2.0 (pinned default).
