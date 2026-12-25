#!/usr/bin/env python3
"""Normalise a cargo-mutants outcomes.json to the standard mutant shape.

cargo-mutants writes ``mutants.out/outcomes.json`` with one entry per
scenario (baseline plus mutants). Each mutant entry carries a summary:
CaughtMutant (tests failed), MissedMutant (tests passed), Timeout,
Unviable (the mutant did not build) or Failure. Mapping to this
skill's standard statuses: caught -> Killed, missed -> Survived,
unviable -> CompileError (never counted as a kill), anything else
unexpected -> RuntimeError (suspicious, never counted as a kill).
Stdlib only.
"""
import json
import sys
from pathlib import Path

STATUS_BY_SUMMARY = {
    "CaughtMutant": "Killed",
    "MissedMutant": "Survived",
    "Timeout": "Timeout",
    "Unviable": "CompileError",
    "Failure": "RuntimeError",
    # A mutant scenario summarised as Success has no verdict we can
    # trust; report it as suspicious, never as killed.
    "Success": "RuntimeError",
}


def normalise(outcomes_path):
    """Return standard-shape mutants from a cargo-mutants outcomes.json."""
    data = json.loads(Path(outcomes_path).read_text(encoding="utf-8"))
    mutants = []
    for outcome in data.get("outcomes") or []:
        scenario = outcome.get("scenario")
        if not isinstance(scenario, dict) or "Mutant" not in scenario:
            continue  # baseline scenario: no mutant verdict
        mutant = scenario["Mutant"] or {}
        summary = outcome.get("summary")
        if summary not in STATUS_BY_SUMMARY:
            raise ValueError(f"unknown cargo-mutants summary: {summary!r}")
        status = STATUS_BY_SUMMARY[summary]
        span = mutant.get("span") or {}
        start = span.get("start") or {}
        mutants.append({
            "file": mutant.get("file", ""),
            "line": int(start.get("line") or 0),
            "status": status,
            "mutator": mutant.get("genre", ""),
            "description": mutant.get("name", ""),
            "killing_tests": [],
            "detected": status in ("Killed", "Timeout"),
        })
    return mutants


if __name__ == "__main__":
    print(json.dumps(normalise(sys.argv[1]), indent=2))
