#!/usr/bin/env python3
"""Normalise a PIT mutations.xml report into this skill's standard shape.

Output: JSON list of mutants with file, line, status, mutator, description
and killing tests. Statuses use the mutation-testing report-schema names:
Killed, Survived, NoCoverage, Timeout, RuntimeError, CompileError, Ignored.

PIT status mapping:
  KILLED -> Killed          SURVIVED -> Survived
  NO_COVERAGE -> NoCoverage TIMED_OUT -> Timeout
  RUN_ERROR / MEMORY_ERROR -> RuntimeError
  NON_VIABLE -> CompileError

Usage: normalise_pit_report.py mutations.xml > mutants.json
Feed the result into diff_score.py with the PR's changed ranges.
"""
import json
import sys
import xml.etree.ElementTree as ET

STATUS_MAP = {
    "KILLED": "Killed",
    "SURVIVED": "Survived",
    "NO_COVERAGE": "NoCoverage",
    "TIMED_OUT": "Timeout",
    "RUN_ERROR": "RuntimeError",
    "MEMORY_ERROR": "RuntimeError",
    "NON_VIABLE": "CompileError",
}


def text(elem, tag):
    child = elem.find(tag)
    return child.text.strip() if child is not None and child.text else ""


def parse_xml_hardened(path):
    """Parse XML from the target project without DTD/entity expansion.

    Reports and pom.xml come from the repository under test, so they
    are untrusted input: a DOCTYPE (internal subset, external entity)
    is rejected outright instead of being handed to the parser.
    """
    with open(path, "rb") as fh:
        data = fh.read()
    lowered = data.lower()
    if b"<!doctype" in lowered or b"<!entity" in lowered:
        raise ValueError(
            f"refusing XML with DOCTYPE/entities: {path} "
            "(untrusted project file; DTDs are not needed here)")
    return ET.fromstring(data)


def normalise(path):
    root = parse_xml_hardened(path)
    mutants = []
    for m in root.iter("mutation"):
        raw_status = m.get("status", "")
        if raw_status not in STATUS_MAP:
            raise ValueError(f"unknown PIT status: {raw_status!r}")
        status = STATUS_MAP[raw_status]
        source_file = text(m, "sourceFile")
        mutated_class = text(m, "mutatedClass")
        # PIT reports only the file name; rebuild a path-like identifier from
        # the package so changed-range matching has something stable to use.
        package = mutated_class.rsplit(".", 1)[0].replace(".", "/") if "." in mutated_class else ""
        file = f"{package}/{source_file}" if package else source_file
        mutants.append({
            "file": file,
            "line": int(text(m, "lineNumber") or 0),
            "status": status,
            "mutator": text(m, "mutator").rsplit(".", 1)[-1],
            "description": text(m, "description"),
            "killing_tests": [t for t in (text(m, "killingTests") or text(m, "killingTest")).split("|") if t],
            "detected": m.get("detected") == "true",
        })
    return mutants


def main():
    if len(sys.argv) != 2:
        sys.exit("usage: normalise_pit_report.py mutations.xml")
    try:
        mutants = normalise(sys.argv[1])
    except (OSError, ValueError, ET.ParseError) as error:
        sys.exit(f"error: {error}")
    print(json.dumps(mutants, indent=2))


if __name__ == "__main__":
    main()
