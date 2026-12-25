# mutmut example

Generic reservation example for the Python (mutmut) adapter. Run it
through the external runner from the repository root:

```bash
python3 skills/mutation-testing/scripts/run_mutation.py \
  --project demo/mutmut-example --tool mutmut \
  --out /tmp/mutation-result \
  --source-paths src --only-mutate "src/reservation/core.py"
```

Nothing is installed into this folder; mutmut runs in a temporary
copy with a pinned version in a venv outside the copy.
