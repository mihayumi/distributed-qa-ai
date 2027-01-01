#!/usr/bin/env python3
"""Normalise a mutmut 3.x result tree to the standard mutant shape.

mutmut writes per-source-file ``*.py.meta`` JSON files under its
``mutants/`` directory, mirroring the source tree. Each meta file maps
mutant keys to the test-run exit code and the source span. Exit codes
follow mutmut's own status table (stats.py): 1/3 killed, 0 survived,
5/33 no tests, 36/255 timeout, 34 skipped, 37 caught by type check,
anything else suspicious. Stdlib only.
"""
import json
import sys
from pathlib import Path

STATUS_BY_EXIT_CODE = {
    1: "Killed", 3: "Killed", 0: "Survived", 5: "NoCoverage",
    33: "NoCoverage", 36: "Timeout", 255: "Timeout", 24: "Timeout",
    152: "Timeout", -24: "Timeout", 34: "Ignored",
    37: "Killed",  # caught by type check: detected, like a kill
    -11: "RuntimeError", -9: "RuntimeError",
}


def normalise(mutants_dir):
    """Return standard-shape mutants from a mutmut ``mutants/`` tree."""
    root = Path(mutants_dir)
    mutants = []
    for meta in sorted(root.rglob("*.py.meta")):
        data = json.loads(meta.read_text(encoding="utf-8"))
        source = meta.relative_to(root).as_posix()[:-len(".meta")]
        spans = data.get("source_span_by_key") or {}
        for key, exit_code in sorted(
                (data.get("exit_code_by_key") or {}).items()):
            if exit_code is None:
                continue  # not checked: no verdict to report
            status = STATUS_BY_EXIT_CODE.get(exit_code, "RuntimeError")
            span = spans.get(key) or [0]
            mutants.append({
                "file": source,
                "line": int(span[0] or 0),
                "status": status,
                "mutator": key.rsplit("__mutmut_", 1)[0].rsplit(".", 1)[-1],
                "description": key,
                "killing_tests": [],  # mutmut does not record them
                "exit_code": exit_code,
                "detected": status in ("Killed", "Timeout"),
            })
    return mutants


if __name__ == "__main__":
    if len(sys.argv) != 2:
        sys.exit("usage: normalise_mutmut_report.py mutants-dir")
    try:
        print(json.dumps(normalise(sys.argv[1]), indent=2))
    except (OSError, ValueError, KeyError) as error:
        sys.exit(f"error: {error}")
