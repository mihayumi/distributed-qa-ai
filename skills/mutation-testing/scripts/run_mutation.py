#!/usr/bin/env python3
"""External mutation runner: copy, preflight, mutate, normalise, audit.

The target project is never modified. It is copied to a temporary
directory (excluding .git, node_modules, target, build and reports),
dependencies are installed in the copy for Stryker with the package
manager discovered from package.json/lockfiles (never silently swapped;
--skip-install to opt out), a preflight reference test run must pass
there, the mutation tool runs in the copy with a pinned version, and
the report is normalised into this skill's standard shape. A
result.json audit trail is written to --out, outside the target
repository.

Tools:
  pit      mvn org.pitest:pitest-maven:<version>:mutationCoverage,
           optionally scoped with --target-classes/--target-tests;
           a JUnit 5 plugin dependency is added to the copy's pom.xml
           only when JUnit 5 is detected or --junit5 is passed
  stryker  pinned StrykerJS in the copy, optionally scoped with
           --mutate/--test-files and a named --test-runner whose
           declared version is checked against a known-compatible
           range before anything is installed
  mutmut   pinned mutmut in a venv outside the copy; scope with
           --source-paths/--only-mutate, config written to the copy
           only when the project has none
  stryker-net
           pinned dotnet-stryker as a .NET tool outside the copy;
           scope with --project/--test-project/--mutate/--since
  cargo-mutants
           pinned cargo-mutants installed outside the copy; true
           diff scoping with --in-diff, or --file/--package globs
  manual   one exact file replacement + witness command, then restore

Manual mode applies a single replacement in the copy, runs the witness
command (which must pass on the unmutated copy first), restores the
file, verifies the restore by hash, and records the verdict:
witness red = Killed, witness green = Survived.

Examples:
  run_mutation.py --project . --tool pit --out /tmp/mut-out \\
      --target-classes "com.example.reserve.ReservationService" \\
      --target-tests "com.example.reserve.ReservationServiceTest" --dry-run
  run_mutation.py --project . --tool stryker --out /tmp/mut-out \
      --test-runner vitest --mutate "src/reservation.ts:9-27" \
      --test-files "src/reservation.test.ts" --dry-run
  run_mutation.py --project . --tool manual --out /tmp/mut-out \\
      --file src/reservation.py --find "quantity > remaining" \\
      --replace "quantity >= remaining" --claim "exact-remaining reservation" \\
      --witness "python -m pytest -q tests/test_pay.py"

Exit codes: 0 run completed (survivors are findings, not failures),
2 preflight failed, 3 mutation/report error, 4 usage or apply error.
Stdlib only.
"""
import argparse
import os
import platform
import hashlib
import json
import re
import shlex
import shutil
import subprocess
import sys
import tempfile
import time
from collections import Counter
from datetime import datetime, timezone
from pathlib import Path
from xml.etree import ElementTree

sys.path.insert(0, str(Path(__file__).parent))
from diff_score import scope as diff_scope, score as diff_score  # noqa: E402
from normalise_cargo_mutants_report import normalise as normalise_cargo_mutants  # noqa: E402
from normalise_mutmut_report import normalise as normalise_mutmut  # noqa: E402
from normalise_pit_report import normalise as normalise_pit  # noqa: E402
from normalise_pit_report import parse_xml_hardened  # noqa: E402

EXCLUDED_DIRS = {".git", "node_modules", "target", "build", "reports",
                 "__pycache__", ".gradle", ".stryker-tmp",
                 ".claude", ".agents", "mutants", "StrykerOutput",
                 ".venv", "venv", ".pytest_cache"}
# bin/obj are .NET build output only at project root; JS repos use
# src/bin and bin/ CLIs as source, so never drop them at any depth.
DOTNET_ROOT_EXCLUDED = {"bin", "obj"}
# Agent metadata can contain symlinked directories that some mutation
# sandboxes cannot copy. It is never needed to run the target tests.
DEFAULT_STRYKER_IGNORE_PATTERNS = (".claude", ".agents")
# Pinned defaults; override with --version. Verify current releases
# before relying on these numbers.
DEFAULT_VERSIONS = {"pit": "1.17.4", "stryker": "10.2.0",
                    "mutmut": "3.10.0", "stryker-net": "5.2.0",
                    "cargo-mutants": "27.1.0"}
DEFAULT_PREFLIGHT = {"pit": "mvn -q test", "stryker": "npm test",
                     "mutmut": "python3 -m pytest -q",
                     "stryker-net": "dotnet test",
                     "cargo-mutants": "cargo test"}
# JS package-manager discovery: lockfile -> manager. A declared
# packageManager that disagrees with the lockfile, names an unknown
# manager, or is not installed stops the run; it is never swapped
# silently. --package-manager is the explicit, audited override.
LOCKFILE_MANAGERS = {
    "package-lock.json": "npm",
    "pnpm-lock.yaml": "pnpm",
    "yarn.lock": "yarn",
    "bun.lockb": "bun",
    "bun.lock": "bun",
}
KNOWN_MANAGERS = {"npm", "pnpm", "yarn", "bun"}
# Known-compatible test-runner ranges for the pinned StrykerJS runner
# plugins, as (min_inclusive, max_exclusive). Deliberately conservative:
# a declared peer range can still break on internal APIs, so versions
# outside the table stop the run unless explicitly overridden with
# --allow-incompatible-test-runner. Verify before widening.
TEST_RUNNER_COMPAT = {
    "vitest": ("2.0.0", "6.0.0"),
    "jest": ("24.0.0", "31.0.0"),
    "mocha": ("7.2.0", "12.0.0"),
    "tap": ("16.0.0", "22.0.0"),
}
# PIT JUnit 5 plugin releases require a minimum PIT version; pick the
# newest plugin the pinned PIT can load. Override with
# --junit5-plugin-version.
JUNIT5_PLUGIN_BY_PIT = (("1.19.4", "1.2.3"), ("1.15.2", "1.2.2"),
                        ("1.14.0", "1.2.0"))
STRYKER_STATUSES = {"Killed", "Survived", "NoCoverage", "Timeout",
                    "RuntimeError", "CompileError", "Ignored"}


def now():
    return datetime.now(timezone.utc).isoformat(timespec="seconds")


def copy_project(project, dest, tool=None):
    """Copy project to dest, excluding build/VCS/report directories.

    Exclusions are stack-aware: bin/obj drop only at the project root
    for the .NET tool; src/bin in JS/Python repos is source.
    """
    root = str(Path(project).resolve())
    def ignore(dirpath, names):
        excluded = set(EXCLUDED_DIRS)
        if tool == "stryker-net" and str(Path(dirpath).resolve()) == root:
            excluded |= DOTNET_ROOT_EXCLUDED
        return [n for n in names if n in excluded]
    shutil.copytree(project, dest, ignore=ignore)
    return Path(dest)


# Subprocesses run project test code in the copy; handing them the
# caller's whole environment would hand them its credentials too.
# Only toolchain/locale variables pass by default. A variable the user
# explicitly approves sharing goes through --pass-env NAME (names are
# recorded in result.json, values never are).
ENV_ALLOWLIST = {
    "PATH", "HOME", "USER", "LOGNAME", "SHELL", "TERM", "TMPDIR",
    "TEMP", "TMP", "LANG", "TZ", "SYSTEMROOT", "WINDIR", "COMSPEC",
    "PATHEXT", "APPDATA", "LOCALAPPDATA", "PROGRAMFILES",
    "PROGRAMFILES(X86)", "JAVA_HOME", "MAVEN_OPTS", "GRADLE_USER_HOME",
    "CARGO_HOME", "RUSTUP_HOME", "DOTNET_ROOT", "NUGET_PACKAGES",
    "SSL_CERT_FILE", "SSL_CERT_DIR", "REQUESTS_CA_BUNDLE",
    "NODE_EXTRA_CA_CERTS", "CI",
}
ENV_ALLOWLIST_PREFIXES = ("LC_",)
ENV_ALLOWLIST_SUFFIXES = ("_PROXY", "_proxy")
PASS_ENV_NAMES = []


def command_env(extra=None, pass_env=()):
    """Allowlisted environment for a subprocess, plus runner-set vars."""
    names = set(pass_env) | set(PASS_ENV_NAMES)
    env = {k: v for k, v in os.environ.items()
           if k in ENV_ALLOWLIST or k in names
           or k.startswith(ENV_ALLOWLIST_PREFIXES)
           or k.endswith(ENV_ALLOWLIST_SUFFIXES)}
    if extra:
        env.update(extra)
    return env


def run_trusted_shell_command(command, cwd, timeout=None, env=None,
                              origin="runner-generated"):
    """Run one shell command in the copy, with its origin recorded.

    shell=True is deliberate and narrow: test/witness commands are
    shell strings by nature. They may only come from the user
    (origin="user-supplied") or from the discovered project setup /
    this runner's own pinned tool commands
    (origin="discovered-project-setup" / "runner-generated") — never
    from remote content such as issues, READMEs or tool output. The
    origin and the environment variable names (never values) land in
    result.json so the audit trail shows what ran and with what.
    """
    started = time.monotonic()
    child_env = command_env(env)
    try:
        proc = subprocess.run(command, shell=True, cwd=cwd, timeout=timeout,
                              capture_output=True, text=True,
                              env=child_env)
        code, out = proc.returncode, (proc.stdout or "") + (proc.stderr or "")
    except subprocess.TimeoutExpired as exc:
        # Preserve partial output: a timed-out preflight is
        # inconclusive, and its tail is the only progress evidence.
        partial = ""
        for chunk in (exc.stdout, exc.stderr):
            if chunk:
                partial += (chunk.decode("utf-8", "replace")
                            if isinstance(chunk, bytes) else chunk)
        code = None
        out = (partial + f"\ntimeout after {timeout}s").strip()
    return {
        "command": command,
        "command_origin": origin,
        "trusted_shell_command": True,
        "env_keys": sorted(child_env),
        "exit_code": code,
        "timed_out": code is None,
        "passed": code == 0,
        "duration_s": round(time.monotonic() - started, 3),
        "output_tail": out[-8000:],
    }


# Backwards-compatible alias; new call sites name the origin.
run_command = run_trusted_shell_command


ZERO_TEST_PATTERNS = (
    r"no tests ran", r"collected 0 items", r"no tests found",
    r"no test files found", r"tests:\s+0 total", r"0 passing",
    r"no test is available", r"tests run:\s*0\b",
    r"test files\s+0 passed", r"tests 0\b", r"# tests 0\b",
)
POSITIVE_TEST_PATTERNS = (
    r"(\d+) passed", r"(\d+) passing", r"tests:\s+(\d+) passed",
    r"tests run:\s*(\d+)", r"(\d+) tests? (?:passed|ok)",
)


def classify_preflight(run):
    """Three failure states, never collapsed into 'red suite'.

    timeout_inconclusive: the reference run did not finish, so the
    suite is neither green nor red. no_tests_executed: the harness
    ran but executed zero tests (missing build step, wrong slice),
    which proves nothing. red_suite: tests executed and failed.
    A zero-test run that exits 0 (e.g. mocha '0 passing') is still
    no_tests_executed: it cannot prove the slice green.
    """
    if not run:
        return None
    if run.get("timed_out"):
        return "timeout_inconclusive"
    tail = (run.get("output_tail") or "").lower()
    positive = any(int(m.group(1)) > 0
                   for pat in POSITIVE_TEST_PATTERNS
                   for m in re.finditer(pat, tail))
    zero = (run.get("exit_code") == 5
            or any(re.search(pat, tail) for pat in ZERO_TEST_PATTERNS))
    if zero and not positive:
        return "no_tests_executed"
    return "passed" if run.get("passed") else "red_suite"


PREFLIGHT_STATE_NOTES = {
    "timeout_inconclusive": (
        "preflight timed out: inconclusive, not a red suite; the "
        "reference run did not finish, so mutation was not run. "
        "Narrow the slice (--test-files) or raise --timeout; the "
        "partial output tail is preserved in result.json"),
    "no_tests_executed": (
        "preflight executed 0 tests: not a red suite and not green "
        "proof; mutation was not run. Check for a missing build "
        "step or a slice that matches no tests"),
    "red_suite": (
        "preflight reference run failed (red suite); mutation on a "
        "red/flaky suite is meaningless, so the tool was not run"),
}


def _version_tuple(text):
    match = re.search(r"(\d+)\.(\d+)\.(\d+)", str(text or ""))
    return tuple(int(part) for part in match.groups()) if match else None


def _version_tuple_partial(text):
    """^3 / ^5.7 / 3 -> floor tuple (3,0,0)/(5,7,0); None if no digits."""
    m = re.search(r"(\d+)(?:\.(\d+))?(?:\.(\d+))?", str(text or ""))
    if not m or not re.search(r"\d", str(text or "")):
        return None
    return tuple(int(g) if g else 0 for g in m.groups())


