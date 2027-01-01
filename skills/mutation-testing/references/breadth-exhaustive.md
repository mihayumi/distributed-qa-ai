# Breadth second pass and exhaustive mode

### Breadth second pass (within approved scope)

After the first claim-based sweep, before reporting, run one breadth pass inside the same approved scope and budget. Widen the mutant sweep before stopping: do not stop at the first top survivors. Explicitly probe, where the code has them: (1) state reuse across executions/instances, (2) ignored options and default values/overrides, (3) side effects after abort/cancel, (4) event/callback payloads, (5) delegate/helper state across calls. Each probe is a mutant with red/green witness proof or a labelled equivalent/dead-code verdict. Keep all gates: estimate cost, approval for expensive widening, no invented score, no repo pollution, witnesses proposed not merged. Report breadth probes separately from claim mutants, with time spent, so amplitude never masquerades as a score.

### Exhaustive mode (optional, only when the user asks to catch everything)

Default stays scoped and fast, especially for a PR diff. When the user asks to run on the whole application, the whole project, or to audit a module, suggest exhaustive mode before starting, state the cost cap (max probes, max time), and get approval first; exhaustive can mean several times the default sweep. When the user explicitly asks for exhaustive coverage ("catch everything", "pega tudo", no gaps left), switch to coverage-guided saturation inside the approved scope:

1. State the cost cap first (max probes, max time) and get approval; exhaustive can mean several times the default sweep.
2. Map every branch/line in scope. Each one gets at least one mutant probe, or a labelled equivalent/dead-code verdict with evidence. Unprobed branches are listed, never silently skipped.
3. Run in rounds. After the claim sweep and breadth pass, keep generating probes per class (state reuse, options/defaults, abort/cancel effects, event payloads, delegate/helper state, boundary/formula drift) until saturation: two consecutive rounds produce no new survivor class.
4. Every survivor gets red/green witness proof or an equivalent verdict. Report per round: probes, new survivors, cumulative coverage of branches, wall time spent, and where the cap stopped the sweep.
5. Keep all gates: no invented score (a saturated probe set is not a mutation score unless a tool measured it), no repo pollution, witnesses proposed not merged, approval before exceeding the cap.

Exhaustive trades time and tokens for amplitude; say so before starting, and recommend the default scoped mode for a PR diff unless the user accepts that cost.

