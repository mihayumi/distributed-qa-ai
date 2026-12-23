# Adapter: JavaScript / TypeScript (StrykerJS)

Tested with `@stryker-mutator/core` 10.1.1, the Vitest runner 10.1.1,
Vitest 4.1.12 and Node.js 22. Jest, Mocha and other runners are untested.

## Detect an existing setup

Look for `stryker.config.*` or `@stryker-mutator/*` in `package.json`. If
present, use the project's version and config.

## Run without touching the repository

Stryker needs its packages inside the project's `node_modules`, so work on a
temporary copy of the committed code. Uncommitted changes are not included.

```bash
work=$(mktemp -d)
git archive HEAD | tar -x -C "$work"
cd "$work"   # then cd into the package, in a monorepo
npm ci
npm install --no-save @stryker-mutator/core@10.1.1 \
  @stryker-mutator/vitest-runner@10.1.1
npx stryker run --testRunner vitest --reporters clear-text,json \
  --mutate "src/payment.ts:9-27"
```

`npm ci` and the tests execute project code: use a sandbox without
credentials for code you do not trust.

## Scope to the diff

Pass the changed files or line ranges to `--mutate`, comma-separated. Get them
with `git diff -U0 <base>...HEAD`. A range only selects mutants that fit
entirely inside it. `--incremental` reuses earlier results and is not diff
scoping.

## Normalise and score

The JSON report is written to `reports/mutation/mutation.json`.

```bash
python3 scripts/normalise_stryker_report.py reports/mutation/mutation.json > mutants.json
python3 scripts/diff_score.py mutants.json ranges.json
```

`ranges.json` looks like `{"src/payment.ts": [[9, 27]]}`. A mutant counts
when its first line is in a range, so also check multi-line expressions that
start above a changed line.