def lockfile_resolved_version(project, package):
    """Resolved version from package-lock/pnpm-lock/yarn.lock, or None."""
    project = Path(project)
    lock = project / "package-lock.json"
    if lock.is_file():
        try:
            data = json.loads(lock.read_text(encoding="utf-8"))
        except (OSError, ValueError):
            data = {}
        entry = (data.get("packages") or {}).get(f"node_modules/{package}")
        if isinstance(entry, dict) and entry.get("version"):
            return entry["version"]
        entry = (data.get("dependencies") or {}).get(package)
        if isinstance(entry, dict) and entry.get("version"):
            return entry["version"]
    pnpm = project / "pnpm-lock.yaml"
    if pnpm.is_file():
        text = pnpm.read_text(encoding="utf-8", errors="replace")
        m = re.search(rf"(?m)^\s*/{re.escape(package)}@([0-9][^:\s(]*)", text) or \
            re.search(rf"(?m)^\s*{re.escape(package)}:\s*\n\s*specifier:[^\n]*\n\s*version:\s*([0-9][^\s(]*)", text)
        if m:
            return m.group(1)
    yarn = project / "yarn.lock"
    if yarn.is_file():
        text = yarn.read_text(encoding="utf-8", errors="replace")
        m = re.search(rf'(?ms)^"?{re.escape(package)}@[^\n]*:\n(?:\s+[^\n]*\n)*?\s+version[: ]+"?([0-9][^"\s]*)', text)
        if m:
            return m.group(1)
    return None


def read_package_json(project):
    path = Path(project) / "package.json"
    if not path.is_file():
        return {}
    try:
        data = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return {}
    return data if isinstance(data, dict) else {}


def _node_range_satisfied(required, current):
    """Evaluate common npm engines.node ranges; None if unparseable."""
    if not isinstance(required, str) or not required.strip():
        return None
    cur = _version_tuple(current)
    if cur is None:
        return None

    def parse_partial(text):
        text = text.strip().lstrip("v")
        if text in ("*", "x", "X", ""):
            return [], True
        parts = text.split(".")
        if len(parts) > 3:
            return None, False
        nums = []
        wildcard = False
        for part in parts:
            if part in ("x", "X", "*"):
                wildcard = True
                break
            if not part.isdigit():
                return None, False
            nums.append(int(part))
        return nums, wildcard or len(nums) < 3

    def floor(nums):
        return tuple((nums + [0, 0, 0])[:3])

    def ceil_partial(nums):
        if not nums:
            return None
        out = floor(nums)
        idx = len(nums) - 1
        out = list(out)
        out[idx] += 1
        for i in range(idx + 1, 3):
            out[i] = 0
        return tuple(out)

    def token_ok(token):
        token = token.strip()
        if token in ("*", "x", "X", ""):
            return True
        match = re.fullmatch(r"(>=|<=|>|<|=|\^|~)?\s*(.+)", token)
        if not match:
            return None
        op, raw = match.groups()
        nums, partial = parse_partial(raw)
        if nums is None:
            return None
        if not nums:
            return True
        lo = floor(nums)
        if op in (None, "="):
            if partial:
                hi = ceil_partial(nums)
                return lo <= cur < hi
            return cur == lo
        if op == ">=":
            return cur >= lo
        if op == ">":
            return cur >= ceil_partial(nums) if partial else cur > lo
        if op == "<":
            return cur < lo
        if op == "<=":
            return cur < ceil_partial(nums) if partial else cur <= lo
        if op == "^":
            if nums[0] > 0:
                hi = (nums[0] + 1, 0, 0)
            elif len(nums) > 1 and nums[1] > 0:
                hi = (0, nums[1] + 1, 0)
            elif len(nums) > 2:
                hi = (0, 0, nums[2] + 1)
            else:
                hi = ceil_partial(nums)
            return lo <= cur < hi
        if op == "~":
            hi = ((nums[0], nums[1] + 1, 0) if len(nums) > 1
                  else (nums[0] + 1, 0, 0))
            return lo <= cur < hi
        return None

    saw_unknown = False
    for alternative in required.split("||"):
        alternative = alternative.strip()
        if not alternative:
            continue
        hyphen = re.fullmatch(r"(.+?)\s+-\s+(.+)", alternative)
        if hyphen:
            lo_nums, _ = parse_partial(hyphen.group(1))
            hi_nums, hi_partial = parse_partial(hyphen.group(2))
            if lo_nums is None or hi_nums is None:
                saw_unknown = True
                continue
            hi = ceil_partial(hi_nums) if hi_partial else None
            ok = cur >= floor(lo_nums) and (
                cur < hi if hi else cur <= floor(hi_nums))
            if ok:
                return True
            continue
        results = [token_ok(tok) for tok in alternative.split()]
        if any(r is None for r in results):
            saw_unknown = True
            continue
        if all(results):
            return True
    return None if saw_unknown else False


def current_node_version():
    exe = shutil.which("node")
    if not exe:
        return None
    try:
        run = subprocess.run([exe, "--version"], capture_output=True,
                             text=True, timeout=5)
    except (OSError, subprocess.TimeoutExpired):
        return None
    version = _version_tuple(run.stdout)
    return ".".join(str(p) for p in version) if version else None


def node_engines_check(project, current=None):
    """Check package.json engines.node before any JS install."""
    engines = read_package_json(project).get("engines")
    required = engines.get("node") if isinstance(engines, dict) else None
    if not required:
        return None
    current = current or current_node_version()
    if current is None:
        return {"required": required, "current": None,
                "status": "unknown",
                "detail": (f"package.json engines.node requires "
                           f"{required!r}, but the current Node version "
                           "could not be read; install may fail with "
                           "EBADENGINE")}
    satisfied = _node_range_satisfied(required, current)
    if satisfied is None:
        return {"required": required, "current": current,
                "status": "unknown",
                "detail": (f"package.json engines.node requires "
                           f"{required!r} and current Node is "
                           f"v{current}; the range could not be parsed, "
                           "so compatibility is unknown")}
    if satisfied:
        return {"required": required, "current": current,
                "status": "compatible",
                "detail": (f"package.json engines.node {required!r} "
                           f"matches current Node v{current}")}
    return {"required": required, "current": current,
            "status": "incompatible",
            "detail": (f"package.json engines.node requires "
                       f"{required!r}, but current Node is v{current}; "
                       "stopping before install instead of failing "
                       "with EBADENGINE. Use a Node version matching "
                       "engines.node, then re-run")}


def discover_js(project, override=None):
    """Discover the JS package manager; never swap it silently.

    Signals, in order: explicit --package-manager override, the
    packageManager field, then lockfiles. A declared manager that
    disagrees with the lockfile, is unknown, or is not installed is an
    error recorded in the plan/result, not a silent fallback. With no
    signal at all, npm is the documented default.
    """
    project = Path(project)
    package = read_package_json(project)
    declared_raw = package.get("packageManager")
    declared = declared_version = None
    if isinstance(declared_raw, str) and declared_raw.strip():
        match = re.match(r"([^@]+)(?:@(.+))?$", declared_raw.strip())
        if match:
            declared, declared_version = match.group(1), match.group(2)
    lockfiles = sorted(name for name in LOCKFILE_MANAGERS
                       if (project / name).is_file())
    lock_managers = sorted({LOCKFILE_MANAGERS[name] for name in lockfiles})
    scripts = package.get("scripts") if isinstance(
        package.get("scripts"), dict) else {}
    discovery = {
        "declared_package_manager": declared_raw,
        "declared_manager": declared,
        "declared_version": declared_version,
        "lockfiles": lockfiles,
        "lockfile_managers": lock_managers,
        "scripts": sorted(scripts),
        "test_script": scripts.get("test"),
        "override": override,
        "warning": (None if declared_raw else
                    "no packageManager field declared; manager "
                    "inferred from lockfile or documented default"),
        "manager": None,
        "source": None,
        "error": None,
    }
    if override:
        discovery.update(manager=override, source="override")
        if declared and declared != override:
            discovery["deviation"] = (
                f"override {override} differs from declared {declared}")
        elif lock_managers and override not in lock_managers:
            discovery["deviation"] = (
                f"override {override} differs from lockfile manager(s) "
                f"{', '.join(lock_managers)}")
    elif declared:
        if declared not in KNOWN_MANAGERS:
            discovery["error"] = (
                f"declared packageManager {declared_raw!r} is not a "
                "manager this runner knows how to drive; refusing to "
                "swap it silently (pass --package-manager to override "
                "explicitly)")
        elif lock_managers and declared not in lock_managers:
            discovery["error"] = (
                f"declared packageManager {declared} disagrees with "
                f"lockfile(s) {', '.join(lockfiles)} "
                f"({', '.join(lock_managers)}); refusing to pick one "
                "silently (pass --package-manager to override explicitly)")
        elif len(lock_managers) > 1:
            discovery["error"] = (
                f"multiple lockfiles for different managers "
                f"({', '.join(lockfiles)}); refusing to pick one silently")
        else:
            discovery.update(manager=declared, source="packageManager")
    elif len(lock_managers) == 1:
        discovery.update(manager=lock_managers[0], source="lockfile")
    elif len(lock_managers) > 1:
        discovery["error"] = (
            f"multiple lockfiles for different managers "
            f"({', '.join(lockfiles)}) and no packageManager field; "
            "refusing to pick one silently")
    else:
        discovery.update(manager="npm", source="default-no-signal")
    if discovery["manager"] and not shutil.which(discovery["manager"]):
        version = discovery.get("declared_version")
        remedy = ("corepack enable" if discovery["manager"] in
                  ("pnpm", "yarn") else
                  f"npx {discovery['manager']}@{version or 'latest'}")
        discovery["error"] = (
            f"package manager {discovery['manager']} is not installed "
            "or not on PATH; refusing to swap it silently. Remediation "
            f"outside the repo: {remedy} (or install "
            f"{discovery['manager']}{'@' + version if version else ''} "
            "and re-run)")
        discovery["manager_unavailable"] = discovery["manager"]
    return discovery

UNSUPPORTED_JS_RUNNERS = (("borp", "borp (node:test wrapper)"),
                          ("karma", "karma"),
                          ("bun test", "bun test"),
                          ("deno test", "deno test"))


NODE_VALUE_FLAGS = {"--import", "--loader", "--experimental-loader",
                    "-r", "--require", "--conditions", "-C",
                    "--input-type", "--max-old-space-size"}


def script_uses_node_test_runner(script):
    """True when a node invocation carries --test among its own flags.

    Loader flags may precede it (`node --import tsx --test ...`), so
    scan node's flag tokens, skipping values of flags that take one.
    A --test after the script file is that script's argument, not the
    test runner, and does not count.
    """
    for segment in re.split(r"&&|\|\||[;|]", script or ""):
        try:
            tokens = shlex.split(segment)
        except ValueError:
            tokens = segment.split()
        for i, token in enumerate(tokens):
            if Path(token).name not in ("node", "nodejs"):
                continue
            j = i + 1
            while j < len(tokens) and tokens[j].startswith("-"):
                flag = tokens[j].split("=", 1)[0]
                if flag == "--test":
                    return True
                j += 2 if flag in NODE_VALUE_FLAGS and "=" not in tokens[j] else 1
    return False


NODE_TEST_WRAPPERS = ("tsx", "ts-node")
WRAPPER_VALUE_FLAGS = {"--tsconfig", "--project", "-P", "--compiler-options",
                       "-O", "--loader", "--import", "-r", "--require"}


def script_uses_node_test_wrapper(script):
    """Name of a node:test wrapper invocation (`tsx --test`), or None.

    tsx/ts-node run node's built-in test runner, which has no
    StrykerJS plugin, exactly like `node --test` itself. Only flags
    immediately after the executable count; a --test after the
    script file is that script's argument.
    """
    for segment in re.split(r"&&|\|\||[;|]", script or ""):
        try:
            tokens = shlex.split(segment)
        except ValueError:
            tokens = segment.split()
        i = 0
        while i < len(tokens) and re.match(r"^[A-Za-z_][A-Za-z0-9_]*=",
                                           tokens[i]):
            i += 1
        if i < len(tokens) and Path(tokens[i]).name in (
                "npx", "bunx", "pnpm", "yarn", "npm"):
            i += 1
            if i < len(tokens) and tokens[i] in ("exec", "run", "dlx"):
                i += 1
        if i >= len(tokens):
            continue
        exe = Path(tokens[i]).name
        if exe not in NODE_TEST_WRAPPERS:
            continue
        j = i + 1
        while j < len(tokens) and tokens[j].startswith("-"):
            flag = tokens[j].split("=", 1)[0]
            if flag == "--test":
                return f"{exe} --test"
            j += 2 if flag in WRAPPER_VALUE_FLAGS and "=" not in tokens[j] else 1
    return None


