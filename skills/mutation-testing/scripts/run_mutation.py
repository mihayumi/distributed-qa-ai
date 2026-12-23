#!/usr/bin/env python3
"""External mutation runner: copy, preflight, mutate, normalise, audit.

The target project is never modified. It is copied to a temporary
directory (excluding .git, node_modules, target, build and reports),
dependencies are installed in the copy for Stryker (npm ci when a
lockfile exists, else npm install; --skip-install to opt out), a
preflight reference test run must pass there, the mutation tool runs
in the copy with a pinned version, and the report is normalised into
this skill's standard shape. A result.json audit trail is written to
--out, outside the target repository.

Tools:
  pit      mvn org.pitest:pitest-maven:<version>:mutationCoverage
  stryker  npx --yes @stryker-mutator/core@<version> run
  manual   one exact file replacement + witness command, then restore

Manual mode applies a single replacement in the copy, runs the witness
command (which must pass on the unmutated copy first), restores the
file, verifies the restore by hash, and records the verdict:
witness red = Killed, witness green = Survived.

Examples:
  run_mutation.py --project . --tool pit --out /tmp/mut-out \\
      --changed-ranges changed_ranges.json
  run_mutation.py --project . --tool stryker --out /tmp/mut-out --dry-run
  run_mutation.py --project . --tool manual --out /tmp/mut-out \\
      --file src/pay.py --find "amount > balance" \\
      --replace "amount >= balance" --claim "exact-balance charge" \\
      --witness "python -m pytest -q tests/test_pay.py"

Exit codes: 0 run completed (survivors are findings, not failures),
2 preflight failed, 3 mutation/report error, 4 usage or apply error.
Stdlib only.
"""
import argparse
import hashlib
import json
import shlex
import shutil
import subprocess
import sys
import tempfile
import time
from collections import Counter
from datetime import datetime, timezone
from pathlib import Path

sys.path.insert(0, str(Path(__file__).parent))
from diff_score import scope as diff_scope, score as diff_score  # noqa: E402
from normalise_pit_report import normalise as normalise_pit  # noqa: E402

EXCLUDED_DIRS = {".git", "node_modules", "target", "build", "reports",
                 "__pycache__", ".gradle", ".stryker-tmp"}
# Pinned defaults; override with --version. Verify current releases
# before relying on these numbers.
DEFAULT_VERSIONS = {"pit": "1.17.4", "stryker": "10.1.1"}
DEFAULT_PREFLIGHT = {"pit": "mvn -q test", "stryker": "npm test"}
STRYKER_STATUSES = {"Killed", "Survived", "NoCoverage", "Timeout",
                    "RuntimeError", "CompileError", "Ignored"}


def now():
    return datetime.now(timezone.utc).isoformat(timespec="seconds")


def copy_project(project, dest):
    """Copy project to dest, excluding build/VCS/report directories."""
    def ignore(_dir, names):
        return [n for n in names if n in EXCLUDED_DIRS]
    shutil.copytree(project, dest, ignore=ignore)
    return Path(dest)


def run_command(command, cwd, timeout=None):
    started = time.monotonic()
    try:
        proc = subprocess.run(command, shell=True, cwd=cwd, timeout=timeout,
                              capture_output=True, text=True)
        code, out = proc.returncode, (proc.stdout or "") + (proc.stderr or "")
    except subprocess.TimeoutExpired as exc:
        code, out = None, f"timeout after {timeout}s: {exc}"
    return {
        "command": command,
        "exit_code": code,
        "passed": code == 0,
        "duration_s": round(time.monotonic() - started, 3),
        "output_tail": out[-2000:],
    }


def install_command(copy_dir):
    """Dependency install for the temp copy (node_modules is excluded).

    Without this, tools like Vitest are missing in the copy and the
    preflight fails with "vitest: not found". npm ci when a lockfile
    exists (reproducible), npm install otherwise.
    """
    if (Path(copy_dir) / "package-lock.json").is_file():
        return "npm ci"
    return "npm install"


def mutation_command(tool, version, copy_dir):
    if tool == "pit":
        reports = Path(copy_dir) / "target" / "pit-reports"
        return (f"mvn org.pitest:pitest-maven:{version}:mutationCoverage "
                f"-DoutputFormats=XML -DreportsDirectory={shlex.quote(str(reports))} "
                f"-DtimestampedReports=false")
    if tool == "stryker":
        return f"npx --yes @stryker-mutator/core@{version} run"
    raise ValueError(f"no mutation command for tool {tool!r}")


def find_report(tool, copy_dir):
    pattern = "mutations.xml" if tool == "pit" else "mutation.json"
    candidates = sorted(Path(copy_dir).rglob(pattern),
                        key=lambda p: p.stat().st_mtime)
    return candidates[-1] if candidates else None


