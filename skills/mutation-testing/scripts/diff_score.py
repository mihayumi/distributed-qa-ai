#!/usr/bin/env python3
"""Recompute a diff-true mutation score from a normalised report.

Input: JSON list of mutants, each with file, line and status
(Killed, Survived, NoCoverage, Timeout, RuntimeError, CompileError, Ignored),
plus a JSON map of changed ranges: {"path/File.java": [[start, end], ...]}.

Detected = Killed + Timeout. Undetected = Survived + NoCoverage.
Valid = detected + undetected. Equivalents are reported separately and never
silently removed: pass them with status "Equivalent" to see both scores.

Usage: diff_score.py mutants.json changed_ranges.json
"""
import json
import sys
from collections import Counter

DETECTED = {"Killed", "Timeout"}
UNDETECTED = {"Survived", "NoCoverage"}


KNOWN = DETECTED | UNDETECTED | {"RuntimeError", "CompileError", "Ignored", "Equivalent"}


def match_key(file, ranges):
    """Return the changed path that refers to `file`, or None.

    Reports use package paths (com/x/A.java) while git diff uses repository
    paths (src/main/java/com/x/A.java), so match on a path-segment suffix.
    """
    keys = [k for k in ranges if k == file or k.endswith("/" + file)]
    if len(keys) > 1:
        raise ValueError(f"ambiguous path {file}: {keys}")
    return keys[0] if keys else None


def scope(mutants, ranges):
    matched = [(m, match_key(m["file"], ranges)) for m in mutants]
    if mutants and ranges and not any(key for _, key in matched):
        raise ValueError("no changed path matches any file in the report")
    return [
        m for m, key in matched
        if key and any(start <= m["line"] <= end for start, end in ranges[key])
    ]


def score(mutants):
    counts = Counter(m["status"] for m in mutants)
    unknown = set(counts) - KNOWN
    if unknown:
        raise ValueError(f"unknown status: {sorted(unknown)}")
    detected = sum(counts[s] for s in DETECTED)
    undetected = sum(counts[s] for s in UNDETECTED)
    equivalents = counts.get("Equivalent", 0)
    valid = detected + undetected + equivalents
    return {
        "counts": dict(counts),
        "detected": detected,
        "undetected": undetected,
        "valid": valid,
        "diff_score": round(detected / valid, 4) if valid else None,
        "equivalents": equivalents,
        "diff_score_excl_equivalents": (
            round(detected / (valid - equivalents), 4)
            if equivalents and valid > equivalents
            else None
        ),
    }


def load(path):
    with open(path, encoding="utf-8") as handle:
        return json.load(handle)


def main():
    if len(sys.argv) != 3:
        sys.exit("usage: diff_score.py mutants.json changed_ranges.json")
    try:
        scoped = scope(load(sys.argv[1]), load(sys.argv[2]))
        result = score(scoped)
    except (OSError, ValueError) as error:
        sys.exit(f"error: {error}")
    print(json.dumps({"scoped_mutants": len(scoped), **result}, indent=2))


if __name__ == "__main__":
    main()
