# Adapter: Rust (cargo-mutants)

Tested with cargo-mutants 27.1.0. cargo-mutants is the maintained
Rust mutation tool: it replaces function bodies with fixed values,
swaps binary/unary operators, deletes match arms and struct fields,
and runs `cargo test` (or nextest) per mutant on a copy of the tree.
Its `--in-diff` is true diff scoping — only mutants overlapping the
changed code are tested — which makes it the adapter that best fits
this skill's diff-first method.

## Detect an existing setup

Look for `.cargo/mutants.toml`, cargo-mutants in CI, or
`#[mutants::skip]` attributes in source. If present, use the
project's version and config; never replace a working setup without
approval.

## Run without touching the repository

Use the bundled external runner. It copies the project, requires a
green preflight (`cargo test` by default), installs the pinned
cargo-mutants outside the copy (`cargo install --root`), runs it in
the copy with `--output` outside the copy, normalises
`mutants.out/outcomes.json` and leaves the original repository
untouched:

```bash
python3 scripts/run_mutation.py --project . --tool cargo-mutants \
  --out /tmp/mutation-result \
  --in-diff pr.diff
```

- `--in-diff <file>` is true diff scoping: generate the diff first
  (`git diff origin/main > pr.diff`) and pass the file. Prefer it
  for PR runs; still recompute and label the diff score. A test-only
  diff yields no mutants — report "no mutants in diff", never 0%.
- `--file-glob "src/lib.rs"` scopes by file glob; `--package <name>`
  scopes by workspace package. Build time dominates, so scope first.
- The runner passes `--baseline skip` because its own green
  preflight already proved the unmutated suite, and `--no-shuffle`
  so runs stay comparable.

## Reading outcomes

cargo-mutants summaries map to the standard shape: caught → Killed,
missed → Survived, timeout → Timeout, unviable (mutant did not
build) → CompileError. Unviable is never counted as a kill: a mutant
the compiler rejects proves nothing about the tests. There is no
no-coverage status; a missed mutant in untested code is still
Survived, so check coverage separately before ranking.

## Pitfalls

- **Install cost:** `cargo install cargo-mutants --locked` compiles
  the tool from source; first run needs network and minutes. Cache
  the tool directory between runs; never install into the target
  repo to "save time".
- **Cold builds:** the copy has no `target/`; each mutant rebuilds.
  Scope with `--in-diff`/`--file-glob` before adding `--jobs`
  parallelism (`--concurrency` on the runner).
- **Exit code:** cargo-mutants exits non-zero when mutants are
  missed or time out. That is a finding, not a failed run; the
  runner reads `outcomes.json` either way.
- **Formal proofs:** where a crate is formally verified, a mutant
  either breaks the specification (proof fails) or satisfies it
  (equivalent relative to the spec). Mutation testing earns its
  keep in the much larger unverified part of Rust code; say so
  instead of mutating proven code for show.
- Building and testing execute project code: use a sandbox without
  credentials for code you do not trust.
