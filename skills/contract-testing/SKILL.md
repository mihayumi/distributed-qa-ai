---
name: contract-testing
description: Plans and verifies consumer-driven contract testing for HTTP APIs and events, and flags breaking changes. Use when the user mentions contract tests, Pact, API or event schema compatibility, or changes a payload shared between a provider and its consumers. Installs no tooling without approval.
---

# Contract Testing

E2E tests prove a journey works today. Contract tests prove provider and
consumer still agree tomorrow — without spinning up the whole system.
This skill is about the method, not a specific tool.

## When to use

- A provider API changes and consumers learn about it in production.
- A consumer depends on fields, status codes, or error shapes nobody pinned down.
- Events cross service boundaries and schema drift breaks downstream silently.
- Money, idempotency, or retries are involved: agreement must be explicit,
  not assumed from a happy-path demo.

## Step 1 — Discover before deciding

Inspect the repository and the services involved first. Do not assume a tool.

1. Is contract testing already configured? Check test suites, CI workflows,
   pact/contract files, and schema registries. If yes, use that setup and
   its conventions. Never replace a working setup without approval.
2. Who are the consumers and providers? A contract without a named consumer
   is just documentation.
3. What transport and format: HTTP/JSON, events, gRPC? That bounds the options.
4. How are tests normally run here? Contract runs must reuse that setup.

## Step 2 — Propose one, with criteria; install nothing silently

If no suitable setup exists, recommend exactly one approach, justified
against these criteria, and wait for approval before adding anything to
a repository or CI pipeline:

- **Fit:** native to the provider/consumer languages and test runners.
- **Consumer-driven:** consumers state expectations; the provider verifies
  against them. Not provider-published schemas alone.
- **Breaking-change visibility:** a broken expectation fails loudly, with
  the diff between expected and actual — field, type, status, or shape.
- **CI-cheap:** verification runs in minutes without full environments;
  a stub provider for consumer tests, a recorded pact for provider tests.
- **Maintained:** recent releases, active community, no abandonware.

Where possible, verify from outside first: run the provider verifier (or
schema checks) as an external script against a deployed/stub provider,
with a pinned tool version and a cache outside the project — the same
discipline as the mutation-testing skill. Committing contracts and
wiring verification into CI is a separate, team-level decision; this
skill may propose it, never do it silently.

Known examples (reference only — verify current status before recommending):
Pact (multi-language, consumer-driven), Spring Cloud Contract (JVM),
schema/OpenAPI diffing for breaking-change checks, and your schema
registry's compatibility mode for events.

## Step 3 — Pin what actually matters

A useful contract pins the agreements consumers rely on, not every field:

- **Request:** required headers (including idempotency keys), path/query
  parameters, and body fields the provider reads — with types and formats.
- **Response:** status codes per outcome, fields consumers actually read,
  money as decimal + currency (never float), timestamps with timezone,
  and the error payload shape for every documented failure mode.
- **Events:** schema version, required fields, and compatibility rule
  (backward / forward / full) for each topic.
- **Evolution:** additive changes are compatible; removals, renames,
  type narrowing, and new required fields are breaking — say so explicitly
  in the report, do not let them slip through as "minor changes".

Avoid pinning volatile values (generated IDs, exact timestamps) — match
them by pattern. A contract that pins everything fails on noise and
gets ignored.

## Step 4 — Verify both sides

1. **Consumer side:** run consumer tests against the stub provider.
   A failure here means the consumer expects something nobody promised.
2. **Provider side:** replay the recorded expectations against the real
   provider. A failure here is a breaking change — name the consumer
   that breaks, not just the field that changed.
3. **Negative cases:** unknown status codes, malformed money, missing
   idempotency key, and duplicate delivery (for events) are contract
   questions too. Test them at this layer, not only in E2E.

## Step 5 — Report with evidence

Report: consumers/providers covered, tool or external check used,
expectations verified, breaking changes found (with the exact diff),
and non-breaking changes noted. Attach real command output.
Never invent a passing verification, and never weaken an expectation
to make a provider change pass without the consumer owner's agreement.
