# Adapter: Python (mutmut)

Tested with mutmut 3.10.0 and pytest on Python 3.12. mutmut 3.x is a
rewrite: configuration is `source_paths` (the old `paths_to_mutate` is
deprecated), mutants run from a generated `mutants/` tree, and results
live in per-file `*.py.meta` JSON under that tree — there is no JUnit
XML export anymore. The bundled normaliser reads the meta files.

## Detect an existing setup

Look for `[tool.mutmut]` in `pyproject.toml`, `[mutmut]` in
`setup.cfg`, or mutmut in the project's dev dependencies. If present,
use the project's version and config; never replace a working setup
without approval.

## Run without touching the repository

Use the bundled external runner. It copies the project, requires a
green preflight, installs the pinned mutmut into a venv **outside** the
copy, writes a `[tool.mutmut]` section into the copy's
`pyproject.toml` only when the project has no mutmut config, runs
mutmut in the copy, normalises the meta files and leaves the original
repository untouched:

```bash
python3 scripts/run_mutation.py --project . --tool mutmut \
  --out /tmp/mutation-result \
  --preflight "python3 -m pytest -q tests/test_reservation.py" \
  --source-paths src \
  --only-mutate "src/reservation.py" \
  --test-files "tests/test_reservation.py"
```

`--only-mutate` takes glob patterns ending in `*` or `.py`
(e.g. `src/api/*`). Scope diff runs by mutating the changed files and
recomputing the diff score from the normalised report: mutmut's cache
reuse is not diff scoping.

## Pitfalls

- **Src layout:** the mutated package must be importable by its real
  name. A module imported as `src.rules` fails mutmut's trampoline;
  use a package under `src/` imported as `rules`, with pytest
  `pythonpath = ["src"]` or an installed package.
- **Test selection:** without `--test-files`, mutmut collects the
  whole suite for stats and one missing test dependency anywhere
  fails the run. Scope selection to the relevant test files.
- **Test dependencies:** the venv outside the copy carries mutmut and
  pytest only. The preflight must pass with the interpreter you point
  it at; if the project needs its own environment, pass `--preflight`
  with that environment's pytest and make sure the same environment
  can import the mutated code, or record the deviation.
- **Non-installable projects:** a config-only `pyproject.toml` (no
  `[project]`/`[build-system]`) skips the editable install with the
  deviation recorded; the scoped preflight runs with the copy on
  `PYTHONPATH` and decides. If an installable manifest's install
  fails anyway, the same fallback applies and the run only aborts
  when that preflight fails.
- **File inside a package:** `--source-paths pkg/rules.py` alone
  copies the file without its package and sibling imports break in
  stats. The runner corrects this to the package root in
  `source_paths` with `only_mutate` naming the file, and reports the
  sibling imports it found.
- **pytest-xdist in addopts:** `-n auto` runs stats tests in
  workers and the test-to-mutant mapping can come back empty
  despite a green suite. When the runner writes the copy's config
  it adds `pytest_add_cli_args = ["-n0"]` so every mutmut pytest
  phase (stats, clean, mutant runs) executes in the controller; an existing project config is never modified,
  only warned about.
- **Statuses:** exit code 0 = survived, 1/3 = killed, 5/33 = no
  tests (reported as NoCoverage), 36/255 = timeout, 34 = skipped,
  37 = caught by type check (detected). "Suspicious" results are
  reported as RuntimeError — investigate, do not count them as kills.
- Dependency installation and tests execute project code: use a
  sandbox without credentials for code you do not trust.

## Test dependencies

If `conftest.py` imports test-only packages (e.g. hypothesis), pass
`--test-deps hypothesis,...`: they install into the tool venv outside
the copy, recorded in `result.json`. Suspicious mutants keep their
raw `exit_code` in the report for post-hoc investigation.