def detect_unsupported_js_runner(project):
    """Runners with no StrykerJS plugin: stop early, suggest manual."""
    script = (read_package_json(project).get("scripts") or {}).get("test") or ""
    # node --test is matched on node flags, not as a substring, so
    # loader flags before --test still name the runner. Wrappers
    # (tsx --test) are the same runner with no plugin.
    wrapper = script_uses_node_test_wrapper(script)
    if wrapper:
        name = f"{wrapper} (node:test wrapper)"
        return {"runner": name, "test_script": script,
                "error": (f"test script uses {name}, which has no "
                          "StrykerJS runner plugin; installing only "
                          "the core would fail late. Use manual mode "
                          "(control + claim + witness; witness via "
                          f"{wrapper}) or add a supported runner "
                          "(vitest/jest/mocha/tap) in the project "
                          "first"),
                "manual_witness_suggestion": wrapper}
    needles = (((None, "node --test"),)
               if script_uses_node_test_runner(script) else ())
    for needle, name in needles + UNSUPPORTED_JS_RUNNERS:
        if needle is None or needle in script:
            return {"runner": name, "test_script": script,
                    "error": (f"test script uses {name}, which has no "
                              "StrykerJS runner plugin; installing only "
                              "the core would fail late. Use manual mode "
                              "(control + claim + witness; witness via "
                              f"{name}) or add a supported runner "
                              "(vitest/jest/mocha/tap) in the project "
                              "first"),
                    "manual_witness_suggestion": name}
    package = read_package_json(project)
    deps = {}
    for section in ("devDependencies", "dependencies"):
        if isinstance(package.get(section), dict):
            deps.update(package[section])
    for dep, name in (("borp", "borp (node:test wrapper)"),
                      ("karma", "karma")):
        if dep in deps:
            return {"runner": name, "test_script": script,
                    "error": (f"project depends on {name}, which has no "
                              "StrykerJS runner plugin; installing only "
                              "the core would fail late. Use manual mode "
                              "(control + claim + witness) or add a "
                              "supported runner (vitest/jest/mocha/tap) "
                              "in the project first"),
                    "manual_witness_suggestion": name}
    return None

SUPPORTED_JS_RUNNERS = ("vitest", "jest", "mocha", "tap")


def detect_js_test_runner(project):
    """Autodetect supported StrykerJS runner from deps/test script/config."""
    project = Path(project)
    package = read_package_json(project)
    deps = {}
    for section in ("devDependencies", "dependencies"):
        if isinstance(package.get(section), dict):
            deps.update(package[section])
    declared = [r for r in SUPPORTED_JS_RUNNERS if r in deps]
    script = ((package.get("scripts") or {}).get("test") or "")
    in_script = [r for r in SUPPORTED_JS_RUNNERS
                 if re.search(rf"(?<![\w@/-]){r}(?![\w/-])", script)]
    config_runner = None
    for cfg in sorted(project.glob("stryker.config.*")) + sorted(project.glob(".strykerrc*")):
        try: text = cfg.read_text(encoding="utf-8", errors="replace")
        except OSError: continue
        m = re.search(r"testRunner\s*[:=]\s*['\"](vitest|jest|mocha|tap)['\"]", text)
        if m: config_runner = m.group(1); break
    record = {"declared": declared, "in_test_script": in_script,
              "config_runner": config_runner, "detected": None,
              "source": None, "error": None, "warning": None}
    candidates = in_script or declared
    if config_runner:
        record.update(detected=config_runner, source="stryker-config")
    elif len(candidates) == 1:
        record.update(detected=candidates[0],
                      source="test-script" if in_script else "dependencies")
    elif len(candidates) > 1:
        record["error"] = ("multiple supported JS test runners detected "
            f"({', '.join(candidates)}); pass --test-runner explicitly "
            "instead of guessing which plugin to install")
    elif (project / "package.json").is_file():
        record["error"] = ("no supported JS test runner (vitest/jest/mocha/tap) "
            "detected in dependencies, test script, or Stryker config; "
            "installing only @stryker-mutator/core would fail late. Pass "
            "--test-runner explicitly or use manual mode")
    else:
        record["warning"] = "no package.json; test runner not autodetected"
    return record


def detect_pit_build_tool(project):
    project = Path(project)
    pom = (project / "pom.xml").is_file()
    gradle_files = [n for n in ("build.gradle", "build.gradle.kts",
                    "settings.gradle", "settings.gradle.kts")
                    if (project / n).is_file()]
    # module pom also counts as Maven signal
    if not pom:
        pom = any("node_modules" not in q.parts for q in project.rglob("pom.xml"))
    record = {"build_tool": "maven" if pom else "gradle" if gradle_files else None,
              "pom_xml": pom, "gradle_files": gradle_files, "error": None,
              "warning": None}
    if gradle_files and not pom:
        record["error"] = ("Gradle project detected "
            f"({', '.join(gradle_files)}) with no pom.xml; this PIT adapter "
            "drives Maven only and will not propose mvn commands. Use the "
            "project's own Gradle PIT setup or manual mode")
    elif not pom:
        record["warning"] = "no pom.xml or Gradle build file detected at project root"
    return record


def manifest_error(project, tool):
    """Adapter manifest must exist; loose source files are not a project."""
    project = Path(project)
    def any_file(pattern):
        return any("node_modules" not in q.parts and "target" not in q.parts
                   for q in project.rglob(pattern))
    if tool == "cargo-mutants" and not any_file("Cargo.toml"):
        return ("no Cargo.toml found: this is not a Cargo project, so "
                "cargo-mutants has nothing to mutate; loose .rs files "
                "do not make a crate. Use manual mode or point --project "
                "at the crate root")
    if tool == "stryker-net" and not (any_file("*.csproj")
                                      or any_file("*.sln")):
        return ("no .csproj/.sln found: this is not a .NET project, so "
                "Stryker.NET has nothing to mutate. Use manual mode or "
                "point --project at the solution root")
    if tool == "stryker" and not (project / "package.json").is_file():
        return ("no package.json found: this is not a JS/TS project, so "
                "StrykerJS has nothing to mutate. Use manual mode or "
                "point --project at the package root")
    if tool == "mutmut" and not any((project / n).is_file() for n in
                                    ("pyproject.toml", "setup.py",
                                     "setup.cfg", "requirements.txt")):
        return ("no pyproject.toml/setup.py/setup.cfg/requirements.txt "
                "found: mutmut needs a Python project manifest. Use "
                "manual mode or point --project at the project root")
    return None


def discover_maven_modules(project):
    """Module dirs from root pom <modules>, for scope suggestion."""
    project = Path(project)
    pom = project / "pom.xml"
    modules = []
    if pom.is_file():
        text = pom.read_text(encoding="utf-8", errors="replace")
        block = re.search(r"(?s)<modules>(.*?)</modules>", text)
        if block:
            modules = [m.strip() for m in
                       re.findall(r"<module>([^<]+)</module>", block.group(1))
                       if m.strip()]
    return modules


def discover_dotnet_scope(project):
    project = Path(project); tests=[]; apps=[]
    for csproj in sorted(project.rglob("*.csproj")):
        if "obj" in csproj.parts or "bin" in csproj.parts: continue
        rel = str(csproj.relative_to(project))
        text = csproj.read_text(encoding="utf-8", errors="replace")
        is_test = ("Microsoft.NET.Test.Sdk" in text or "<IsTestProject>true" in text
                   or "test" in csproj.stem.lower()
                   or any("test" in part.lower() for part in csproj.parts))
        (tests if is_test else apps).append(rel)
    return {"test_projects": tests, "project_files": apps,
            "suggested_test_project": tests[0] if len(tests)==1 else None,
            "suggested_project_file": apps[0] if len(apps)==1 else None}


def discover_cargo_scope(project):
    project = Path(project); packages=[]; files=[]
    for toml in sorted(project.rglob("Cargo.toml")):
        if "target" in toml.parts: continue
        text = toml.read_text(encoding="utf-8", errors="replace")
        m = re.search(r"(?ms)^\[package\].*?^name\s*=\s*['\"]([^'\"]+)['\"]", text)
        if m: packages.append(m.group(1))
    for rs in sorted(project.rglob("*.rs")):
        if "target" in rs.parts or "tests" in rs.parts: continue
        files.append(str(rs.relative_to(project)))
        if len(files) >= 20: break
    return {"packages": packages, "candidate_files": files,
            "suggested_package": packages[0] if len(packages)==1 else None}


def _sibling_imports(path):
    """Imports of sibling/package modules inside a Python file."""
    try:
        text = Path(path).read_text(encoding="utf-8", errors="replace")
    except OSError:
        return []
    found = []
    if re.search(r"(?m)^\s*from\s+\.+", text):
        found.append("relative import")
    siblings = {p.stem for p in Path(path).parent.glob("*.py")} - {
        Path(path).stem, "__init__"}
    package = Path(path).parent.name
    for name in sorted(siblings):
        if re.search(rf"(?m)^\s*(?:from|import)\s+\.*"
                     rf"(?:{re.escape(package)}\.)?{re.escape(name)}\b",
                     text):
            found.append(name)
    if package and re.search(
            rf"(?m)^\s*(?:from|import)\s+{re.escape(package)}\b", text):
        found.append(package)
    return found


def mutmut_package_root(project, source_paths):
    """Suggest package root + only_mutate when source is inside a package.

    A single file inside a package counts too: source_paths naming
    only that file makes mutmut copy it without its package, so
    sibling imports break in the stats phase even though the
    package root is the file's own directory.
    """
    project = Path(project); suggestions=[]
    for raw in source_paths or []:
        path = project / raw
        start = path if path.is_dir() else path.parent
        root = None; cur = start
        while cur != project.parent and project in cur.parents or cur == project:
            if (cur / "__init__.py").is_file(): root = cur
            if cur == project: break
            cur = cur.parent
        if root is None:
            continue
        if path.is_dir() and root == start:
            continue  # already the package root
        siblings = _sibling_imports(path) if path.is_file() else []
        suggestions.append({
            "requested": raw,
            "package_root": str(root.relative_to(project)) or ".",
            "only_mutate": raw if path.is_file() else raw.rstrip("/") + "/*",
            "sibling_imports": siblings,
            "reason": "source is inside a Python package"
                      + (f" and imports sibling module(s) "
                         f"{', '.join(siblings)}" if siblings else "")
                      + "; mutmut copies need the package root in "
                        "source_paths (scoped with only_mutate) or "
                        "imports break in the stats phase"})
    return suggestions


def disk_check(path, minimum_mb=500):
    """Free-space check before installs; tmpfs ENOSPC is a known trap."""
    target = Path(path) if path else Path(tempfile.gettempdir())
    while not target.exists() and target.parent != target:
        target = target.parent
    free_mb = shutil.disk_usage(target).free // (1024 * 1024)
    return {"path": str(target), "free_mb": free_mb,
            "minimum_mb": minimum_mb, "ok": free_mb >= minimum_mb,
            "error": (None if free_mb >= minimum_mb else
                      f"only {free_mb}MB free at {target}; dependency "
                      "installs can exceed small tmpfs. Pass --work-dir "
                      "on a disk with more space")}


def detect_windows_only_dotnet(project):
    """TFMs that cannot run off Windows: net4x / *-windows only."""
    if platform.system() == "Windows":
        return None
    tfms = []
    for csproj in Path(project).rglob("*.csproj"):
        if "obj" in csproj.parts or "bin" in csproj.parts:
            continue
        text = csproj.read_text(encoding="utf-8", errors="replace")
        for m in re.finditer(r"<TargetFrameworks?>([^<]+)</", text):
            tfms.extend(t.strip() for t in m.group(1).split(";") if t.strip())
    if tfms and all(re.match(r"net4\d", t) or t.endswith("-windows")
                    for t in tfms):
        return {"tfms": sorted(set(tfms)),
                "error": (f"test projects target only {', '.join(sorted(set(tfms)))}, "
                          "which cannot run on this OS; use a Windows CI "
                          "runner instead of installing locally")}
    return None


def mutmut_project_deps(project):
    """How to install project deps into the tool venv, by manifest.

    A pyproject.toml with neither [project] nor [build-system] is
    config-only (e.g. pytest settings): it is not an installable
    package, so `pip install -e .` must be skipped and the scoped
    preflight decides, with the copy on PYTHONPATH.
    """
    project = Path(project)
    if (project / "uv.lock").is_file():
        kind = "uv"
    elif (project / "poetry.lock").is_file():
        kind = "poetry"
    elif (project / "pyproject.toml").is_file() or (project / "setup.py").is_file():
        kind = "pip"
    elif (project / "requirements.txt").is_file():
        kind = "requirements"
    else:
        return None
    record = {"manager": kind, "installable": True, "reason": None}
    pyproject = project / "pyproject.toml"
    if kind == "pip" and pyproject.is_file() and not (project / "setup.py").is_file():
        text = pyproject.read_text(encoding="utf-8", errors="replace")
        if not re.search(r"(?m)^\[(project|build-system)\]", text):
            record.update(
                installable=False,
                reason="pyproject.toml has no [project] or "
                       "[build-system] section (config-only); the "
                       "project is not an installable package, so "
                       "the editable install is skipped and the "
                       "scoped preflight decides with the copy on "
                       "PYTHONPATH")
    return record


