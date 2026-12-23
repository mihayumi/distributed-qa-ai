# Contributing

Thanks for trying distributed-qa-ai. The most useful contribution right now
is a field report: open an issue telling which stack and agent you tested
(Claude Code, Kiro, Copilot, Codex...), what worked, and where the skill
made the agent stumble.

## New adapters

Contributions of new language adapters are welcome. Please include:

- the adapter reference under `skills/mutation-testing/references/adapters/`;
- a runnable fictional example under `demo/`, wired into CI;
- the exact pinned tool version, and whether external execution works.

## Ground rules

- Examples must be fictional — no employer code, data, endpoints or names.
- Skills install nothing into a target repository without explicit approval.
- Numbers in reports and docs need a source and a version; never invent
  benchmarks.
- Keep skills AI-agnostic: no tool-exclusive syntax in the core text.

## Running the tests

```bash
python -m unittest discover -s tests
python demo/manual-mutation/run_mutants.py
```
