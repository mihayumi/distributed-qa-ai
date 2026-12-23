# Fintech / distributed-systems domain mutants

Operator-based tools mutate syntax. They cannot express the faults that lose
money in distributed systems. This catalogue is the manual/LLM mutant pack:
each mutant falsifies one claim a payment system makes, and names the witness
test that should kill it. Apply one mutant at a time, expect red, revert,
verify a clean tree. Include a control mutant known to be caught.

How to read an entry: **Mutant** — the smallest change that breaks the claim.
**Witness** — the cheapest test level that can prove it (unit < contract <
integration < e2e; prefer the cheapest).

## Contents

- Money
- Idempotency
- Retries and timeouts
- State machines
- Reconciliation and ledger
- Concurrency and ordering
- Boundary and validation
- Using this catalogue

## Money

- Flip rounding mode (HALF_EVEN → HALF_UP). Witness: unit test on a
  half-cent boundary amount.
- Swap scale or currency (BRL amount posted as USD, minor/major unit ×100).
  Witness: unit/contract test asserting currency and scale on the posting.
- Apply fee after discount instead of before (or the reverse). Witness: unit
  test with fee + discount where order changes the total.
- Post `amount` instead of `amount - fee` to the ledger. Witness: ledger
  balance assertion, not just response assertion.
- Flip the sign on refund/chargeback. Witness: balance-before/after test.
- Truncate instead of round at settlement. Witness: settlement total over
  many small transactions.

## Idempotency

- Drop the idempotency-key check entirely. Witness: same key + same payload
  twice → one charge, identical response.
- Scope the key per user instead of per merchant + operation. Witness: two
  merchants, same key → two independent charges.
- Store the result *after* the side effect instead of with/before it.
  Witness: crash/timeout between effect and store → retry must not re-charge.
- Return the cached response for a different payload hash under the same key.
  Witness: same key, different amount → conflict error, no second charge.
- Expire the key at the TTL boundary incorrectly (off-by-one). Witness:
  clock-controlled test at exactly TTL.

## Retries and timeouts

- Retry a non-idempotent POST. Witness: provider call count stays 1.
- Retry on a 4xx (permanent) error. Witness: attempt count = 1 on 422.
- Max attempts off by one. Witness: exact attempt count on persistent 5xx.
- Backoff without cap or jitter. Witness: scheduled delays within bounds.
- Treat timeout as failure and re-charge instead of inquiring status.
  Witness: timeout after provider success → status inquiry, one charge.
- Circuit breaker half-open admits all traffic instead of a probe.
  Witness: concurrent calls during half-open → only the probe passes.

## State machines

- Allow a forbidden transition (SETTLED → PENDING). Witness: transition
  rejected, state unchanged.
- Skip the AUTHORIZED check before capture. Witness: capture without auth
  fails.
- Mutate a terminal state. Witness: webhook after REFUNDED changes nothing.
- Out-of-order webhook overwrites newer state. Witness: deliver events out
  of order; final state is the newest by version/timestamp.
- Remove the optimistic-lock/version check. Witness: two concurrent updates,
  one wins, the other conflicts.

## Reconciliation and ledger

- Balance check `>=` becomes `>` (exact-balance payment rejected), or the
  reverse (overdraft allowed). Witness: payment of exactly the balance.
- Accept a one-legged double-entry posting. Witness: unbalanced posting
  rejected; books always balance.
- Accept a duplicate external reference. Witness: same reference twice →
  second is a no-op or conflict, never a second posting.
- Shift the settlement cutoff timezone. Witness: transaction at the cutoff
  boundary lands in the correct batch.
- Sum a partial settlement as full. Witness: partial amounts reconcile to
  the remainder, not to zero.

## Concurrency and ordering

- Check-then-act without a lock (balance check, then debit). Witness:
  parallel debits cannot overdraw.
- Violate read-your-writes. Witness: write then immediate read sees it, or
  the API contract says explicitly when it may not.
- Event handler not deduplicated by event id. Witness: same event delivered
  twice → effect applied once.
- Saga compensation skipped or reordered. Witness: failure at step N runs
  compensations for N-1…1, in reverse order, each idempotent.

## Boundary and validation

- Limit equality inverted (`== limit` rejected instead of accepted, or the
  reverse). Witness: transaction exactly at the daily limit.
- Accept zero or negative amounts. Witness: validation error, no posting.
- Accept currency mismatch between account and transaction. Witness:
  rejection before any side effect.
- Expired token/card boundary off by one day/second. Witness:
  clock-controlled test at the expiry instant.

## Using this catalogue

1. Pick the claims the change actually makes; do not run the whole catalogue.
2. For each claim, write the mutant and its witness before touching code.
3. Apply, run only the relevant tests, expect red. Green = survivor = finding.
4. Revert, verify clean tree, record the verdict.
5. A survivor here outranks any operator survivor: it is a money claim with
   no witness.