def normalise_stryker(path):
    """Normalise a Stryker mutation.json report to the standard shape."""
    try:
        from normalise_stryker_report import normalise as external
        return external(path)
    except ImportError:
        pass
    data = json.loads(Path(path).read_text(encoding="utf-8"))
    mutants = []
    for file, info in (data.get("files") or {}).items():
        for m in info.get("mutants") or []:
            status = m.get("status", "")
            if status not in STRYKER_STATUSES:
                raise ValueError(f"unknown Stryker status: {status!r}")
            mutants.append({
                "file": file,
                "line": int(((m.get("location") or {}).get("start") or {}).get("line") or 0),
                "status": status,
                "mutator": m.get("mutatorName", ""),
                "description": m.get("description", ""),
                "killing_tests": m.get("killedBy") or [],
                "detected": status in ("Killed", "Timeout"),
            })
    return mutants


def summarise(mutants, changed_ranges=None):
    counts = Counter(m["status"] for m in mutants)
    summary = {"total": len(mutants), "counts": dict(counts), "diff": None}
    if changed_ranges:
        scoped = diff_scope(mutants, changed_ranges)
        summary["diff"] = {"scoped_mutants": len(scoped), **diff_score(scoped)}
        if not scoped:
            summary["diff"]["note"] = "no mutants in diff"
    return summary


def survivor_keys(mutants):
    return {(m["file"], m["line"], m["mutator"])
            for m in mutants if m["status"] in ("Survived", "NoCoverage")}


def manual_run(args, copy_dir, result):
    """Apply one replacement in the copy, witness it, restore, verdict."""
    target = Path(copy_dir) / args.file
    if not target.is_file():
        raise ValueError(f"manual file not found in copy: {args.file}")
    original = target.read_text(encoding="utf-8")
    if original.count(args.find) != 1:
        raise ValueError(
            f"--find must occur exactly once in {args.file} "
            f"(found {original.count(args.find)})")
    digest = hashlib.sha256(original.encode()).hexdigest()

    result["preflight"] = run_command(args.witness, copy_dir, args.timeout)
    if not result["preflight"]["passed"]:
        result["notes"].append(
            "witness failed on unmutated code; verdict would be meaningless")
        return 2

    verdicts = []
    try:
        target.write_text(original.replace(args.find, args.replace),
                          encoding="utf-8")
        runs = 2 if args.rerun else 1
        for _ in range(runs):
            run = run_command(args.witness, copy_dir, args.timeout)
            result.setdefault("witness_runs", []).append(run)
            verdicts.append("Survived" if run["passed"] else "Killed")
    finally:
        target.write_text(original, encoding="utf-8")
    restored = hashlib.sha256(
        target.read_text(encoding="utf-8").encode()).hexdigest() == digest
    verdict = verdicts[0] if len(set(verdicts)) == 1 else "Unstable"
    result["manual"] = {
        "file": args.file, "find": args.find, "replace": args.replace,
        "claim": args.claim, "verdict": verdict, "restored": restored,
    }
    result["counts"] = {verdict: 1}
    if verdict == "Unstable":
        result["unstable_note"] = (
            "witness disagreed across reruns; treat as flaky, not a verdict")
    if not restored:
        result["notes"].append("WARNING: restore hash mismatch in copy")
        return 3
    return 0


def tool_run(args, copy_dir, result):
    if args.tool == "stryker" and not getattr(args, "skip_install", False):
        result["install"] = run_command(
            install_command(copy_dir), copy_dir, args.timeout)
        if not result["install"]["passed"]:
            result["notes"].append(
                "dependency install failed in the temp copy; "
                "preflight and mutation were not run")
            return 3
    preflight_cmd = args.preflight or DEFAULT_PREFLIGHT[args.tool]
    result["preflight"] = run_command(preflight_cmd, copy_dir, args.timeout)
    if not result["preflight"]["passed"]:
        result["notes"].append(
            "preflight reference run failed; mutation on a red/flaky "
            "suite is meaningless, so the tool was not run")
        return 2

    command = mutation_command(args.tool, result["version"], copy_dir)
    result["mutation"] = run_command(command, copy_dir, args.timeout)
    report = find_report(args.tool, copy_dir)
    if report is None:
        result["notes"].append(
            f"no report found after mutation command "
            f"(exit {result['mutation']['exit_code']})")
        return 3
    result["report_path"] = str(report)
    normalise = normalise_pit if args.tool == "pit" else normalise_stryker
    mutants = normalise(report)
    changed = (json.loads(Path(args.changed_ranges).read_text(encoding="utf-8"))
               if args.changed_ranges else None)
    result.update(summarise(mutants, changed))
    result["mutants"] = mutants

    if args.rerun:
        rerun = run_command(command, copy_dir, args.timeout)
        result["rerun"] = rerun
        report2 = find_report(args.tool, copy_dir)
        if report2 is not None:
            unstable = survivor_keys(mutants) ^ survivor_keys(normalise(report2))
            result["unstable_mutants"] = [
                {"file": f, "line": line, "mutator": mut}
                for f, line, mut in sorted(unstable)]
            if unstable:
                result["unstable_note"] = (
                    f"{len(unstable)} mutant(s) changed verdict across "
                    "reruns; classify as unstable/flaky, not killed/survived")
    return 0