def mutmut_pythonpath_env(copy_dir):
    """PYTHONPATH for a non-installed copy: root plus src layout."""
    copy_dir = Path(copy_dir)
    entries = [str(copy_dir)]
    if (copy_dir / "src").is_dir():
        entries.append(str(copy_dir / "src"))
    existing = os.environ.get("PYTHONPATH")
    if existing:
        entries.append(existing)
    return {"PYTHONPATH": os.pathsep.join(entries)}


PYTEST_PLUGIN_BY_OPTION = {"--cov": "pytest-cov", "--mock": "pytest-mock",
                           "--asyncio-mode": "pytest-asyncio",
                           "--benchmark": "pytest-benchmark",
                           "--timeout": "pytest-timeout",
                           "-p no:cacheprovider": None}


def mutmut_xdist_addopts(project):
    """pytest-xdist parallelism declared in addopts, if active.

    Under xdist the stats phase runs tests in workers and the
    test-to-mutant mapping can come back empty despite a green
    suite, so the runner neutralises it for stats (see
    ensure_mutmut_config) instead of letting it fail silently.
    """
    project = Path(project)
    for name in ("pyproject.toml", "pytest.ini", "setup.cfg", "tox.ini"):
        path = project / name
        if not path.is_file():
            continue
        for line in path.read_text(encoding="utf-8",
                                   errors="replace").splitlines():
            if "addopts" not in line:
                continue
            m = (re.search(r"--numprocesses[= ]\s*([^\s\"',\]]+)", line)
                 or re.search(r"(?<![\w-])-n\s*=?\s*([^\s\"',\]]+)", line))
            if m and m.group(1) != "0":
                return {"detected": True, "value": m.group(1),
                        "source": name,
                        "warning": (
                            f"addopts in {name} sets pytest-xdist "
                            f"-n {m.group(1)}; stats mapping under "
                            "xdist workers can come back empty, so "
                            "mutmut's pytest phases run with -n0 "
                            "(pytest_add_cli_args) in the copy's "
                            "mutmut config")}
    return {"detected": False, "value": None, "source": None,
            "warning": None}
KNOWN_PYTEST_PLUGINS = ("pytest-cov", "pytest-mock", "pytest-asyncio",
                        "pytest-benchmark", "pytest-timeout",
                        "pytest-xdist", "pytest-django", "pytest-env")


def mutmut_test_plugins(project):
    """Pytest plugins the suite needs: addopts options + dependency-groups."""
    project = Path(project)
    found = []
    texts = []
    for name in ("pyproject.toml", "pytest.ini", "setup.cfg", "tox.ini"):
        path = project / name
        if path.is_file():
            texts.append(path.read_text(encoding="utf-8", errors="replace"))
    blob = "\n".join(texts)
    for option, plugin in PYTEST_PLUGIN_BY_OPTION.items():
        if plugin and option in blob and plugin not in found:
            found.append(plugin)
    if mutmut_xdist_addopts(project)["detected"] \
            and "pytest-xdist" not in found:
        found.append("pytest-xdist")
    groups = re.search(r"(?ms)^\[dependency-groups\](.*?)(?=^\[|\Z)", blob)
    if groups:
        for plugin in KNOWN_PYTEST_PLUGINS:
            if plugin in groups.group(1) and plugin not in found:
                found.append(plugin)
    return found


KNOWN_TEST_LIBS = ("hypothesis", "factory-boy", "faker", "freezegun",
                   "responses", "pytest-asyncio", "pytest-cov",
                   "pytest-mock", "pytest-benchmark", "pytest-timeout",
                   "pytest-xdist", "pytest-django", "pytest-env")


def mutmut_detected_test_deps(project):
    """Test libraries declared in [dependency-groups], plugin or not.

    hypothesis and friends are not pytest plugins, so the plugin scan
    missed them and a full-suite preflight would fail on import.
    """
    project = Path(project)
    path = project / "pyproject.toml"
    if not path.is_file():
        return []
    blob = path.read_text(encoding="utf-8", errors="replace")
    groups = re.search(r"(?ms)^\[dependency-groups\](.*?)(?=^\[|\Z)", blob)
    if not groups:
        return []
    found = []
    for name in re.findall(r'["\']([A-Za-z0-9_.-]+)', groups.group(1)):
        norm = name.lower().replace("_", "-")
        if norm in KNOWN_TEST_LIBS and norm not in found:
            found.append(norm)
    return found


def mutmut_deps_install_command(venv_dir, copy_dir, kind):
    pip = shlex.quote(str(Path(venv_dir) / "bin" / "pip"))
    if kind == "requirements":
        return f"{pip} install -q -r {shlex.quote(str(Path(copy_dir) / 'requirements.txt'))}"
    # uv/poetry/pip manifests all install via pip into the venv; the
    # copy is editable so imports resolve to the mutated sources.
    return f"{pip} install -q -e {shlex.quote(str(copy_dir))}"


def install_command(copy_dir, ignore_scripts=False, discovery=None):
    """Frozen dependency install for the temp copy, per discovered manager.

    Without this, tools like Vitest are missing in the copy and the
    preflight fails with "vitest: not found".
    """
    if discovery is None:
        discovery = discover_js(copy_dir)
    manager = discovery.get("manager") or "npm"
    has_lock = manager in (discovery.get("lockfile_managers") or [])
    if manager == "npm":
        command = "npm ci" if has_lock else "npm install"
    elif manager == "pnpm":
        command = ("pnpm install --frozen-lockfile" if has_lock
                   else "pnpm install")
    elif manager == "yarn":
        berry = (_version_tuple(discovery.get("declared_version"))
                 or (0, 0, 0)) >= (2, 0, 0)
        if has_lock:
            command = ("yarn install --immutable" if berry
                       else "yarn install --frozen-lockfile")
        else:
            command = "yarn install"
    elif manager == "bun":
        command = ("bun install --frozen-lockfile" if has_lock
                   else "bun install")
    else:  # pragma: no cover - discovery only yields known managers
        command = f"{manager} install"
    if ignore_scripts:
        command += " --ignore-scripts"
    return command


def test_runner_compat(project, test_runner):
    """Check the declared/installed test-runner version before installing.

    Returns a record with status compatible/incompatible/unknown. The
    caller stops on anything but compatible unless the user passed
    --allow-incompatible-test-runner; the project is never downgraded.
    """
    if not test_runner:
        return None
    record = {"test_runner": test_runner, "declared": None,
              "installed_version": None, "lockfile_version": None,
              "checked_version": None, "version_source": None,
              "known_range": None, "status": "unknown", "detail": None}
    package = read_package_json(project)
    for section in ("devDependencies", "dependencies"):
        deps = package.get(section)
        if isinstance(deps, dict) and test_runner in deps:
            record["declared"] = deps[test_runner]
            break
    installed = Path(project) / "node_modules" / test_runner / "package.json"
    if installed.is_file():
        try:
            record["installed_version"] = json.loads(
                installed.read_text(encoding="utf-8")).get("version")
        except (OSError, ValueError):
            pass
    record["lockfile_version"] = lockfile_resolved_version(
        project, test_runner)
    checked = _version_tuple(record["installed_version"])
    source = "node_modules" if checked else None
    if checked is None:
        checked = _version_tuple(record["lockfile_version"])
        source = "lockfile" if checked else None
    if checked is None:
        checked = _version_tuple_partial(record["declared"])
        source = "declared-range-floor" if checked else None
    record["version_source"] = source
    if checked:
        record["checked_version"] = ".".join(str(p) for p in checked)
    bounds = TEST_RUNNER_COMPAT.get(test_runner)
    if bounds is None:
        record["detail"] = (f"no known-compatible range table for "
                            f"{test_runner!r}; verify the pinned runner "
                            "plugin supports it before mutating")
        return record
    record["known_range"] = f">={bounds[0]} <{bounds[1]}"
    if checked is None:
        record["detail"] = (f"could not determine the {test_runner} "
                            "version from package.json, lockfile, or "
                            "node_modules")
        return record
    # TypeScript >=7 needs Stryker >=10.2.0 (pinned default); record it.
    ts_declared = None
    for section in ("devDependencies", "dependencies"):
        deps = package.get(section)
        if isinstance(deps, dict) and "typescript" in deps:
            ts_declared = deps["typescript"]; break
    ts = (_version_tuple(lockfile_resolved_version(project, "typescript"))
          or _version_tuple_partial(ts_declared))
    if ts and ts >= (7, 0, 0):
        record["typescript"] = ".".join(str(x) for x in ts)
        record["typescript_note"] = "TypeScript >=7 requires Stryker >=10.2.0"
    low, high = _version_tuple(bounds[0]), _version_tuple(bounds[1])
    if low <= checked < high:
        record["status"] = "compatible"
    else:
        record["status"] = "incompatible"
        record["detail"] = (
            f"{test_runner} {record['checked_version']} is outside the "
            f"known-compatible range {record['known_range']} for the "
            "pinned runner plugin; refusing to downgrade the project "
            "silently")
    return record


def detect_junit5(project, module=None):
    """Generic JUnit 5 signal in Maven/Gradle build files.

    Checks the root, the chosen Maven module, and child pom.xml files:
    multi-module projects often declare JUnit 5 only in the module.
    """
    project = Path(project)
    candidates = ["pom.xml", "build.gradle", "build.gradle.kts",
                  "gradle/libs.versions.toml"]
    if module:
        candidates += [f"{module}/pom.xml", f"{module}/build.gradle",
                       f"{module}/build.gradle.kts"]
    candidates += [str(p.relative_to(project))
                   for p in sorted(project.glob("*/pom.xml"))]
    for name in candidates:
        path = project / name
        if path.is_file():
            try:
                text = path.read_text(encoding="utf-8", errors="replace")
            except OSError:
                continue
            if re.search(r"junit[-_. ]?jupiter|org\.junit\.jupiter|"
                         r"junit-bom|junit-platform", text, re.IGNORECASE):
                return True
    return False


def junit5_plugin_version(pit_version, override=None):
    if override:
        return override
    pit = _version_tuple(pit_version)
    if pit is None:
        return None
    for minimum, plugin in JUNIT5_PLUGIN_BY_PIT:
        if pit >= _version_tuple(minimum):
            return plugin
    return None


def pit_plan(args, version):
    build = detect_pit_build_tool(args.project)
    detected = detect_junit5(args.project, getattr(args, "module", None))
    requested = bool(getattr(args, "junit5", False))
    disabled = bool(getattr(args, "no_junit5", False))
    enabled = (detected or requested) and not disabled
    plugin_version = junit5_plugin_version(
        version, getattr(args, "junit5_plugin_version", None))
    modules = discover_maven_modules(args.project)
    return {
        "build": build,
        "error": build.get("error"),
        "modules": modules,
        "suggested_module": (modules[0] if len(modules) == 1 else None),
        "scope_warning": (None if getattr(args, "module", None)
                          or not modules else
                          "no --module chosen: PIT would run the whole "
                          f"Maven reactor ({len(modules)} modules: "
                          f"{', '.join(modules[:8])}); consider "
                          "--module <one of them>"),
        "version": version,
        "module": getattr(args, "module", None),
        "target_classes": _csv(getattr(args, "target_classes", None)),
        "target_tests": _csv(getattr(args, "target_tests", None)),
        "junit5": {
            "detected": detected,
            "requested": requested,
            "disabled": disabled,
            "enabled": enabled,
            "plugin_artifact": "org.pitest:pitest-junit5-plugin",
            "plugin_version": plugin_version if enabled else None,
            "error": ("no JUnit 5 plugin release is known to load on "
                      f"PIT {version}; pass --junit5-plugin-version "
                      "explicitly" if enabled and not plugin_version
                      else None),
        },
    }


def ensure_pit_junit5_plugin(copy_dir, pit_version, plugin_version):
    """Add the PIT JUnit 5 plugin dependency to the COPY's pom.xml only.

    The plugin must sit on the PIT tool classpath (plugin dependencies),
    not the project test classpath. The original pom.xml is untouched.
    Returns a status string for the audit trail.
    """
    pom = Path(copy_dir) / "pom.xml"
    if not pom.is_file():
        raise ValueError(
            "JUnit 5 PIT plugin injection needs a Maven pom.xml in the "
            "copy; for Gradle use the project's own PIT configuration "
            "or pass --no-junit5")
    tree = ElementTree.ElementTree(parse_xml_hardened(pom))
    root = tree.getroot()
    ns = ""
    if root.tag.startswith("{"):
        ns = root.tag.split("}")[0] + "}"
        ElementTree.register_namespace("", ns.strip("{}"))

    def find(parent, tag):
        return parent.find(f"{ns}{tag}")

    def ensure(parent, tag):
        child = find(parent, tag)
        if child is None:
            child = ElementTree.SubElement(parent, f"{ns}{tag}")
        return child

    def text_of(parent, tag):
        child = find(parent, tag)
        return (child.text or "").strip() if child is not None else ""

    build = ensure(root, "build")
    plugins = ensure(build, "plugins")
    plugin = None
    for candidate in plugins.findall(f"{ns}plugin"):
        if text_of(candidate, "artifactId") == "pitest-maven":
            plugin = candidate
            break
    if plugin is None:
        plugin = ElementTree.SubElement(plugins, f"{ns}plugin")
        for tag, value in (("groupId", "org.pitest"),
                           ("artifactId", "pitest-maven"),
                           ("version", pit_version)):
            ensure(plugin, tag).text = value
        status = "added pitest-maven plugin with JUnit 5 dependency to copy"
    else:
        status = "added JUnit 5 dependency to existing plugin in copy"
    dependencies = ensure(plugin, "dependencies")
    for dependency in dependencies.findall(f"{ns}dependency"):
        if text_of(dependency, "artifactId") == "pitest-junit5-plugin":
            return "JUnit 5 plugin already declared; copy left as-is"
    dependency = ElementTree.SubElement(dependencies, f"{ns}dependency")
    for tag, value in (("groupId", "org.pitest"),
                       ("artifactId", "pitest-junit5-plugin"),
                       ("version", plugin_version)):
        ensure(dependency, tag).text = value
    tree.write(pom, encoding="utf-8", xml_declaration=True)
    return status


