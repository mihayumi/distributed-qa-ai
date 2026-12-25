# Stryker.NET example

Generic reservation example for the C# / .NET (Stryker.NET) adapter.
Run it through the external runner from the repository root:

```bash
python3 skills/mutation-testing/scripts/run_mutation.py \
  --project demo/stryker-net-example --tool stryker-net \
  --out /tmp/mutation-result \
  --preflight "dotnet test tests/Reservation.Tests" \
  --project-file Reservation.csproj \
  --test-project tests/Reservation.Tests/Reservation.Tests.csproj \
  --mutate "**/ReservationService.cs"
```

Nothing is installed into this folder; dotnet-stryker runs from a
tool path outside the temporary copy, pinned.