def build_plan(args):
    version = args.version or DEFAULT_VERSIONS.get(args.tool)
    plan = {
        "project": str(Path(args.project).resolve()),
        "tool": args.tool,
        "version": version,
        "out": str(Path(args.out).resolve()) if args.out else None,
        "excluded_dirs": sorted(EXCLUDED_DIRS),
        "preflight": (args.witness if args.tool == "manual"
                      else args.preflight or DEFAULT_PREFLIGHT.get(args.tool)),
        "mutation_command": (None if args.tool == "manual" else
                             mutation_command(args.tool, version, "<temp-copy>")),
        "install_command": (
            install_command(args.project)
            if args.tool == "stryker"
            and not getattr(args, "skip_install", False) else None),
        "changed_ranges": args.changed_ranges,
        "rerun": args.rerun,
        "original_modified": False,
    }
    if args.tool == "manual":
        plan["manual"] = {"file": args.file, "find": args.find,
                          "replace": args.replace, "claim": args.claim,
                          "witness": args.witness}
    return plan


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--project", required=True)
    parser.add_argument("--tool", required=True,
                        choices=["pit", "stryker", "manual"])
    parser.add_argument("--out", help="directory for result.json (outside repo)")
    parser.add_argument("--version", help="pinned tool version override")
    parser.add_argument("--preflight", help="reference test command override")
    parser.add_argument("--changed-ranges", help="changed_ranges.json path")
    parser.add_argument("--timeout", type=int, help="per-command timeout, seconds")
    parser.add_argument("--rerun", action="store_true",
                        help="run twice; verdict changes are marked unstable")
    parser.add_argument("--skip-install", action="store_true",
                        help="stryker: do not run npm ci/install in the copy")
    parser.add_argument("--keep-copy", action="store_true",
                        help="keep the temporary copy for inspection")
    parser.add_argument("--dry-run", action="store_true",
                        help="print the plan as JSON; execute nothing")
    parser.add_argument("--file", help="manual: file to mutate, relative to project")
    parser.add_argument("--find", help="manual: exact text to replace (once)")
    parser.add_argument("--replace", help="manual: replacement text")
    parser.add_argument("--claim", default="", help="manual: claim falsified")
    parser.add_argument("--witness", help="manual: witness test command")
    args = parser.parse_args(argv)

    if args.tool == "manual" and not all(
            [args.file, args.find, args.replace is not None, args.witness]):
        parser.error("manual mode requires --file, --find, --replace, --witness")
    project = Path(args.project)
    if not project.is_dir():
        parser.error(f"project not found: {args.project}")

    plan = build_plan(args)
    if args.dry_run:
        print(json.dumps({"dry_run": True, "plan": plan}, indent=2))
        return 0

    result = {
        "schema_version": 1,
        "tool": args.tool,
        "version": plan["version"],
        "project": plan["project"],
        "started_at": now(),
        "dry_run": False,
        "install": None,
        "preflight": None,
        "mutation": None,
        "counts": {},
        "diff": None,
        "unstable_note": None,
        "notes": [],
        "original_modified": False,
    }
    tmp = tempfile.mkdtemp(prefix="mutation-run-")
    copy_dir = Path(tmp) / "project"
    try:
        copy_project(project, copy_dir)
        if args.tool == "manual":
            code = manual_run(args, copy_dir, result)
        else:
            code = tool_run(args, copy_dir, result)
    except (ValueError, OSError) as exc:
        result["notes"].append(f"error: {exc}")
        code = 4 if args.tool == "manual" else 3
    finally:
        result["finished_at"] = now()
        if args.keep_copy:
            result["copy_dir"] = str(copy_dir)
        else:
            shutil.rmtree(tmp, ignore_errors=True)
    if args.out:
        out = Path(args.out)
        out.mkdir(parents=True, exist_ok=True)
        (out / "result.json").write_text(
            json.dumps(result, indent=2) + "\n", encoding="utf-8")
    print(json.dumps({k: result[k] for k in
                      ("tool", "version", "counts", "diff",
                       "unstable_note", "notes") if k in result}, indent=2))
    if "manual" in result:
        print(json.dumps({"manual": result["manual"]}, indent=2))
    return code


if __name__ == "__main__":
    sys.exit(main())
