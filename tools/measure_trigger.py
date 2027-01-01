#!/usr/bin/env python3
"""Measure the real trigger rate of the mutation-testing skill.

BENCHMARK.md reports a keyword-proxy score: it greps the description text for
trigger words. That is not a model decision. This script measures the real
thing: it shows a model the same metadata an agent has at startup (name +
description from SKILL.md) and asks whether it would activate the skill for
each labelled query in evals/trigger-queries.json.

Requires ANTHROPIC_API_KEY in the environment.

This is a development tool for this repository. It deliberately lives
outside skills/mutation-testing/ so the installed skill package never
contains a script that reads an API key or calls a model API; it is
never executed during normal use of the skill.

Usage:
    python tools/measure_trigger.py --model <model-id>
    python tools/measure_trigger.py --model <model-id> --fail-under 0.9
"""

import argparse
import datetime
import json
import os
import re
import sys
import time
import urllib.error
import urllib.request
from pathlib import Path

REPO = Path(__file__).resolve().parent.parent
SKILL = REPO / "skills" / "mutation-testing"
SKILL_MD = SKILL / "SKILL.md"
QUERIES = SKILL / "evals" / "trigger-queries.json"
API_URL = "https://api.anthropic.com/v1/messages"
API_VERSION = "2023-06-01"
RETRYABLE = {429, 500, 502, 503, 529}


def read_frontmatter(path):
    """Return top-level frontmatter fields as a flat dict."""
    text = path.read_text(encoding="utf-8")
    if not text.startswith("---"):
        sys.exit(f"{path} has no YAML frontmatter")
    block = text.split("---", 2)[1]
    fields = {}
    key = None
    for line in block.splitlines():
        if not line.strip():
            continue
        if not line[0].isspace() and ":" in line:
            key, _, value = line.partition(":")
            key = key.strip()
            value = value.strip()
            fields[key] = "" if value in (">", ">-", "|", "|-") else value
        elif key is not None:
            fields[key] = f"{fields[key]} {line.strip()}".strip()
    return fields, block


def build_system(name, description):
    return (
        "You are an AI agent deciding whether to activate an available skill.\n\n"
        f"Skill name: {name}\n"
        "Skill description:\n"
        f"{description}\n\n"
        "For the user message below, decide whether this skill applies. "
        "Answer YES or NO on the first line, then one short sentence of reason."
    )


def ask(api_key, model, system, message):
    payload = {
        "model": model,
        "max_tokens": 120,
        "temperature": 0,
        "system": system,
        "messages": [{"role": "user", "content": message}],
    }
    request = urllib.request.Request(
        API_URL,
        data=json.dumps(payload).encode("utf-8"),
        headers={
            "content-type": "application/json",
            "x-api-key": api_key,
            "anthropic-version": API_VERSION,
        },
        method="POST",
    )
    failure = None
    for attempt in range(3):
        try:
            with urllib.request.urlopen(request, timeout=120) as response:
                body = json.load(response)
            return "".join(part.get("text", "") for part in body.get("content", [])).strip()
        except urllib.error.HTTPError as error:
            if error.code not in RETRYABLE:
                detail = error.read().decode("utf-8", "replace")
                sys.exit(f"API error {error.code}: {detail}")
            failure = error
        except urllib.error.URLError as error:
            failure = error
        time.sleep(2**attempt)
    sys.exit(f"API unreachable after 3 attempts: {failure}")


def parse_decision(text):
    first = text.strip().splitlines()[0].strip().upper() if text.strip() else ""
    if first.startswith("YES"):
        return True
    if first.startswith("NO"):
        return False
    return None


def reason(text):
    lines = [line.strip() for line in text.strip().splitlines() if line.strip()]
    return " ".join(lines[1:])[:300]


def main():
    parser = argparse.ArgumentParser(description="Measure live-model trigger rate")
    parser.add_argument("--model", required=True, help="model id to test")
    parser.add_argument("--out", default="trigger-report.json", help="where to write the report")
    parser.add_argument("--limit", type=int, default=0, help="first N queries only (0 = all)")
    parser.add_argument("--fail-under", type=float, default=0.0, help="exit 1 below this accuracy")
    args = parser.parse_args()

    api_key = os.environ.get("ANTHROPIC_API_KEY")
    if not api_key:
        sys.exit("ANTHROPIC_API_KEY is not set")

    fields, block = read_frontmatter(SKILL_MD)
    name = fields.get("name", "")
    description = fields.get("description", "").strip()
    if len(description) > 1 and description[0] == description[-1] == '"':
        description = description[1:-1]
    if not name or not description:
        sys.exit("SKILL.md frontmatter is missing name or description")
    version_match = re.search(r"^\s*version:\s*\"?([^\"\n]+)\"?\s*$", block, re.M)
    skill_version = version_match.group(1).strip() if version_match else ""
    system = build_system(name, description)

    data = json.loads(QUERIES.read_text(encoding="utf-8"))
    queries = data["queries"][: args.limit] if args.limit else data["queries"]

    counts = {"tp": 0, "fp": 0, "fn": 0, "tn": 0, "error": 0}
    results = []
    for index, item in enumerate(queries, 1):
        text = ask(api_key, args.model, system, item["query"])
        fired = parse_decision(text)
        expected = bool(item["should_trigger"])
        if fired is None:
            outcome = "error"
        elif fired and expected:
            outcome = "tp"
        elif fired and not expected:
            outcome = "fp"
        elif expected:
            outcome = "fn"
        else:
            outcome = "tn"
        counts[outcome] += 1
        results.append(
            {
                "query": item["query"],
                "should_trigger": expected,
                "fired": fired,
                "outcome": outcome,
                "reason": reason(text),
            }
        )
        print(f"[{index}/{len(queries)}] {outcome.upper():5} {item['query'][:70]}")

    scored = len(queries) - counts["error"]
    accuracy = round((counts["tp"] + counts["tn"]) / scored, 4) if scored else None
    report = {
        "skill": name,
        "skill_version": skill_version,
        "model": args.model,
        "date": datetime.date.today().isoformat(),
        "queries": len(queries),
        "counts": counts,
        "accuracy": accuracy,
        "false_negatives": [r["query"] for r in results if r["outcome"] == "fn"],
        "false_positives": [r["query"] for r in results if r["outcome"] == "fp"],
        "results": results,
    }
    Path(args.out).write_text(
        json.dumps(report, indent=2, ensure_ascii=False) + "\n", encoding="utf-8"
    )
    print(
        f"\naccuracy {accuracy}  tp={counts['tp']} fp={counts['fp']} "
        f"fn={counts['fn']} tn={counts['tn']} error={counts['error']}"
    )
    print(f"report: {args.out}")
    if args.fail_under and (accuracy is None or accuracy < args.fail_under):
        sys.exit(f"accuracy {accuracy} is below --fail-under {args.fail_under}")


if __name__ == "__main__":
    main()
