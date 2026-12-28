#!/usr/bin/env python3
"""Normalise a Stryker JSON report to the skill's mutant list.

Usage: normalise_stryker_report.py reports/mutation/mutation.json
"""
import json
import sys

STATUSES = {
    "Killed", "Survived", "NoCoverage", "Timeout",
    "RuntimeError", "CompileError", "Ignored",
}


def normalise(path):
    with open(path, encoding="utf-8") as handle:
        report = json.load(handle)
    if "files" not in report:
        raise ValueError("not a Stryker report: missing 'files'")
    tests = {
        test["id"]: test["name"]
        for test_file in report.get("testFiles", {}).values()
        for test in test_file.get("tests", [])
    }
    mutants = []
    for file, data in report["files"].items():
        for m in data["mutants"]:
            if m["status"] not in STATUSES:
                raise ValueError(f"unknown Stryker status: {m['status']!r}")
            mutants.append({
                "file": file.replace("\\", "/"),
                "line": m["location"]["start"]["line"],
                "mutator": m["mutatorName"],
                "status": m["status"],
                "replacement": m.get("replacement", ""),
                "description": m.get("description", ""),
                "status_reason": m.get("statusReason", ""),
                "killing_tests": [tests.get(i, i) for i in m.get("killedBy", [])],
            })
    return mutants


if __name__ == "__main__":
    if len(sys.argv) != 2:
        sys.exit("usage: normalise_stryker_report.py mutation.json")
    try:
        result = normalise(sys.argv[1])
    except (OSError, ValueError, KeyError) as error:
        sys.exit(f"error: {error}")
    print(json.dumps(result, indent=2))
