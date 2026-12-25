# Adapter: C# / .NET (Stryker.NET)

Tested with dotnet-stryker 5.2.0 on the .NET 10 SDK. Stryker.NET
5.x needs a current SDK; on older SDKs pin an older tool version
explicitly and record the deviation. It works with xUnit, NUnit and
MSTest via VSTest, and its JSON report uses the same
mutation-testing report schema as StrykerJS, so the bundled Stryker
normaliser reads it unchanged.

## Detect an existing setup

Look for `stryker-config.json`, a `dotnet-tools.json` manifest naming
`dotnet-stryker`, or Stryker in CI. If present, use the project's
version and config; never replace a working setup without approval.

## Run without touching the repository

Use the bundled external runner. It copies the project, requires a
green preflight (`dotnet test` by default), installs the pinned
`dotnet-stryker` as a .NET tool **outside** the copy
(`dotnet tool install --tool-path`), runs it in the copy with the
JSON reporter, normalises the report and leaves the original
repository untouched:

```bash
python3 scripts/run_mutation.py --project . --tool stryker-net \
  --out /tmp/mutation-result \
  --project-file Reservation.csproj \
  --test-project tests/Reservation.Tests/Reservation.Tests.csproj \
  --mutate "**/ReservationService.cs"
```

- `--project-file` is a project file **name**, not a path; Stryker
  finds it through the test project's references.
- `--mutate` takes glob patterns, `!` exclusions and optional
  `{start..end}` spans.
- `--since main` is true diff scoping: only mutants in code changed
  since the committish are tested. Prefer it for PR runs; still
  recompute the diff score from the report and label it as such.

## Pitfalls

- **SDK/tool version fit:** a tool built for a newer SDK fails to
  install or launch on an older one. Check `dotnet --version` first;
  pin a compatible `--version` instead of upgrading the project.
- **Restore:** the copy has no `bin/`/`obj/`; the first build
  restores NuGet packages. That needs network or a warm NuGet cache —
  say so plainly if restore fails, do not call it a mutation result.
- **VSTest/testhost environment block:** a hang, loopback/socket
  failure, or "no tests discovered" inside a sandbox/CI-less
  environment is an environment block, not a mutation result and
  not a score. Record local tool modes as blocked with the symptom
  and fall back to CI, where the demo proves the adapter.
- **Thresholds:** the runner does not set `--break-at`; survivors are
  findings, not a failed run. A break threshold is a team CI decision.
- Dependency restore and tests execute project code: use a sandbox
  without credentials for code you do not trust.
