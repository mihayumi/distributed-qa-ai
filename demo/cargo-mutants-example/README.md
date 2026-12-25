# cargo-mutants example

Generic reservation example for the Rust (cargo-mutants) adapter.
Run it through the external runner from the repository root:

```bash
python3 skills/mutation-testing/scripts/run_mutation.py \
  --project demo/cargo-mutants-example --tool cargo-mutants \
  --out /tmp/mutation-result \
  --file-glob "src/lib.rs"
```

Nothing is installed into this folder; cargo-mutants is installed
pinned, outside the temporary copy. Note the deliberate gap: no test
reserves zero, so a mutant weakening the `quantity > 0` guard can
survive — that survivor is the finding, and the witness is a
zero-quantity test.