def _csv(values):
    """Flatten repeatable CLI options that may also be comma-separated.

    A plain string is one comma-separated value, not an iterable of
    characters (that bug recorded test_deps as ["p","y",...]).
    """
    if isinstance(values, str):
        values = [values]
    flattened = []
    for value in values or []:
        flattened.extend(part.strip() for part in str(value).split(",")
                         if part.strip())
    return flattened


def stryker_tool_install_command(version, test_runner=None, manager="npm"):
    """Install pinned Stryker packages into the copy only."""
    packages = [f"@stryker-mutator/core@{version}"]
    if test_runner:
        packages.append(f"@stryker-mutator/{test_runner}-runner@{version}")
    quoted = " ".join(shlex.quote(package) for package in packages)
    if manager == "pnpm":
        return f"pnpm add --save-dev --ignore-scripts {quoted}"
    if manager == "yarn":
        return f"yarn add --dev --ignore-scripts {quoted}"
    if manager == "bun":
        return f"bun add --dev --ignore-scripts {quoted}"
    return f"npm install --no-save --ignore-scripts {quoted}"


def mutation_command(tool, version, copy_dir, args=None):
    if tool == "pit":
        reports = Path(copy_dir) / "target" / "pit-reports"
        module = getattr(args, "module", None)
        command = ((f"mvn -pl {shlex.quote(module)} " if module else "mvn ")
                   + f"org.pitest:pitest-maven:{version}:mutationCoverage "
                   f"-DoutputFormats=XML "
                   f"-DreportsDirectory={shlex.quote(str(reports))} "
                   f"-DtimestampedReports=false")
        target_classes = _csv(getattr(args, "target_classes", None))
        if target_classes:
            command += (" -DtargetClasses="
                        + shlex.quote(",".join(target_classes)))
        target_tests = _csv(getattr(args, "target_tests", None))
        if target_tests:
            command += (" -DtargetTests="
                        + shlex.quote(",".join(target_tests)))
        return command
    if tool == "stryker":
        manager = (getattr(args, "resolved_package_manager", None)
                   or getattr(args, "package_manager", None) or "npm")
        prefix = {"npm": ["npx"], "pnpm": ["pnpm", "exec"],
                  "yarn": ["yarn"], "bun": ["bunx"]}.get(manager, ["npx"])
        parts = [*prefix, "stryker", "run"]
        test_runner = getattr(args, "test_runner", None)
        if test_runner:
            parts.extend(["--testRunner", test_runner])
        reporters = getattr(args, "reporters", None) or "clear-text,json"
        parts.extend(["--reporters", reporters])
        mutate = _csv(getattr(args, "mutate", None))
        if mutate:
            parts.extend(["--mutate", ",".join(mutate)])
        test_files = _csv(getattr(args, "test_files", None))
        if test_files:
            parts.extend(["--testFiles", ",".join(test_files)])
        ignore_patterns = list(DEFAULT_STRYKER_IGNORE_PATTERNS)
        for pattern in _csv(getattr(args, "ignore_patterns", None)):
            if pattern not in ignore_patterns:
                ignore_patterns.append(pattern)
        parts.extend(["--ignorePatterns", ",".join(ignore_patterns)])
        concurrency = getattr(args, "concurrency", None)
        if concurrency:
            parts.extend(["--concurrency", str(concurrency)])
        return " ".join(shlex.quote(part) for part in parts)
    if tool == "mutmut":
        exe = getattr(args, "mutmut_exe", None) or "mutmut"
        parts = [exe, "run"]
        concurrency = getattr(args, "concurrency", None)
        if concurrency:
            parts.extend(["--max-children", str(concurrency)])
        return " ".join(shlex.quote(part) for part in parts)
    if tool == "stryker-net":
        exe = getattr(args, "stryker_net_exe", None) or "dotnet-stryker"
        parts = [exe, "--reporter", "json", "--reporter", "cleartext"]
        if getattr(args, "project_file", None):
            parts.extend(["--project", args.project_file])
        for tp in _csv(getattr(args, "test_project", None)):
            parts.extend(["--test-project", tp])
        for pattern in _csv(getattr(args, "mutate", None)):
            parts.extend(["--mutate", pattern])
        if getattr(args, "since", None):
            parts.append(f"--since:{args.since}")
        concurrency = getattr(args, "concurrency", None)
        if concurrency:
            parts.extend(["--concurrency", str(concurrency)])
        return " ".join(shlex.quote(part) for part in parts)
    if tool == "cargo-mutants":
        exe = getattr(args, "cargo_mutants_exe", None) or "cargo-mutants"
        out_dir = (getattr(args, "cargo_mutants_out", None)
                   or str(Path(copy_dir).parent / "mutants-out"))
        # The binary is a cargo subcommand: direct invocation needs
        # the literal "mutants" first argument. --baseline skip is
        # safe because the runner's green preflight already proved
        # the unmutated suite; --no-shuffle keeps runs comparable.
        parts = [exe, "mutants", "--output", out_dir,
                 "--baseline", "skip", "--no-shuffle", "--no-times"]
        for pattern in _csv(getattr(args, "file_glob", None)):
            parts.extend(["--file", pattern])
        for package in _csv(getattr(args, "package", None)):
            parts.extend(["--package", package])
        if getattr(args, "in_diff", None):
            parts.extend(["--in-diff", str(resolve_in_diff(args))])
        concurrency = getattr(args, "concurrency", None)
        if concurrency:
            parts.extend(["--jobs", str(concurrency)])
        return " ".join(shlex.quote(part) for part in parts)
    raise ValueError(f"no mutation command for tool {tool!r}")


def resolve_in_diff(args):
    """Resolve --in-diff against cwd first, then the project root."""
    raw = Path(args.in_diff)
    if raw.is_absolute() or raw.is_file():
        return raw.resolve()
    candidate = Path(args.project) / raw
    return candidate.resolve() if candidate.is_file() else raw.resolve()


def find_report(tool, copy_dir):
    if tool == "cargo-mutants":
        outcomes = (Path(copy_dir).parent / "mutants-out"
                    / "mutants.out" / "outcomes.json")
        if outcomes.is_file():
            return outcomes
        candidates = sorted(Path(copy_dir).rglob("outcomes.json"),
                            key=lambda p: p.stat().st_mtime)
        return candidates[-1] if candidates else None
    if tool == "mutmut":
        mutants = Path(copy_dir) / "mutants"
        return mutants if any(mutants.rglob("*.py.meta")) else None
    if tool == "pit":
        candidates = [c for c in Path(copy_dir).rglob("mutations.xml")
                      if "node_modules" not in c.parts]
        candidates.sort(key=lambda p: p.stat().st_mtime)
        return candidates[-1] if candidates else None
    # Prefer the canonical Stryker report; never pick schema files or
    # anything under node_modules (that masks the real tool error).
    preferred = Path(copy_dir) / "reports" / "mutation" / "mutation.json"
    if preferred.is_file():
        return preferred
    candidates = []
    for cand in Path(copy_dir).rglob("mutation*.json"):
        if "node_modules" in cand.parts or "schema" in cand.name:
            continue
        try:
            data = json.loads(cand.read_text(encoding="utf-8"))
        except (OSError, ValueError):
            continue
        if isinstance(data, dict) and "files" in data:
            candidates.append(cand)
    candidates.sort(key=lambda p: p.stat().st_mtime)
    return candidates[-1] if candidates else None



def mutmut_effective_scope(project, args):
    """Requested vs effective mutmut scope after package-root fixes."""
    requested_source = _csv(getattr(args, "source_paths", None))
    requested_only = _csv(getattr(args, "only_mutate", None))
    source_paths = requested_source or ["src"]
    only_mutate = list(requested_only)
    for sug in mutmut_package_root(project, source_paths):
        source_paths = [sug["package_root"] if p == sug["requested"] else p
                        for p in source_paths]
        if sug["only_mutate"] not in only_mutate:
            only_mutate.append(sug["only_mutate"])
    return {"requested_source_paths": requested_source,
            "requested_only_mutate": requested_only,
            "effective_source_paths": list(dict.fromkeys(source_paths)),
            "effective_only_mutate": only_mutate}


def mutmut_config_record(project, args):
    """Config actually present in the copy (or predicted for a plan).

    Audit must read what mutmut will execute, not only what was
    requested: package-root fixes rewrite source_paths/only_mutate
    in the copy, and an existing project config is respected as-is.
    """
    project = Path(project)
    scope = mutmut_effective_scope(project, args)
    for path, marker in ((project / "pyproject.toml", "[tool.mutmut]"),
                         (project / "setup.cfg", "[mutmut]")):
        if not (path.is_file() and marker in path.read_text(
                encoding="utf-8", errors="replace")):
            continue
        text = path.read_text(encoding="utf-8", errors="replace")
        def _arr(key):
            m = re.search(rf"(?m)^{key}\s*=\s*\[(.*?)\]", text, re.S)
            if not m:
                return None
            return re.findall(r'"([^"]*)"', m.group(1)) or re.findall(
                r"'([^']*)'", m.group(1))
        return {**scope, "config_source": f"existing:{path.name}",
                "effective_source_paths": _arr("source_paths"),
                "effective_only_mutate": _arr("only_mutate"),
                "pytest_add_cli_args": _arr("pytest_add_cli_args")}
    xdist = mutmut_xdist_addopts(project)
    return {**scope, "config_source": "written_to_copy",
            "pytest_add_cli_args": ["-n0"] if xdist["detected"] else None}


def ensure_mutmut_config(copy_dir, args):
    """Write mutmut config into the COPY only, when the project has none.

    Returns a status string. An existing [tool.mutmut]/[mutmut] section
    is respected as-is; scope options then only apply via that config.
    """
    copy_dir = Path(copy_dir)
    pyproject = copy_dir / "pyproject.toml"
    setup_cfg = copy_dir / "setup.cfg"
    xdist = mutmut_xdist_addopts(copy_dir)
    for path, marker in ((pyproject, "[tool.mutmut]"),
                         (setup_cfg, "[mutmut]")):
        if path.is_file() and marker in path.read_text(
                encoding="utf-8", errors="replace"):
            note = f"existing mutmut config in {path.name}; copy as-is"
            if xdist["detected"]:
                note += ("; warning: " + xdist["warning"]
                         + " — existing config is not modified, so "
                           "add that line yourself if stats mapping "
                           "comes back empty")
            return note
    scope = mutmut_effective_scope(copy_dir, args)
    source_paths = scope["effective_source_paths"]
    only_mutate = scope["effective_only_mutate"]
    lines = ["", "[tool.mutmut]",
             "source_paths = [" + ", ".join(
                 json.dumps(p) for p in source_paths) + "]"]
    if only_mutate:
        lines.append("only_mutate = [" + ", ".join(
            json.dumps(p) for p in only_mutate) + "]")
    test_files = _csv(getattr(args, "test_files", None))
    selection = list(test_files)
    expr = getattr(args, "test_selection", None)
    if expr:
        selection.extend(["-k", expr])
    if selection:
        lines.append("pytest_add_cli_args_test_selection = [" + ", ".join(
            json.dumps(p) for p in selection) + "]")
    if xdist["detected"]:
        # -n0 for every mutmut pytest phase (stats, clean and
        # mutant runs): tests execute in the controller, so the
        # test-to-mutant mapping is recorded and mutant verdicts
        # are not lost in workers. Verified on a local demo:
        # stats-only neutralisation still left mutant runs
        # suspicious under -n auto.
        lines.append('pytest_add_cli_args = ["-n0"]')
    with pyproject.open("a", encoding="utf-8") as fh:
        fh.write("\n".join(lines) + "\n")
    note = "wrote [tool.mutmut] to copy's pyproject.toml"
    if xdist["detected"]:
        note += ("; xdist addopts neutralised for mutmut "
                 "pytest phases (pytest_add_cli_args = [\"-n0\"])")
    return note


