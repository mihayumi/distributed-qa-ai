# Distributed-systems domain mutants

Operator-based tools mutate syntax. They cannot express the faults that break
claims in distributed systems. This catalogue is the manual/LLM mutant pack:
each mutant falsifies one claim a system makes, and names the witness test
that should kill it. Apply one mutant at a time, expect red, revert, verify
a clean tree. Include a control mutant known to be caught. If the
control survives, stop: that is a finding, the run has no valid
control, and no claim verdict from it is proven until the
witness/harness is fixed and the run repeated.

How to read an entry: **Mutant** — the smallest change that breaks the claim.
**Witness** — the cheapest test level that can prove it (unit < contract <
integration < e2e; prefer the cheapest).

## Contents

- Quantities and totals
- Idempotency
- Retries and timeouts
- State machines
- Consistency and records
- Concurrency and ordering
- Boundary and validation
- Using this catalogue

## Quantities and totals

- Flip rounding mode (HALF_EVEN → HALF_UP). Witness: unit test on a
  half-unit boundary quantity.
- Swap scale or unit (minor/major unit ×100). Witness: unit/contract test
  asserting unit and scale on the stored record.
- Apply a surreserve after a discount instead of before (or the reverse).
  Witness: unit test where the order changes the total.
- Store `quantity` instead of `quantity - reserved` in the record. Witness:
  remaining-quantity assertion, not just response assertion.
- Flip the sign on a reversal/cancellation. Witness: before/after test on
  the remaining quantity.
- Truncate instead of round when aggregating. Witness: aggregate total over
  many small entries.

## Idempotency

- Drop the idempotency-key check entirely. Witness: same key + same payload
  twice → one effect, identical response.
- Scope the key per user instead of per account + operation. Witness: two
  accounts, same key → two independent effects.
- Store the result *after* the side effect instead of with/before it.
  Witness: crash/timeout between effect and store → retry must not repeat
  the effect.
- Return the cached response for a different payload hash under the same key.
  Witness: same key, different quantity → conflict error, no second effect.
- Expire the key at the TTL boundary incorrectly (off-by-one). Witness:
  clock-controlled test at exactly TTL.

## Retries and timeouts

- Retry a non-idempotent POST. Witness: provider call count stays 1.
- Retry on a 4xx (permanent) error. Witness: attempt count = 1 on 422.
- Max attempts off by one. Witness: exact attempt count on persistent 5xx.
- Backoff without cap or jitter. Witness: scheduled delays within bounds.
- Treat timeout as failure and repeat the effect instead of inquiring
  status. Witness: timeout after provider success → status inquiry, one
  effect.
- Circuit breaker half-open admits all traffic instead of a probe.
  Witness: concurrent calls during half-open → only the probe passes.

## State machines

- Allow a forbidden transition (DONE → PENDING). Witness: transition
  rejected, state unchanged.
- Skip the APPROVED check before completion. Witness: completion without
  approval fails.
- Mutate a terminal state. Witness: webhook after CANCELLED changes
  nothing.
- Out-of-order webhook overwrites newer state. Witness: deliver events out
  of order; final state is the newest by version/timestamp.
- Remove the optimistic-lock/version check. Witness: two concurrent updates,
  one wins, the other conflicts.

## Consistency and records

- Remaining-quantity check `>=` becomes `>` (reserving exactly what remains
  is rejected), or the reverse (over-reservation allowed). Witness: reserve
  exactly the remaining quantity.
- Accept a one-sided paired record. Witness: unpaired record rejected;
  totals always reconcile.
- Accept a duplicate external reference. Witness: same reference twice →
  second is a no-op or conflict, never a second record.
- Shift the batch cutoff timezone. Witness: entry at the cutoff boundary
  lands in the correct batch.
- Sum a partial batch as full. Witness: partial quantities reconcile to the
  remainder, not to zero.

## Concurrency and ordering

- Check-then-act without a lock (check remaining, then deduct). Witness:
  parallel deductions cannot overdraw the remaining quantity.
- Violate read-your-writes. Witness: write then immediate read sees it, or
  the API contract says explicitly when it may not.
- Event handler not deduplicated by event id. Witness: same event delivered
  twice → effect applied once.
- Saga compensation skipped or reordered. Witness: failure at step N runs
  compensations for N-1…1, in reverse order, each idempotent.

## Boundary and validation

- Limit equality inverted (`== limit` rejected instead of accepted, or the
  reverse). Witness: request exactly at the daily limit.
- Accept zero or negative quantities. Witness: validation error, no record.
- Accept unit mismatch between account and request. Witness: rejection
  before any side effect.
- Expired token boundary off by one day/second. Witness: clock-controlled
  test at the expiry instant.

## Using this catalogue

1. Pick the claims the change actually makes; do not run the whole catalogue.
2. For each claim, write the mutant and its witness before touching code.
3. Apply, run only the relevant tests, expect red. Green = survivor = finding.
4. Revert, verify clean tree, record the verdict.
5. A survivor here outranks any operator survivor: it is a domain claim with
   no witness.
