# PIT payment example (fictional)

A tiny fictional payment service to prove the mutation-testing skill pipeline:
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

## Expected finding

`PaymentServiceTest.chargeDebitsBalance` asserts the balance but not the
receipt amount, so a mutant that zeroes/corrupts the receipt amount should
survive. That survivor is the demo's point: a real assertion gap, found by
mutation, invisible to coverage.
