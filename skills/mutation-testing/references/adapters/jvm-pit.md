# Adapter: JVM — PIT (Pitest)

Reference adapter for Java/Kotlin JVM projects. Verify the current PIT
version and plugin status before pinning; versions move.

## Detect

- Maven: `pom.xml` with `org.pitest:pitest-maven`, or a `pitest` profile.
- Gradle: `info.solidsoft.pitest` plugin in `build.gradle(.kts)`.
- Existing config wins: reuse its target classes/tests, mutators and
  exclusions. Never replace a working setup without approval.
- JUnit 5 projects need the PIT JUnit 5 plugin; check whether it is already
  declared before proposing anything.

## External execution (no repo install)

Partially feasible — be explicit about which part touches the repo:

- Maven: use the bundled external runner, which copies the project,
  requires a green preflight, and invokes the plugin by coordinates with
  `-D` properties in the copy:

  ```bash
  python3 scripts/run_mutation.py --project . --tool pit \
    --out /tmp/mutation-result \
    --target-classes "com.example.reserve.ReservationService" \
    --target-tests "com.example.reserve.ReservationServiceTest"
  ```

  Repeat `--target-classes`/`--target-tests` or comma-separate values;
  they are forwarded as `targetClasses`/`targetTests` and recorded, with
  the pinned PIT version, in `result.json`.
- JUnit 5: the plugin must sit on the PIT tool classpath (plugin
  dependencies), not the project test classpath. The runner detects
  JUnit 5 in the build files (or takes `--junit5`) and adds the pinned
  `pitest-junit5-plugin` dependency to the temporary copy's `pom.xml`
  only; the original build file is never edited. `--no-junit5` disables
  this and `--junit5-plugin-version` overrides the pinned plugin
  release. For Gradle, use the project's own PIT configuration instead.
- Gradle: harder to drive fully externally; prefer the project's own task if
  configured, otherwise propose the plugin as a team decision.
- Pin the exact PIT version in the script; cache the tool outside the repo.

## Diff scoping

- PIT has no true git-diff mode. `scmMutationCoverage` scopes to changed
  files; the history file gives incremental analysis by reusing verdicts —
  that is cache reuse, not diff scoping, and stale verdicts are possible
  when dependencies or environment change.
- Therefore: scope target classes to the changed files, run, then filter the
  report to mutants inside the changed line ranges and recompute the diff
  score (see `../report-contract.md`). Label any package-wide score as such.
- Cap mutants per review; prefer changed, covered lines only.

## Reports

- Native: XML/CSV/HTML. JSON in the mutation-testing report schema via the
  `pitest-mutation-testing-elements-plugin` — verify its current status
  before relying on it; otherwise normalise the XML with
  `scripts/normalise_pit_report.py`.
- Statuses map to Killed / Survived / NoCoverage / Timeout / RuntimeError /
  CompileError (PIT: KILLED, SURVIVED, NO_COVERAGE, TIMED_OUT, RUN_ERROR,
  MEMORY_ERROR, NON_VIABLE).

## Speed levers

- Bytecode mutation with coverage-based test selection is PIT's strength;
  keep `threads` modest on shared CI.
- Exclude generated code, DTOs and config classes with written reasons.
- Timeout per mutant; treat TIMED_OUT as detected-but-flagged, not a clean kill.

## Pitfalls

- Kotlin: PIT works on bytecode; data-class generated methods create noise
  mutants — exclude or triage as noise with reasons.
- Mock-heavy suites kill mutants by interaction, not behaviour; watch for
  witnesses that assert calls instead of outcomes.
- History-file reuse across different scopes poisons verdicts; keep separate
  history files for diff runs and module baselines.