def mutmut_tool_install_command(version, venv_dir, test_deps=None):
    deps = " ".join(shlex.quote(d) for d in _csv([test_deps] if isinstance(test_deps,str) else test_deps))
    return (f"python3 -m venv {shlex.quote(str(venv_dir))} && "
            f"{shlex.quote(str(Path(venv_dir) / 'bin' / 'pip'))} "
            f"install -q mutmut=={version} pytest"
            + (f" {deps}" if deps else ""))


def mutmut_preflight_command(venv_dir, test_files=None, test_selection=None):
    """Default mutmut preflight runs pytest from the tool venv.

    The venv (outside the copy) already carries pinned mutmut + pytest,
    so the reference run must not depend on pytest being installed in
    the system Python (a bare CI runner has none).
    """
    cmd = f"{shlex.quote(str(Path(venv_dir) / 'bin' / 'python'))} -m pytest -q"
    if test_files:
        cmd += " " + " ".join(shlex.quote(str(f)) for f in test_files)
    if test_selection:
        cmd += " -k " + shlex.quote(str(test_selection))
    return cmd


def stryker_net_tool_install_command(version, tool_dir):
    return (f"dotnet tool install dotnet-stryker --version {version} "
            f"--tool-path {shlex.quote(str(tool_dir))}")


def cargo_mutants_tool_install_command(version, tool_dir):
    return (f"cargo install cargo-mutants --version {version} --locked "
            f"--root {shlex.quote(str(tool_dir))}")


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
                "status_reason": m.get("statusReason", ""),
                "detected": status in ("Killed", "Timeout"),
            })
    return mutants


def ensure_pnpm_stryker_config(copy_dir, test_runner):
    """pnpm isolated layout breaks Stryker plugin auto-discovery.

    Write a minimal config in the COPY only, when the project has no
    Stryker config, naming the runner plugin explicitly.
    """
    copy_dir = Path(copy_dir)
    existing = [p for p in copy_dir.glob("stryker.config.*")] + \
        [p for p in copy_dir.glob(".strykerrc*")]
    if existing:
        return f"existing Stryker config {existing[0].name}; copy as-is"
    runner = test_runner or "vitest"
    plugin = f"@stryker-mutator/{runner}-runner"
    (copy_dir / "stryker.config.mjs").write_text(
        "export default { appendPlugins: [%r] };\n" % plugin,
        encoding="utf-8")
    return f"wrote stryker.config.mjs in copy with appendPlugins {plugin}"


MESSAGE_STRING_HINTS = ("raise ", "warn", "Error(", "Exception(",
                        "message", "msg")


