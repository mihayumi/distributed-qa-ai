# PIT reservation example (fictional)

A tiny fictional reservation service to prove the mutation-testing skill pipeline:
PIT report -> normaliser -> diff-true score.

## Run

```bash
mvn test                                   # suite green first
mvn test-compile org.pitest:pitest-maven:mutationCoverage
```

Report lands in `target/pit-reports/mutations.xml`.

## Then, with the skill scripts

```bash
python3 ../../skills/mutation-testing/scripts/normalise_pit_report.py \
  target/pit-reports/mutations.xml > mutants.json
echo '{"com/example/pay/PaymentService.java":[[1,60]]}' > ranges.json
python3 ../../skills/mutation-testing/scripts/diff_score.py mutants.json ranges.json
```

## Findings

The CI job prints the counts and score for this demo. Open the HTML report in
`target/pit-reports/` to see each surviving mutant.
