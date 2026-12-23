# Stryker payment example

Fictional code. Requires Node.js 22.12 or later.

```bash
npm ci
npm test
npm run mutation
```

Expected finding: one mutant survives, `>` changed to `>=` in the balance
check. No test charges exactly the available balance. Add that test and run
again to kill it.

`.npmrc` sets `legacy-peer-deps` because npm 10.9 fails to resolve the peer
dependency tree otherwise.