def summarise(mutants, changed_ranges=None, scoped_test_files=None):
    counts = Counter(m["status"] for m in mutants)
    summary = {"total": len(mutants), "counts": dict(counts), "diff": None}
    decided = counts.get("Killed", 0) + counts.get("Survived", 0)
    if counts.get("Timeout"):
        summary["timeout_label"] = (
            f"{counts['Timeout']} mutant(s) timed out: inconclusive, "
            "not proven killed; any score including them is incomplete")
        summary["incomplete"] = True
        # Mass timeouts (or nothing decided) are inconclusive as a run:
        # automation must not read exit 0 as proof.
        if decided == 0 or counts["Timeout"] >= max(1, len(mutants) // 4):
            summary["timeout_run_failed"] = True
    errors = counts.get("RuntimeError", 0) + counts.get("CompileError", 0)
    if errors:
        summary["error_label"] = (
            f"{errors} mutant(s) ended in RuntimeError/CompileError: "
            "inconclusive, not killed or survived; see status_reason "
            "per mutant to diagnose")
        summary["incomplete"] = True
        # Mass errors (or nothing decided) are a failed run, not a score.
        if decided == 0 or errors >= max(1, len(mutants) // 4):
            summary["error_run_failed"] = True
    if counts.get("NoCoverage"):
        summary["no_coverage_label"] = (
            "no coverage from the selected tests (--test-files scoped); "
            "not necessarily uncovered by the full suite"
            if scoped_test_files else "no coverage from the test suite")
        no_cov = counts["NoCoverage"]
        if len(mutants) and no_cov / len(mutants) > 0.8:
            summary["slice_warning"] = (
                f"mismatched slice: {no_cov}/{len(mutants)} mutants "
                f"({no_cov / len(mutants):.0%}) have NoCoverage and only "
                f"{decided} were decided; do not read the decided-only "
                "score alone. Narrow the mutated source or broaden "
                "the selected tests, then re-run")
    # Message-string survivors (unasserted error/warning prose) bucket
    # separately so they do not dominate the headline triage.
    msg = [m for m in mutants if m["status"] in ("Survived", "NoCoverage")
           and any(h in (m.get("description") or "") for h in MESSAGE_STRING_HINTS)]
    summary["message_string_survivors"] = len(msg)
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

    install_cmd = getattr(args, "install_command", None)
    if getattr(args, "manual_install", False) and not install_cmd:
        if (Path(copy_dir) / "package.json").is_file():
            install_cmd = install_command(copy_dir, discovery=discover_js(copy_dir))
        else:
            result["notes"].append(
                "--manual-install: no package.json in copy; pass "
                "--install-command for other stacks")
            return 3
    if install_cmd:
        result["install"] = run_trusted_shell_command(
            install_cmd, copy_dir, args.timeout,
            origin="user-supplied" if getattr(args, "install_command", None)
            else "discovered-project-setup")
        result["install_command"] = install_cmd
        if not result["install"]["passed"]:
            result["notes"].append(
                "dependency install failed in the temp copy; witness "
                "was not run")
            return 3
        lock = Path(copy_dir) / "package-lock.json"
        if lock.is_file():
            try:
                pkgs = (json.loads(lock.read_text(encoding="utf-8"))
                        .get("packages") or {})
                result["resolved_versions"] = {
                    k.removeprefix("node_modules/"): v.get("version")
                    for k, v in pkgs.items()
                    if k.startswith("node_modules/")
                    and "/" not in k.removeprefix("node_modules/")
                    and isinstance(v, dict)}
            except (OSError, ValueError):
                pass
    cache_env = {"CARGO_TARGET_DIR": str(Path(copy_dir).parent / "cargo-target"),
                 "GOCACHE": str(Path(copy_dir).parent / "go-cache"),
                 "PYTHONDONTWRITEBYTECODE": "1"}
    result["build_cache_isolated"] = sorted(cache_env)
    result["preflight"] = run_trusted_shell_command(
        args.witness, copy_dir, args.timeout, env=cache_env,
        origin="user-supplied")
    result["preflight_state"] = classify_preflight(result["preflight"])
    if result["preflight_state"] != "passed":
        result["notes"].append(
            "witness did not prove green on unmutated code "
            f"({result['preflight_state']}, not a red suite verdict): "
            "fix the witness/harness first; no mutant verdict recorded")
        return 2

    verdicts = []
    try:
        target.write_text(original.replace(args.find, args.replace),
                          encoding="utf-8")
        runs = 2 if args.rerun else 1
        for _ in range(runs):
            run = run_trusted_shell_command(args.witness, copy_dir,
                                            args.timeout, env=cache_env,
                                            origin="user-supplied")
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


def default_preflight(args, result=None):
    """Slice-scoped preflight when scope options are given.

    A whole-suite preflight is fragile (performance/network tests);
    the relevant tests of the slice must be green, the rest is
    quarantine to report, not a reason to mutate on red.
    """
    test_files = _csv(getattr(args, "test_files", None))
    if args.tool == "pit":
        module = getattr(args, "module", None)
        targets = _csv(getattr(args, "target_tests", None))
        cmd = "mvn -q " + (f"-pl {shlex.quote(module)} -am " if module else "")
        if targets:
            cmd += "-Dtest=" + shlex.quote(",".join(targets)) + " "
        return cmd + "test"
    if args.tool == "stryker" and getattr(args, "test_runner", None) and (
            test_files or args.test_runner == "tap"):
        manager = ((result or {}).get("js") or {}).get("manager") or "npm"
        prefix = {"npm": "npx", "pnpm": "pnpm exec", "yarn": "yarn",
                  "bun": "bunx"}.get(manager, "npx")
        runner = args.test_runner
        verb = "run " if runner == "vitest" else ""
        # tap defaults to a 100% coverage gate: a scoped preflight
        # would go red on coverage with every test green. The
        # preflight proves the tests pass, not coverage.
        gate = "--no-coverage " if runner == "tap" else ""
        return (f"{prefix} {runner} {verb}{gate}"
                + " ".join(shlex.quote(f) for f in test_files)).strip()
    if args.tool == "cargo-mutants" and _csv(getattr(args, "package", None)):
        return "cargo test " + " ".join(
            f"-p {shlex.quote(p)}" for p in _csv(args.package))
    if args.tool == "stryker-net" and _csv(getattr(args, "test_project", None)):
        return "dotnet test " + " ".join(
            shlex.quote(p) for p in _csv(args.test_project))
    if args.tool == "stryker":
        manager = ((result or {}).get("js") or {}).get("manager")
        if manager == "bun":
            return "bun run test"
        if manager in KNOWN_MANAGERS:
            return f"{manager} test"
    return DEFAULT_PREFLIGHT.get(args.tool)


def tool_run(args, copy_dir, result):
    manifest = manifest_error(args.project, args.tool)
    if manifest:
        result["manifest_error"] = manifest
        result["notes"].append(manifest)
        return 3
    disk = disk_check(getattr(args, "work_dir", None) or Path(copy_dir).parent)
    result["disk"] = disk
    if not disk["ok"]:
        result["notes"].append(disk["error"])
        return 3
    if args.tool == "stryker":
        unsupported = detect_unsupported_js_runner(args.project)
        if unsupported and not getattr(args, "test_runner", None):
            result["unsupported_runner"] = unsupported
            result["notes"].append(unsupported["error"])
            return 3
    if args.tool == "stryker-net":
        windows_only = detect_windows_only_dotnet(args.project)
        if windows_only:
            result["windows_only"] = windows_only
            result["notes"].append(windows_only["error"])
            return 3
    if args.tool == "stryker":
        discovery = result.get("js") or discover_js(
            args.project, getattr(args, "package_manager", None))
        result["js"] = discovery
        if discovery.get("error") and not getattr(
                args, "skip_install", False):
            result["notes"].append(discovery["error"])
            return 3
        engines = result.get("node_engines") or node_engines_check(
            args.project)
        result["node_engines"] = engines
        if engines and engines["status"] == "incompatible":
            result["notes"].append(
                engines["detail"]
                + "; nothing was installed or mutated")
            return 3
        compat = result.get("test_runner_compat")
        if compat and compat["status"] != "compatible":
            if getattr(args, "allow_incompatible_test_runner", False):
                result["notes"].append(
                    "test-runner compatibility overridden explicitly: "
                    + (compat.get("detail") or compat["status"]))
            else:
                result["notes"].append(
                    (compat.get("detail") or "test-runner compatibility "
                     "unknown")
                    + "; nothing was installed or mutated (pass "
                    "--allow-incompatible-test-runner to override "
                    "explicitly)")
                return 3
    if args.tool == "pit":
        pit = result.get("pit") or {}
        if pit.get("error"):
            result["notes"].append(pit["error"]); return 3
        junit5 = pit.get("junit5") or {}
        if junit5.get("error"):
            result["notes"].append(junit5["error"])
            return 3
    if args.tool == "stryker" and not getattr(args, "skip_install", False):
        result["install"] = run_trusted_shell_command(
            install_command(copy_dir,
                            getattr(args, "ignore_scripts", False),
                            result.get("js")),
            copy_dir, args.timeout)
        if not result["install"]["passed"]:
            result["notes"].append(
                "dependency install failed in the temp copy; "
                "preflight and mutation were not run")
            return 3
    # mutmut's default preflight needs pytest, which lives in the tool
    # venv outside the copy; create that venv first so a bare machine
    # (e.g. CI without pytest installed) can still prove the suite green.
    mutmut_venv = None
    mutmut_env = None
    deps_install_failed = None
    if args.tool == "mutmut":
        deps_record = mutmut_project_deps(args.project)
        if deps_record and not deps_record.get("installable", True):
            mutmut_env = mutmut_pythonpath_env(copy_dir)
            result["project_deps"] = deps_record
            result["deps_install"] = {
                "skipped": True, "passed": None, "duration_s": 0,
                "reason": deps_record["reason"]}
            result["notes"].append(
                "project dependency install skipped (deviation): "
                + deps_record["reason"])
    if (args.tool == "mutmut" and not args.preflight
            and not getattr(args, "skip_tool_install", False)):
        mutmut_venv = Path(copy_dir).parent / "tool"
        result["tool_install"] = run_trusted_shell_command(
            mutmut_tool_install_command(result["version"], mutmut_venv, getattr(args, "test_deps", None)),
            copy_dir, args.timeout)
        if not result["tool_install"]["passed"]:
            result["notes"].append(
                "mutation tool install failed outside the copy; "
                "preflight and mutation were not run")
            return 3
        args.mutmut_exe = str(mutmut_venv / "bin" / "mutmut")
        deps = mutmut_project_deps(args.project)
        if deps and deps.get("installable", True):
            result["project_deps"] = deps
            result["deps_install"] = run_trusted_shell_command(
                mutmut_deps_install_command(mutmut_venv, copy_dir,
                                            deps["manager"]),
                copy_dir, args.timeout)
            if not result["deps_install"]["passed"]:
                # A legacy/non-installable manifest must not abort a
                # slice that needs no install: fall back to the copy
                # on PYTHONPATH and let the scoped preflight decide.
                deps_install_failed = deps["manager"]
                mutmut_env = mutmut_pythonpath_env(copy_dir)
                result["notes"].append(
                    "project dependency install into the tool venv "
                    f"failed ({deps['manager']} manifest); deviation: "
                    "trying the scoped preflight with the copy on "
                    "PYTHONPATH instead of aborting. Mutation runs "
                    "only if that preflight passes")
    preflight_cmd = args.preflight or (
        mutmut_preflight_command(mutmut_venv, getattr(args, "test_files", None),
                                 getattr(args, "test_selection", None))
        if mutmut_venv else default_preflight(args, result))
    result["preflight"] = run_trusted_shell_command(
        preflight_cmd, copy_dir, args.timeout, env=mutmut_env,
        origin="user-supplied" if args.preflight
        else "discovered-project-setup")
    result["preflight_state"] = classify_preflight(result["preflight"])
    if result["preflight_state"] != "passed":
        result["notes"].append(
            PREFLIGHT_STATE_NOTES[result["preflight_state"]]
            + (f". The project dependency install had already failed "
               f"({deps_install_failed} manifest) and the PYTHONPATH "
               "fallback preflight failed too, so the slice does need "
               "an installable package or its dependencies"
               if deps_install_failed else ""))
        return 2

    # Install the mutation tool only after the green reference run, so
    # adding tool packages cannot change the suite being proven green.
    if args.tool == "stryker" and not getattr(args, "skip_tool_install", False):
        result["tool_install"] = run_trusted_shell_command(
            stryker_tool_install_command(
                result["version"], getattr(args, "test_runner", None),
                (result.get("js") or {}).get("manager") or "npm"),
            copy_dir, args.timeout)
        if not result["tool_install"]["passed"]:
            result["notes"].append(
                "mutation tool install failed in the temp copy; "
                "mutation was not run")
            return 3
    if args.tool in ("mutmut", "stryker-net", "cargo-mutants") and mutmut_venv is None and not getattr(
            args, "skip_tool_install", False):
        tool_dir = Path(copy_dir).parent / "tool"
        install = (mutmut_tool_install_command(result["version"], tool_dir, getattr(args, "test_deps", None))
                   if args.tool == "mutmut" else
                   cargo_mutants_tool_install_command(
                       result["version"], tool_dir)
                   if args.tool == "cargo-mutants" else
                   stryker_net_tool_install_command(
                       result["version"], tool_dir))
        result["tool_install"] = run_trusted_shell_command(install, copy_dir, args.timeout)
        if not result["tool_install"]["passed"]:
            result["notes"].append(
                "mutation tool install failed outside the copy; "
                "mutation was not run")
            return 3
        if args.tool == "mutmut":
            args.mutmut_exe = str(tool_dir / "bin" / "mutmut")
            result["mutmut_config"] = ensure_mutmut_config(copy_dir, args)
            result["mutmut_effective_config"] = mutmut_config_record(copy_dir, args)
        elif args.tool == "cargo-mutants":
            args.cargo_mutants_exe = str(tool_dir / "bin" / "cargo-mutants")
        else:
            args.stryker_net_exe = str(tool_dir / "dotnet-stryker")
    if args.tool == "pit":
        junit5 = (result.get("pit") or {}).get("junit5") or {}
        if junit5.get("enabled"):
            try:
                pom_dir = (Path(copy_dir) / args.module
                           if getattr(args, "module", None) else copy_dir)
                junit5["copy_pom"] = ensure_pit_junit5_plugin(
                    pom_dir, result["version"], junit5["plugin_version"])
            except (ValueError, OSError, ElementTree.ParseError) as exc:
                result["notes"].append(str(exc))
                return 3
    if mutmut_venv is not None:
        result["mutmut_config"] = ensure_mutmut_config(copy_dir, args)
        result["mutmut_effective_config"] = mutmut_config_record(copy_dir, args)
    if args.tool == "stryker" and (result.get("js") or {}).get("manager") == "pnpm":
        result["pnpm_plugin_config"] = ensure_pnpm_stryker_config(
            copy_dir, getattr(args, "test_runner", None))
    command = mutation_command(args.tool, result["version"], copy_dir, args)
    result["mutation"] = run_trusted_shell_command(command, copy_dir, args.timeout,
                                     env=mutmut_env)
    report = find_report(args.tool, copy_dir)
    # cargo-mutants exit 2 = survivors found, complete report (not failure).
    findings_exit = (args.tool == "cargo-mutants"
                     and result["mutation"].get("exit_code") == 2
                     and not result["mutation"].get("timed_out"))
    if findings_exit:
        result["notes"].append(
            "cargo-mutants exit 2: surviving mutants found; "
            "report is complete")
    if not result["mutation"]["passed"] and not findings_exit:
        tail = (result["mutation"].get("output_tail") or "").strip()
        result["notes"].append(
            f"mutation command failed (exit "
            f"{result['mutation']['exit_code']}); tool output tail: "
            f"{tail[-1000:]}")
        if report is None:
            if args.tool == "mutmut" and ("ImportError" in tail or "ModuleNotFoundError" in tail):
                result["notes"].append(
                    "probable cause: mutmut source_paths is not the package "
                    "root, so the mutated copy misses package modules; set "
                    "--source-paths to the package root and scope with "
                    "--only-mutate")
            return 3
    if report is None:
        tail = (result["mutation"].get("output_tail") or "").strip()
        result["notes"].append(
            f"no report found after mutation command "
            f"(exit {result['mutation']['exit_code']}); "
            f"tool output tail: {tail[-1000:]}")
        return 3
    result["report_path"] = str(report)
    normalise = {"pit": normalise_pit, "mutmut": normalise_mutmut,
                 "cargo-mutants": normalise_cargo_mutants}.get(
        args.tool, normalise_stryker)
    mutants = normalise(report)
    changed = (json.loads(Path(args.changed_ranges).read_text(encoding="utf-8"))
               if args.changed_ranges else None)
    if not mutants:
        result["notes"].append(
            "mutation tool produced a report with no checked mutants; "
            "treating as a failed run, not a score")
        return 3
    result.update(summarise(mutants, changed,
                            _csv(getattr(args, "test_files", None))))
    if result.get("no_coverage_label") and _csv(getattr(args, "test_files", None)):
        result["notes"].append("NoCoverage means: " + result["no_coverage_label"])
    if result.get("slice_warning"):
        result["notes"].append(result["slice_warning"])
    result["mutants"] = mutants
    if result.get("timeout_label"):
        result["notes"].append(result["timeout_label"])
    if result.get("error_label"):
        result["notes"].append(result["error_label"])
    if result.get("error_run_failed"):
        result["notes"].append(
            "RuntimeError/CompileError in mass (or no decided mutants): "
            "treating as incomplete failed run, not a clean success")
        return 3
    if result.get("timeout_run_failed"):
        result["notes"].append(
            "Timeout in mass (or no decided mutants): treating as "
            "incomplete inconclusive run, not a clean success; "
            "narrow the scope or raise the per-mutant timeout, "
            "then re-run")
        return 3
    if not result["mutation"]["passed"] and not findings_exit:
        # Report exists but the command failed/timed out: counts are
        # partial evidence, never a clean success exit.
        result["incomplete"] = True
        result["notes"].append(
            "mutation command did not finish cleanly "
            f"(exit {result['mutation']['exit_code']}"
            + (", timed out" if result["mutation"].get("timed_out")
               else "")
            + "); counts above are incomplete and timeouts are "
              "inconclusive, not killed")
        return 3

    if args.rerun:
        rerun = run_trusted_shell_command(command, copy_dir, args.timeout, env=mutmut_env)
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
    discovery = (discover_js(args.project,
                             getattr(args, "package_manager", None))
                 if args.tool == "stryker" else None)
    runner_detection = (detect_js_test_runner(args.project)
                        if args.tool == "stryker" else None)
    if (runner_detection and not getattr(args, "test_runner", None)
            and runner_detection.get("detected")):
        args.test_runner = runner_detection["detected"]
    if discovery and discovery.get("manager"):
        args.resolved_package_manager = discovery["manager"]
    compat = (test_runner_compat(args.project,
                                 getattr(args, "test_runner", None))
              if args.tool == "stryker" else None)
    engines = (node_engines_check(args.project)
               if args.tool == "stryker" else None)
    pit = pit_plan(args, version) if args.tool == "pit" else None
    unsupported = (detect_unsupported_js_runner(args.project)
                   if args.tool == "stryker"
                   and not getattr(args, "test_runner", None) else None)
    windows_only = (detect_windows_only_dotnet(args.project)
                    if args.tool == "stryker-net" else None)
    manifest = manifest_error(args.project, args.tool)
    test_plugins = (mutmut_test_plugins(args.project)
                    if args.tool == "mutmut" else [])
    detected_deps = (mutmut_detected_test_deps(args.project)
                     if args.tool == "mutmut" else [])
    if not _csv(getattr(args, "test_deps", None)):
        merged = list(dict.fromkeys(test_plugins + detected_deps))
        if merged:
            args.test_deps = ",".join(merged)
    plan = {
        "project": str(Path(args.project).resolve()),
        "manifest_error": manifest,
        "tool": args.tool,
        "version": version,
        "out": str(Path(args.out).resolve()) if args.out else None,
        "excluded_dirs": sorted(EXCLUDED_DIRS),
        "preflight": (args.witness if args.tool == "manual"
                      else args.preflight
                      or (mutmut_preflight_command(
                              "<temp>/tool",
                              getattr(args, "test_files", None),
                              getattr(args, "test_selection", None))
                          if args.tool == "mutmut"
                          and not getattr(args, "skip_tool_install", False)
                          else default_preflight(args, {"js": discovery}))),
        "mutation_command": (None if args.tool == "manual" else
                             mutation_command(args.tool, version,
                                              "<temp-copy>", args)),
        "install_command": (
            install_command(args.project,
                            getattr(args, "ignore_scripts", False),
                            discovery)
            if args.tool == "stryker"
            and not getattr(args, "skip_install", False) else None),
        "tool_install_command": (
            mutmut_tool_install_command(version, "<temp>/tool", getattr(args, "test_deps", None))
            if args.tool == "mutmut"
            and not getattr(args, "skip_tool_install", False) else
            stryker_net_tool_install_command(version, "<temp>/tool")
            if args.tool == "stryker-net"
            and not getattr(args, "skip_tool_install", False) else
            cargo_mutants_tool_install_command(version, "<temp>/tool")
            if args.tool == "cargo-mutants"
            and not getattr(args, "skip_tool_install", False) else
            stryker_tool_install_command(
                version, getattr(args, "test_runner", None),
                (discovery or {}).get("manager") or "npm")
            if args.tool == "stryker"
            and not getattr(args, "skip_tool_install", False) else None),
        "js": discovery,
        "unsupported_runner": unsupported,
        "windows_only": windows_only,
        "disk": disk_check(getattr(args, "work_dir", None)),
        "mutmut_project_deps": (mutmut_project_deps(args.project)
                                if args.tool == "mutmut" else None),
        "test_runner_compat": compat,
        "node_engines": engines,
        "allow_incompatible_test_runner": bool(
            getattr(args, "allow_incompatible_test_runner", False)),
        "pit": pit,
        "mutmut": ({
            "detected_test_plugins": test_plugins,
            "detected_test_deps": detected_deps,
            "source_paths": _csv(getattr(args, "source_paths", None)),
            "only_mutate": _csv(getattr(args, "only_mutate", None)),
            "test_files": _csv(getattr(args, "test_files", None)),
            "test_selection": getattr(args, "test_selection", None),
            "test_deps": _csv(getattr(args, "test_deps", None)),
            "package_root_suggestions": mutmut_package_root(
                args.project, _csv(getattr(args, "source_paths", None))),
            "effective_config": mutmut_config_record(args.project, args),
            "xdist_addopts": mutmut_xdist_addopts(args.project),
        } if args.tool == "mutmut" else None),
        "stryker_net": ({
            "project_file": getattr(args, "project_file", None),
            "test_project": _csv(getattr(args, "test_project", None)),
            "mutate": _csv(getattr(args, "mutate", None)),
            "since": getattr(args, "since", None),
            "discovery": discover_dotnet_scope(args.project),
            "scope_warning": (None if getattr(args, "test_project", None)
                or getattr(args, "project_file", None) or getattr(args, "since", None)
                else "no scope chosen: Stryker.NET would run the whole "
                     "solution; consider the suggested test project"),
        } if args.tool == "stryker-net" else None),
        "cargo_mutants": ({
            "file": _csv(getattr(args, "file_glob", None)),
            "package": _csv(getattr(args, "package", None)),
            "in_diff": getattr(args, "in_diff", None),
            "discovery": discover_cargo_scope(args.project),
            "scope_warning": (None if _csv(getattr(args, "file_glob", None))
                or _csv(getattr(args, "package", None))
                or getattr(args, "in_diff", None)
                else "no scope chosen: cargo-mutants would mutate the "
                     "whole crate/workspace; consider --file or --package"),
        } if args.tool == "cargo-mutants" else None),
        "stryker": ({
            "test_runner": getattr(args, "test_runner", None),
            "test_runner_detection": runner_detection,
            "mutate": _csv(getattr(args, "mutate", None)),
            "test_files": _csv(getattr(args, "test_files", None)),
            "ignore_patterns": _csv(getattr(args, "ignore_patterns", None)),
            "reporters": getattr(args, "reporters", None) or "clear-text,json",
            "concurrency": getattr(args, "concurrency", None),
        } if args.tool == "stryker" else None),
        "work_dir": (str(Path(args.work_dir).resolve())
                     if getattr(args, "work_dir", None) else None),
        "changed_ranges": args.changed_ranges,
        "rerun": args.rerun,
        "original_modified": False,
    }
    errors = []
    if manifest:
        errors.append(manifest)
    if discovery and discovery.get("error") and not getattr(
            args, "skip_install", False):
        errors.append(discovery["error"])
    if compat and compat["status"] != "compatible" and not getattr(
            args, "allow_incompatible_test_runner", False):
        errors.append(compat.get("detail")
                      or "test-runner compatibility unknown")
    if engines and engines["status"] == "incompatible":
        errors.append(engines["detail"])
    if pit and pit.get("error"):
        errors.append(pit["error"])
    if pit and pit["junit5"].get("error"):
        errors.append(pit["junit5"]["error"])
    if runner_detection and runner_detection.get("error") and not getattr(args, "test_runner", None) and not unsupported:
        # An unsupported runner already names the stop reason and
        # the manual path; a second generic error only muddies it.
        errors.append(runner_detection["error"])
    elif runner_detection and runner_detection.get("error") and runner_detection.get("detected") is None and "multiple" in runner_detection["error"] and getattr(args, "test_runner", None) not in runner_detection.get("declared", []):
        pass  # explicit --test-runner resolves ambiguity
    if unsupported:
        errors.append(unsupported["error"])
    if windows_only:
        errors.append(windows_only["error"])
    plan["error"] = "; ".join(errors) if errors else None
    if plan["error"]:
        # An errored plan must not display runnable commands that
        # contradict the error (e.g. mvn commands for a Gradle project).
        plan["preflight"] = None
        plan["mutation_command"] = None
        plan["install_command"] = None
        plan["tool_install_command"] = None
    if args.tool == "manual":
        validation = {"file_exists": False, "find_occurrences": None,
                      "error": None}
        if args.file:
            target = Path(args.project) / args.file
            validation["file_exists"] = target.is_file()
            if not target.is_file():
                validation["error"] = f"manual file not found: {args.file}"
            elif args.find is not None:
                validation["find_occurrences"] = target.read_text(
                    encoding="utf-8", errors="replace").count(args.find)
                if validation["find_occurrences"] != 1:
                    validation["error"] = (
                        f"--find must occur exactly once in {args.file} "
                        f"(found {validation['find_occurrences']})")
        manual_install = getattr(args, "install_command", None)
        if getattr(args, "manual_install", False) and not manual_install:
            manual_install = (
                install_command(args.project, discovery=discover_js(args.project))
                if (Path(args.project) / "package.json").is_file() else None)
        plan["install_command"] = manual_install
        plan["manual"] = {"file": args.file, "find": args.find,
                          "replace": args.replace, "claim": args.claim,
                          "witness": args.witness, "validation": validation}
        if validation["error"]:
            plan["error"] = "; ".join(
                [e for e in (plan.get("error"), validation["error"]) if e])
    return plan


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--project", required=True)
    parser.add_argument("--tool", required=True,
                        choices=["pit", "stryker", "mutmut",
                                 "stryker-net", "cargo-mutants", "manual"])
    parser.add_argument("--out", help="directory for result.json (outside repo)")
    parser.add_argument("--version", help="pinned tool version override")
    parser.add_argument("--preflight", help="reference test command override")
    parser.add_argument("--changed-ranges", help="changed_ranges.json path")
    parser.add_argument("--timeout", type=int, help="per-command timeout, seconds")
    parser.add_argument("--pass-env", action="append", default=[],
                        metavar="NAME",
                        help="environment variable name to pass to "
                             "subprocesses beyond the allowlist; only "
                             "for variables the user explicitly "
                             "approves sharing with project test code")
    parser.add_argument("--test-deps",
                        help="mutmut: extra test dependencies (comma list) "
                             "installed into the tool venv, e.g. hypothesis")
    parser.add_argument("--rerun", action="store_true",
                        help="run twice; verdict changes are marked unstable")
    parser.add_argument("--skip-install", action="store_true",
                        help="stryker: do not run npm ci/install in the copy")
    parser.add_argument("--ignore-scripts", action="store_true",
                        help="stryker: pass --ignore-scripts to dependency install")
    parser.add_argument("--skip-tool-install", action="store_true",
                        help="stryker: do not install pinned Stryker packages in the copy")
    parser.add_argument("--test-runner",
                        help="stryker: test runner name, e.g. vitest")
    parser.add_argument("--mutate", action="append", default=[],
                        help="stryker: file/range/glob to mutate; repeat or comma-separate")
    parser.add_argument("--test-files", action="append", default=[],
                        help="stryker: test file/glob to run; repeat or comma-separate")
    parser.add_argument("--ignore-patterns", action="append", default=[],
                        help="stryker: extra ignore pattern; repeat or comma-separate")
    parser.add_argument("--reporters",
                        help="stryker: reporters (default: clear-text,json)")
    parser.add_argument("--concurrency", type=int,
                        help="stryker: worker concurrency")
    parser.add_argument("--package-manager", choices=sorted(KNOWN_MANAGERS),
                        help="stryker: explicit package-manager override; "
                             "recorded as a deviation when it differs "
                             "from the declared/lockfile manager")
    parser.add_argument("--allow-incompatible-test-runner",
                        action="store_true",
                        help="stryker: proceed despite unknown or "
                             "known-incompatible test-runner version; "
                             "recorded in result.json")
    parser.add_argument("--target-classes", action="append", default=[],
                        help="pit: class/glob to mutate; repeat or "
                             "comma-separate")
    parser.add_argument("--target-tests", action="append", default=[],
                        help="pit: test class/glob to run; repeat or "
                             "comma-separate")
    parser.add_argument("--junit5", action="store_true",
                        help="pit: add the JUnit 5 plugin dependency to "
                             "the copy's pom.xml (auto-detected otherwise)")
    parser.add_argument("--no-junit5", action="store_true",
                        help="pit: do not add the JUnit 5 plugin, even "
                             "when JUnit 5 is detected")
    parser.add_argument("--module",
                        help="pit: Maven module to scope preflight and "
                             "mutation to (multi-module projects)")
    parser.add_argument("--junit5-plugin-version",
                        help="pit: pinned JUnit 5 plugin version override")
    parser.add_argument("--source-paths", action="append", default=[],
                        help="mutmut: source path(s) to mutate")
    parser.add_argument("--only-mutate", action="append", default=[],
                        help="mutmut: only_mutate glob(s), e.g. src/api/*")
    parser.add_argument("--test-selection",
                        help="mutmut: pytest -k expression to select tests "
                             "by case, not only by file")
    parser.add_argument("--project-file",
                        help="stryker-net: project file name, e.g. App.csproj")
    parser.add_argument("--test-project", action="append", default=[],
                        help="stryker-net: test project path(s)")
    parser.add_argument("--since",
                        help="stryker-net: diff base, e.g. main")
    parser.add_argument("--file-glob", action="append", default=[],
                        help="cargo-mutants: --file glob to mutate; "
                             "repeat or comma-separate")
    parser.add_argument("--package", action="append", default=[],
                        help="cargo-mutants: package to mutate; "
                             "repeat or comma-separate")
    parser.add_argument("--in-diff",
                        help="cargo-mutants: diff file; only mutants "
                             "in changed code are tested (true diff "
                             "scoping)")
    parser.add_argument("--work-dir",
                        help="directory for the temporary copy (default: system temp)")
    parser.add_argument("--keep-copy", action="store_true",
                        help="keep the temporary copy for inspection")
    parser.add_argument("--dry-run", action="store_true",
                        help="print the plan as JSON; execute nothing")
    parser.add_argument("--file", help="manual: file to mutate, relative to project")
    parser.add_argument("--find", help="manual: exact text to replace (once)")
    parser.add_argument("--replace", help="manual: replacement text")
    parser.add_argument("--claim", default="", help="manual: claim falsified")
    parser.add_argument("--witness", help="manual: witness test command")
    parser.add_argument("--manual-install", action="store_true",
                        help="manual: install JS dependencies once in the "
                             "copy (lockfile-respecting) before the witness")
    parser.add_argument("--install-command",
                        help="manual: explicit dependency install command, "
                             "run once in the copy before the witness")
    args = parser.parse_args(argv)
    PASS_ENV_NAMES[:] = list(args.pass_env or [])

    stryker_only = (args.test_runner or
                    args.ignore_patterns or args.reporters or
                    args.ignore_scripts or
                    args.package_manager or
                    args.allow_incompatible_test_runner)
    if args.tool != "stryker" and stryker_only:
        parser.error("StrykerJS options require --tool stryker")
    if args.test_files and args.tool not in ("stryker", "mutmut"):
        parser.error("--test-files requires --tool stryker or mutmut")
    if args.mutate and args.tool not in ("stryker", "stryker-net"):
        parser.error("--mutate requires --tool stryker or stryker-net")
    if (args.source_paths or args.only_mutate or args.test_selection) and args.tool != "mutmut":
        parser.error("mutmut options require --tool mutmut")
    if (args.project_file or args.test_project or args.since) \
            and args.tool != "stryker-net":
        parser.error("Stryker.NET options require --tool stryker-net")
    if (args.file_glob or args.package or args.in_diff) \
            and args.tool != "cargo-mutants":
        parser.error("cargo-mutants options require --tool cargo-mutants")
    pit_only = (args.target_classes or args.target_tests or args.module or args.junit5
                or args.no_junit5 or args.junit5_plugin_version)
    if args.tool != "pit" and pit_only:
        parser.error("PIT options require --tool pit")
    if args.junit5 and args.no_junit5:
        parser.error("--junit5 and --no-junit5 are mutually exclusive")
    if (args.manual_install or args.install_command) and args.tool != "manual":
        parser.error("--manual-install/--install-command require --tool manual")
    if args.tool == "manual" and not all(
            [args.file, args.find, args.replace is not None, args.witness]):
        parser.error("manual mode requires --file, --find, --replace, --witness")
    project = Path(args.project)
    if not project.is_dir():
        parser.error(f"project not found: {args.project}")

    plan = build_plan(args)
    plan["pass_env"] = sorted(PASS_ENV_NAMES)
    plan.setdefault("estimate", {
        "mutants": None, "runtime": None,
        "note": "cannot estimate before preflight: mutant count and "
                "relevant-test time are unknown until discovery; "
                "estimate after preflight as mutants x test time, "
                "or state cannot-estimate explicitly"})
    if args.dry_run:
        print(json.dumps({"dry_run": True, "plan": plan}, indent=2))
        return 4 if plan.get("error") else 0

    result = {
        "schema_version": 1,
        "mode": "manual" if args.tool == "manual" else None,
        "tool": args.tool,
        "version": plan["version"],
        "project": plan["project"],
        "started_at": now(),
        "dry_run": False,
        "install": None,
        "tool_install": None,
        "js": plan.get("js"),
        "test_runner_compat": plan.get("test_runner_compat"),
        "node_engines": plan.get("node_engines"),
        "allow_incompatible_test_runner": plan.get(
            "allow_incompatible_test_runner"),
        "pit": plan.get("pit"),
        "mutmut": plan.get("mutmut"),
        "stryker_net": plan.get("stryker_net"),
        "cargo_mutants": plan.get("cargo_mutants"),
        "stryker": plan.get("stryker"),
        "preflight": None,
        "mutation": None,
        "counts": {},
        "diff": None,
        "unstable_note": None,
        "notes": [],
        "original_modified": False,
    }
    if args.work_dir:
        Path(args.work_dir).mkdir(parents=True, exist_ok=True)
    tmp = tempfile.mkdtemp(prefix="mutation-run-", dir=args.work_dir)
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
        result["timings_s"] = {
            k: result[k]["duration_s"] for k in
            ("install", "tool_install", "deps_install", "preflight",
             "mutation") if isinstance(result.get(k), dict)}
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
