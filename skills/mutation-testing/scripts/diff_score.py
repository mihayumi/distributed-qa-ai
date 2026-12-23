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


def in_ranges(file, line, ranges):
    return any(start <= line <= end for start, end in ranges.get(file, []))


def score(mutants):
    counts = Counter(m["status"] for m in mutants)
    detected = sum(counts[s] for s in DETECTED)
    undetected = sum(counts[s] for s in UNDETECTED)
    valid = detected + undetected
    equivalents = counts.get("Equivalent", 0)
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


def main():
    mutants = json.load(open(sys.argv[1]))
    ranges = json.load(open(sys.argv[2]))
    scoped = [m for m in mutants if in_ranges(m["file"], m["line"], ranges)]
    print(json.dumps({"scoped_mutants": len(scoped), **score(scoped)}, indent=2))


if __name__ == "__main__":
    main()
