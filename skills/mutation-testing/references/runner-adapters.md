# Runner adapter details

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

