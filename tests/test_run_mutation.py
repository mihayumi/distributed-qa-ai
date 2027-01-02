import io
import json
import sys
import tempfile
import unittest
from contextlib import redirect_stderr, redirect_stdout
from pathlib import Path
from types import SimpleNamespace
from unittest import mock

sys.path.insert(0, str(Path(__file__).parents[1] / "skills/mutation-testing/scripts"))
import run_mutation  # noqa: E402
from run_mutation import (  # noqa: E402
    build_plan, copy_project, discover_js, ensure_pit_junit5_plugin,
    install_command, junit5_plugin_version, main, summarise,
    test_runner_compat)


def make_project(root):
    project = Path(root, "project")
    (project / "src").mkdir(parents=True)
    (project / "src" / "reservation.py").write_text(
        "def can_reserve(quantity, remaining):\n    return quantity <= remaining\n")
    (project / "test_reservation.py").write_text(
        "from src.reservation import can_reserve\n"
        "assert can_reserve(100, 100)\n"
        "assert not can_reserve(101, 100)\n")
    for excluded in (".git", "node_modules", "target", "build", "reports",
                     ".claude", ".agents"):
        folder = project / excluded
        folder.mkdir()
        (folder / "junk.txt").write_text("junk")
    return project


WITNESS = f"{sys.executable} test_reservation.py"


class CopyTest(unittest.TestCase):
    def test_exclusions_and_original_untouched(self):
        with tempfile.TemporaryDirectory() as tmp:
            project = make_project(tmp)
            dest = copy_project(project, Path(tmp, "copy"))
            for excluded in (".git", "node_modules", "target", "build", "reports",
                     ".claude", ".agents"):
                self.assertFalse((dest / excluded).exists(), excluded)
            self.assertTrue((dest / "src" / "reservation.py").is_file())
            self.assertTrue((project / "node_modules" / "junk.txt").is_file())


class DryRunTest(unittest.TestCase):
    def test_dry_run_prints_plan_and_executes_nothing(self):
        with tempfile.TemporaryDirectory() as tmp:
            project = make_project(tmp)
            out = Path(tmp, "out")
            buffer = io.StringIO()
            with redirect_stdout(buffer):
                code = main(["--project", str(project), "--tool", "pit",
                             "--out", str(out), "--dry-run"])
            self.assertEqual(0, code)
            plan = json.loads(buffer.getvalue())["plan"]
            self.assertIn("org.pitest:pitest-maven:1.17.4", plan["mutation_command"])
            self.assertFalse(plan["original_modified"])
            self.assertFalse(out.exists())
            self.assertIn("cannot estimate", plan["estimate"]["note"])

    def test_stryker_command_is_pinned(self):
        tmp = tempfile.mkdtemp()
        project = make_js_project(tmp, {"scripts": {"test": "vitest run"},
            "devDependencies": {"vitest": "^4.0.0"}})
        args = make_args(project, "stryker")
        plan = build_plan(args)
        self.assertIn("@stryker-mutator/core@10.2.0",
                      plan["tool_install_command"])
        self.assertIn("--reporters clear-text,json", plan["mutation_command"])
        self.assertIn("--ignorePatterns .claude,.agents",
                      plan["mutation_command"])
        self.assertIn(plan["install_command"], ("npm ci", "npm install"))

    def test_stryker_scope_options_are_forwarded(self):
        tmp = tempfile.mkdtemp()
        project = make_js_project(tmp, {"scripts": {"test": "vitest run"},
            "devDependencies": {"vitest": "^4.0.0"}})
        args = make_args(project, "stryker", ignore_scripts=True,
            test_runner="vitest",
            mutate=["src/reservation.ts:9-27", "src/cancel.ts"],
            test_files=["src/reservation.test.ts,src/cancel.test.ts"],
            ignore_patterns=["docs,examples"], concurrency=2)
        plan = build_plan(args)
        self.assertIn("@stryker-mutator/vitest-runner@10.2.0",
                      plan["tool_install_command"])
        self.assertTrue(plan["install_command"].endswith("--ignore-scripts"))
        self.assertIn("--testRunner vitest", plan["mutation_command"])
        self.assertIn("--mutate src/reservation.ts:9-27,src/cancel.ts",
                      plan["mutation_command"])
        self.assertIn("--testFiles src/reservation.test.ts,src/cancel.test.ts",
                      plan["mutation_command"])
        self.assertIn("--ignorePatterns .claude,.agents,docs,examples",
                      plan["mutation_command"])
        self.assertIn("--concurrency 2", plan["mutation_command"])
        self.assertEqual(["src/reservation.ts:9-27", "src/cancel.ts"],
                         plan["stryker"]["mutate"])

    def test_skip_install_omits_install_command(self):
        class Args:
            project, tool, out = ".", "stryker", None
            version = preflight = changed_ranges = None
            rerun = False
            skip_install = True
        self.assertIsNone(build_plan(Args())["install_command"])

    def test_install_command_prefers_npm_ci_with_lockfile(self):
        with tempfile.TemporaryDirectory() as tmp:
            self.assertEqual("npm install", install_command(tmp))
            Path(tmp, "package-lock.json").write_text("{}")
            self.assertEqual("npm ci", install_command(tmp))
            self.assertEqual("npm ci --ignore-scripts",
                             install_command(tmp, ignore_scripts=True))


class ManualTest(unittest.TestCase):
    def run_manual(self, tmp, find, replace):
        project = make_project(tmp)
        out = Path(tmp, "out")
        buffer = io.StringIO()
        with redirect_stdout(buffer):
            code = main(["--project", str(project), "--tool", "manual",
                         "--out", str(out), "--file", "src/reservation.py",
                         "--find", find, "--replace", replace,
                         "--claim", "exact-remaining reservation allowed",
                         "--witness", WITNESS])
        result = json.loads((out / "result.json").read_text())
        return code, result, project

    def test_boundary_mutant_is_killed_and_restored(self):
        with tempfile.TemporaryDirectory() as tmp:
            code, result, project = self.run_manual(
                tmp, "quantity <= remaining", "quantity < remaining")
            self.assertEqual(0, code)
            self.assertEqual("Killed", result["manual"]["verdict"])
            self.assertTrue(result["manual"]["restored"])
            self.assertTrue(result["preflight"]["passed"])
            self.assertIn("quantity <= remaining",
                          (project / "src" / "reservation.py").read_text())

    def test_unwitnessed_mutant_survives(self):
        with tempfile.TemporaryDirectory() as tmp:
            code, result, _ = self.run_manual(
                tmp, "return quantity <= remaining",
                "return quantity <= remaining or quantity == 0")
            self.assertEqual(0, code)
            self.assertEqual("Survived", result["manual"]["verdict"])

    def test_find_must_occur_once(self):
        with tempfile.TemporaryDirectory() as tmp:
            code, result, _ = self.run_manual(tmp, "quantity", "qty")
            self.assertEqual(4, code)
            self.assertTrue(any("exactly once" in n for n in result["notes"]))

    def test_result_json_shape(self):
        with tempfile.TemporaryDirectory() as tmp:
            _, result, _ = self.run_manual(
                tmp, "quantity <= remaining", "quantity < remaining")
            for key in ("schema_version", "tool", "version", "project",
                        "started_at", "finished_at", "preflight", "counts",
                        "diff", "unstable_note", "notes", "original_modified"):
                self.assertIn(key, result)
            self.assertEqual("manual", result["tool"])
            self.assertFalse(result["original_modified"])


def make_args(project, tool, **overrides):
    args = SimpleNamespace(
        project=str(project), tool=tool, out=None, version=None,
        preflight=None, changed_ranges=None, rerun=False,
        skip_install=False, ignore_scripts=False, skip_tool_install=False,
        test_runner=None, mutate=[], test_files=[], ignore_patterns=[],
        reporters=None, concurrency=None, package_manager=None,
        allow_incompatible_test_runner=False, target_classes=[],
        target_tests=[], junit5=False, no_junit5=False,
        junit5_plugin_version=None, work_dir=None, witness=None)
    for key, value in overrides.items():
        setattr(args, key, value)
    return args


def make_js_project(root, package, lockfiles=()):
    project = Path(root, "project")
    project.mkdir(parents=True)
    (project / "package.json").write_text(json.dumps(package))
    for name in lockfiles:
        (project / name).write_text("")
    return project


ALL_MANAGERS_PRESENT = mock.patch.object(
    run_mutation.shutil, "which", lambda manager: f"/usr/bin/{manager}")


class PitScopeTest(unittest.TestCase):
    POM = ('<project xmlns="http://maven.apache.org/POM/4.0.0">'
           "<modelVersion>4.0.0</modelVersion>"
           "<groupId>com.example</groupId><artifactId>reservation</artifactId>"
           "<version>1.0.0</version><dependencies><dependency>"
           "<groupId>org.junit.jupiter</groupId>"
           "<artifactId>junit-jupiter</artifactId><version>5.11.0</version>"
           "</dependency></dependencies></project>")

    def test_target_scope_and_junit5_detection_in_plan(self):
        with tempfile.TemporaryDirectory() as tmp:
            project = Path(tmp, "project")
            project.mkdir()
            (project / "pom.xml").write_text(self.POM)
            plan = build_plan(make_args(
                project, "pit",
                target_classes=["com.example.reserve.ReservationService,"
                                "com.example.reserve.CancelService"],
                target_tests=["com.example.reserve.ReservationServiceTest"]))
            self.assertIn(
                "-DtargetClasses=com.example.reserve.ReservationService,"
                "com.example.reserve.CancelService",
                plan["mutation_command"])
            self.assertIn(
                "-DtargetTests=com.example.reserve.ReservationServiceTest",
                plan["mutation_command"])
            self.assertEqual("1.17.4", plan["pit"]["version"])
            self.assertTrue(plan["pit"]["junit5"]["detected"])
            self.assertTrue(plan["pit"]["junit5"]["enabled"])
            self.assertEqual("1.2.2",
                             plan["pit"]["junit5"]["plugin_version"])
            self.assertIsNone(plan["error"])

    def test_junit5_plugin_version_follows_pit_version(self):
        self.assertEqual("1.2.3", junit5_plugin_version("1.31.1"))
        self.assertEqual("1.2.2", junit5_plugin_version("1.17.4"))
        self.assertIsNone(junit5_plugin_version("1.10.0"))
        self.assertEqual("9.9.9",
                         junit5_plugin_version("1.10.0", override="9.9.9"))

    def test_plugin_injected_into_copy_pom_only(self):
        with tempfile.TemporaryDirectory() as tmp:
            project = Path(tmp, "project")
            project.mkdir()
            (project / "pom.xml").write_text(self.POM)
            copy = copy_project(project, Path(tmp, "copy"))
            status = ensure_pit_junit5_plugin(copy, "1.17.4", "1.2.2")
            self.assertIn("added", status)
            copied = (copy / "pom.xml").read_text()
            self.assertIn("pitest-junit5-plugin", copied)
            self.assertIn("pitest-maven", copied)
            self.assertNotIn("pitest-junit5-plugin",
                             (project / "pom.xml").read_text())
            again = ensure_pit_junit5_plugin(copy, "1.17.4", "1.2.2")
            self.assertIn("already declared", again)

    def test_pit_options_rejected_for_stryker(self):
        with tempfile.TemporaryDirectory() as tmp:
            project = make_project(tmp)
            with redirect_stderr(io.StringIO()):
                with self.assertRaises(SystemExit) as raised:
                    main(["--project", str(project), "--tool", "stryker",
                          "--target-classes", "com.example.A", "--dry-run"])
            self.assertEqual(2, raised.exception.code)


class JsDiscoveryTest(unittest.TestCase):
    def test_declared_manager_and_lockfile_drive_commands(self):
        with tempfile.TemporaryDirectory() as tmp, ALL_MANAGERS_PRESENT:
            project = make_js_project(
                tmp,
                {"packageManager": "pnpm@9.15.0",
                 "scripts": {"test": "vitest run"},
                 "devDependencies": {"vitest": "^4.1.0"}},
                ["pnpm-lock.yaml"])
            plan = build_plan(make_args(project, "stryker",
                                        test_runner="vitest"))
            self.assertEqual("pnpm", plan["js"]["manager"])
            self.assertEqual("packageManager", plan["js"]["source"])
            self.assertEqual("pnpm install --frozen-lockfile",
                             plan["install_command"])
            self.assertEqual("pnpm test", plan["preflight"])
            self.assertTrue(plan["tool_install_command"].startswith(
                "pnpm add --save-dev"))
            self.assertIn("pnpm exec stryker run",
                          plan["mutation_command"])
            self.assertIsNone(plan["error"])

    def test_lockfile_only_discovery_per_manager(self):
        cases = [("yarn.lock", "yarn", "yarn install --frozen-lockfile"),
                 ("bun.lockb", "bun", "bun install --frozen-lockfile"),
                 ("package-lock.json", "npm", "npm ci")]
        for lockfile, manager, command in cases:
            with tempfile.TemporaryDirectory() as tmp, ALL_MANAGERS_PRESENT:
                project = make_js_project(tmp, {"scripts": {}}, [lockfile])
                discovery = discover_js(project)
                self.assertEqual(manager, discovery["manager"], lockfile)
                self.assertEqual("lockfile", discovery["source"])
                self.assertEqual(command,
                                 install_command(project, discovery=discovery))

    def test_unknown_declared_manager_stops_without_swap(self):
        with tempfile.TemporaryDirectory() as tmp, ALL_MANAGERS_PRESENT:
            project = make_js_project(
                tmp, {"packageManager": "custompm@1.0.0"}, ["pnpm-lock.yaml"])
            discovery = discover_js(project)
            self.assertIsNone(discovery["manager"])
            self.assertIn("refusing to swap", discovery["error"])
            buffer = io.StringIO()
            with redirect_stdout(buffer):
                code = main(["--project", str(project), "--tool", "stryker",
                             "--dry-run"])
            self.assertEqual(4, code)
            self.assertIn("custompm",
                          json.loads(buffer.getvalue())["plan"]["error"])

    def test_declared_lockfile_mismatch_and_multiple_lockfiles_stop(self):
        with tempfile.TemporaryDirectory() as tmp, ALL_MANAGERS_PRESENT:
            project = make_js_project(
                tmp, {"packageManager": "npm@10.0.0"}, ["pnpm-lock.yaml"])
            self.assertIn("disagrees", discover_js(project)["error"])
        with tempfile.TemporaryDirectory() as tmp, ALL_MANAGERS_PRESENT:
            project = make_js_project(
                tmp, {}, ["package-lock.json", "yarn.lock"])
            self.assertIn("multiple lockfiles",
                          discover_js(project)["error"])

    def test_explicit_override_records_deviation(self):
        with tempfile.TemporaryDirectory() as tmp, ALL_MANAGERS_PRESENT:
            project = make_js_project(
                tmp, {"packageManager": "custompm@1.0.0"}, ["pnpm-lock.yaml"])
            discovery = discover_js(project, override="pnpm")
            self.assertEqual("pnpm", discovery["manager"])
            self.assertEqual("override", discovery["source"])
            self.assertIn("deviation", discovery)
            self.assertIsNone(discovery["error"])


class TestRunnerCompatTest(unittest.TestCase):
    def test_known_ranges(self):
        cases = [("vitest", "^4.1.0", "compatible"),
                 ("vitest", "^5.0.0", "compatible"),
                 ("vitest", "^6.0.0", "incompatible"),
                 ("tap", "^16.0.0", "compatible"),
                 ("mocha", "^11.0.0", "compatible"),
                 ("mocha", "^12.0.0", "incompatible"),
                 ("jest", "^29.7.0", "compatible"),
                 ("jest", "catalog:", "unknown"),
                 ("karma", "^6.4.0", "unknown")]
        for runner, declared, status in cases:
            with tempfile.TemporaryDirectory() as tmp:
                project = make_js_project(
                    tmp, {"devDependencies": {runner: declared}})
                record = test_runner_compat(project, runner)
                self.assertEqual(status, record["status"],
                                 f"{runner} {declared}")

    def test_incompatible_stops_dry_run_unless_overridden(self):
        with tempfile.TemporaryDirectory() as tmp, ALL_MANAGERS_PRESENT:
            project = make_js_project(
                tmp, {"devDependencies": {"mocha": "^12.0.0"}},
                ["package-lock.json"])
            buffer = io.StringIO()
            with redirect_stdout(buffer):
                code = main(["--project", str(project), "--tool", "stryker",
                             "--test-runner", "mocha", "--dry-run"])
            self.assertEqual(4, code)
            plan = json.loads(buffer.getvalue())["plan"]
            self.assertEqual("incompatible",
                             plan["test_runner_compat"]["status"])
            buffer = io.StringIO()
            with redirect_stdout(buffer):
                code = main(["--project", str(project), "--tool", "stryker",
                             "--test-runner", "mocha",
                             "--allow-incompatible-test-runner", "--dry-run"])
            self.assertEqual(0, code)
            plan = json.loads(buffer.getvalue())["plan"]
            self.assertTrue(plan["allow_incompatible_test_runner"])


class SummariseTest(unittest.TestCase):
    def test_counts_and_diff_score(self):
        mutants = [
            {"file": "com/x/A.java", "line": 5, "status": "Killed", "mutator": "M"},
            {"file": "com/x/A.java", "line": 6, "status": "Survived", "mutator": "M"},
            {"file": "com/x/A.java", "line": 99, "status": "Survived", "mutator": "M"},
        ]
        summary = summarise(mutants, {"src/main/java/com/x/A.java": [[5, 6]]})
        self.assertEqual(3, summary["total"])
        self.assertEqual(2, summary["diff"]["scoped_mutants"])
        self.assertEqual(0.5, summary["diff"]["diff_score"])

    def test_stryker_normalise(self):
        report = {"files": {"src/reservation.ts": {"mutants": [
            {"status": "Killed", "mutatorName": "EqualityOperator",
             "location": {"start": {"line": 19}}},
            {"status": "Survived", "mutatorName": "ConditionalExpression",
             "location": {"start": {"line": 21}}},
        ]}}}
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp, "mutation.json")
            path.write_text(json.dumps(report))
            mutants = run_mutation.normalise_stryker(path)
        self.assertEqual(["Killed", "Survived"], [m["status"] for m in mutants])
        self.assertEqual(19, mutants[0]["line"])


class MutmutAdapterTest(unittest.TestCase):
    def test_mutmut_normalise_meta_tree(self):
        with tempfile.TemporaryDirectory() as tmp:
            meta = Path(tmp, "mutants/src/reservation/core.py.meta")
            meta.parent.mkdir(parents=True)
            meta.write_text(json.dumps({
                "exit_code_by_key": {
                    "reservation.core.x_can__mutmut_1": 0,
                    "reservation.core.x_can__mutmut_2": 1,
                    "reservation.core.x_can__mutmut_3": 33,
                    "reservation.core.x_can__mutmut_4": None},
                "source_span_by_key": {
                    "reservation.core.x_can__mutmut_1": [2, 4, 2, 9],
                    "reservation.core.x_can__mutmut_2": [2, 4, 2, 9],
                    "reservation.core.x_can__mutmut_3": [5, 4, 5, 9]}}))
            mutants = run_mutation.normalise_mutmut(Path(tmp, "mutants"))
        self.assertEqual(["Survived", "Killed", "NoCoverage"],
                         [m["status"] for m in mutants])
        self.assertEqual("src/reservation/core.py", mutants[0]["file"])
        self.assertEqual(2, mutants[0]["line"])

    def test_mutmut_preflight_uses_tool_venv_pytest(self):
        cmd = run_mutation.mutmut_preflight_command(
            "/tmp/tool", ["tests/test_reservation.py"])
        self.assertIn("/tmp/tool/bin/python -m pytest -q", cmd)
        self.assertIn("tests/test_reservation.py", cmd)
        self.assertNotIn("python3 -m pytest", cmd)

    def test_mutmut_config_written_to_copy_only_when_absent(self):
        with tempfile.TemporaryDirectory() as tmp:
            args = SimpleNamespace(source_paths=["src"],
                                   only_mutate=["src/api/*"])
            status = run_mutation.ensure_mutmut_config(tmp, args)
            text = Path(tmp, "pyproject.toml").read_text()
            self.assertIn("source_paths", text)
            self.assertIn("only_mutate", text)
            again = run_mutation.ensure_mutmut_config(tmp, args)
            self.assertIn("existing", again)
            self.assertEqual(text, Path(tmp, "pyproject.toml").read_text())
            self.assertIn("wrote", status)

    def test_mutmut_and_stryker_net_commands_pinned_in_plan(self):
        with tempfile.TemporaryDirectory() as tmp:
            project = make_project(tmp)
            (project / "pyproject.toml").write_text("[project]\nname='x'\n")
            (project / "App.csproj").write_text("<Project/>")
            for tool, extra in (
                    ("mutmut", ["--source-paths", "src"]),
                    ("stryker-net", ["--project-file", "App.csproj",
                                     "--since", "main"])):
                out = io.StringIO()
                with redirect_stdout(out):
                    code = main(["--project", str(project), "--tool", tool,
                                 "--dry-run", *extra])
                plan = json.loads(out.getvalue())["plan"]
                self.assertEqual(0, code)
                self.assertIn(plan["version"],
                              plan["tool_install_command"])



class CargoMutantsAdapterTest(unittest.TestCase):
    def test_cargo_mutants_normalise_outcomes(self):
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp, "outcomes.json")
            def outcome(summary, line):
                return {"scenario": {"Mutant": {
                            "name": f"src/lib.rs:{line}: replace > with >=",
                            "package": "reservation",
                            "file": "src/lib.rs", "function": None,
                            "span": {"start": {"line": line, "column": 5},
                                     "end": {"line": line, "column": 6}},
                            "replacement": ">=", "genre": "BinaryOperator"}},
                        "summary": summary}
            path.write_text(json.dumps({"outcomes": [
                {"scenario": "Baseline", "summary": "Success"},
                outcome("CaughtMutant", 2),
                outcome("MissedMutant", 3),
                outcome("Unviable", 4),
                outcome("Timeout", 5)]}))
            mutants = run_mutation.normalise_cargo_mutants(path)
        self.assertEqual(["Killed", "Survived", "CompileError", "Timeout"],
                         [m["status"] for m in mutants])
        self.assertEqual("src/lib.rs", mutants[0]["file"])
        self.assertEqual(2, mutants[0]["line"])
        self.assertEqual("BinaryOperator", mutants[0]["mutator"])
        self.assertTrue(mutants[0]["detected"])
        self.assertFalse(mutants[2]["detected"])

    def test_cargo_mutants_command_pinned_and_diff_scoped(self):
        with tempfile.TemporaryDirectory() as tmp:
            project = make_project(tmp)
            (project / "Cargo.toml").write_text('[package]\nname="x"\n')
            diff = Path(tmp, "pr.diff")
            diff.write_text("diff --git a/src/lib.rs b/src/lib.rs\n")
            out = io.StringIO()
            with redirect_stdout(out):
                code = main(["--project", str(project),
                             "--tool", "cargo-mutants", "--dry-run",
                             "--in-diff", str(diff),
                             "--file-glob", "src/lib.rs",
                             "--concurrency", "2"])
            plan = json.loads(out.getvalue())["plan"]
            self.assertEqual(0, code)
            self.assertIn("cargo install cargo-mutants --version 27.1.0",
                          plan["tool_install_command"])
            self.assertIn("mutants --output", plan["mutation_command"])
            self.assertIn("--baseline skip", plan["mutation_command"])
            self.assertIn(f"--in-diff {diff}", plan["mutation_command"])
            self.assertIn("--file src/lib.rs", plan["mutation_command"])
            self.assertIn("--jobs 2", plan["mutation_command"])
            self.assertEqual("cargo test", plan["preflight"])


if __name__ == "__main__":
    unittest.main()


class HundredRepoFixesTest(unittest.TestCase):
    def test_find_report_ignores_schema_and_node_modules(self):
        with tempfile.TemporaryDirectory() as td:
            root = Path(td)
            (root / "node_modules" / "x").mkdir(parents=True)
            (root / "node_modules" / "x" / "mutation.json").write_text(
                '{"files": {}}')
            (root / "mutation-testing-report-schema.json").write_text('{}')
            self.assertIsNone(run_mutation.find_report("stryker", root))
            (root / "reports" / "mutation").mkdir(parents=True)
            good = root / "reports" / "mutation" / "mutation.json"
            good.write_text('{"files": {}}')
            self.assertEqual(run_mutation.find_report("stryker", root), good)

    def test_copy_keeps_src_bin_for_js(self):
        with tempfile.TemporaryDirectory() as td:
            src = Path(td) / "proj"; (src / "src" / "bin").mkdir(parents=True)
            (src / "src" / "bin" / "cli.js").write_text("x")
            (src / "bin").mkdir(); (src / "bin" / "tool").write_text("y")
            dest = run_mutation.copy_project(src, Path(td) / "copy", "stryker")
            self.assertTrue((dest / "src" / "bin" / "cli.js").is_file())
            self.assertTrue((dest / "bin" / "tool").is_file())
            dest2 = run_mutation.copy_project(src, Path(td) / "copy2", "stryker-net")
            self.assertFalse((dest2 / "bin").exists())
            self.assertTrue((dest2 / "src" / "bin" / "cli.js").is_file())

    def test_compat_table_vitest5_and_tap(self):
        self.assertEqual(run_mutation.TEST_RUNNER_COMPAT["vitest"][1], "6.0.0")
        self.assertIn("tap", run_mutation.TEST_RUNNER_COMPAT)
        self.assertEqual(run_mutation.DEFAULT_VERSIONS["stryker"], "10.2.0")

    def test_mutmut_test_deps_in_install_command(self):
        cmd = run_mutation.mutmut_tool_install_command(
            "3.10.0", "/tmp/tool", "hypothesis,pytest-asyncio")
        self.assertIn("hypothesis", cmd)

    def test_pnpm_config_written_in_copy(self):
        with tempfile.TemporaryDirectory() as td:
            note = run_mutation.ensure_pnpm_stryker_config(td, "vitest")
            self.assertIn("appendPlugins", (Path(td) / "stryker.config.mjs").read_text())
            self.assertIn("vitest-runner", note)


class PackageManagerWarningTest(unittest.TestCase):
    def test_absent_declared_manager_warns(self):
        with tempfile.TemporaryDirectory() as tmp:
            Path(tmp, "package.json").write_text("{}")
            Path(tmp, "pnpm-lock.yaml").write_text("")
            discovery = discover_js(tmp)
            self.assertEqual("pnpm", discovery["manager"])
            self.assertIn("no packageManager field", discovery["warning"])


class DailyEvalFixesTest(unittest.TestCase):
    def test_unsupported_js_runner_detected(self):
        with tempfile.TemporaryDirectory() as tmp:
            for script, name in (("node --test", "node --test"),
                                 ("bun test", "bun test"),
                                 ("deno test -A", "deno test")):
                Path(tmp, "package.json").write_text(json.dumps(
                    {"scripts": {"test": script}}))
                found = run_mutation.detect_unsupported_js_runner(tmp)
                self.assertEqual(name, found["runner"])
                self.assertIn("manual mode", found["error"])
            Path(tmp, "package.json").write_text(json.dumps(
                {"scripts": {"test": "vitest run"}}))
            self.assertIsNone(run_mutation.detect_unsupported_js_runner(tmp))

    def test_disk_check_threshold(self):
        check = run_mutation.disk_check("/tmp", minimum_mb=10**9)
        self.assertFalse(check["ok"])
        self.assertIn("--work-dir", check["error"])

    def test_windows_only_dotnet_detected(self):
        with tempfile.TemporaryDirectory() as tmp:
            Path(tmp, "App.Tests.csproj").write_text(
                "<Project><PropertyGroup><TargetFrameworks>"
                "net471;net7.0-windows</TargetFrameworks>"
                "</PropertyGroup></Project>")
            found = run_mutation.detect_windows_only_dotnet(tmp)
            if run_mutation.platform.system() != "Windows":
                self.assertIsNotNone(found)
                self.assertIn("Windows CI", found["error"])

    def test_mutmut_project_deps_by_manifest(self):
        with tempfile.TemporaryDirectory() as tmp:
            self.assertIsNone(run_mutation.mutmut_project_deps(tmp))
            Path(tmp, "uv.lock").write_text("")
            self.assertEqual("uv", run_mutation.mutmut_project_deps(tmp)["manager"])
            cmd = run_mutation.mutmut_deps_install_command("/tmp/tool", tmp, "uv")
            self.assertIn("install -q -e", cmd)

    def test_pit_module_scopes_commands(self):
        args = SimpleNamespace(tool="pit", module="core",
                               target_tests=["com.example.FooTest"],
                               target_classes=None, test_files=[],
                               test_runner=None, package=[])
        self.assertIn("-pl core -am", run_mutation.default_preflight(args))
        self.assertIn("-Dtest=com.example.FooTest",
                      run_mutation.default_preflight(args))
        cmd = run_mutation.mutation_command("pit", "1.17.4", "/tmp/copy", args)
        self.assertTrue(cmd.startswith("mvn -pl core org.pitest"))

    def test_slice_scoped_preflights(self):
        args = SimpleNamespace(tool="stryker", test_files=["src/a.test.ts"],
                               test_runner="vitest", module=None,
                               target_tests=[], package=[])
        cmd = run_mutation.default_preflight(
            args, {"js": {"manager": "pnpm"}})
        self.assertEqual("pnpm exec vitest run src/a.test.ts", cmd)


class DailyEvalFixesTest(unittest.TestCase):
    def test_js_runner_autodetected_vitest_and_mocha(self):
        for runner, version in (("vitest", "^4.1.0"), ("mocha", "^11.0.0")):
            with tempfile.TemporaryDirectory() as tmp, ALL_MANAGERS_PRESENT:
                project = make_js_project(tmp, {
                    "scripts": {"test": f"{runner} run" if runner == "vitest" else "mocha tests/"},
                    "devDependencies": {runner: version}}, ["package-lock.json"])
                plan = build_plan(make_args(project, "stryker"))
                self.assertEqual(runner, plan["stryker"]["test_runner"])
                self.assertIn(f"@stryker-mutator/{runner}-runner@",
                              plan["tool_install_command"])
                self.assertIsNone(plan["error"])

    def test_js_runner_ambiguous_or_absent_stops(self):
        with tempfile.TemporaryDirectory() as tmp, ALL_MANAGERS_PRESENT:
            project = make_js_project(tmp, {"devDependencies": {
                "vitest": "^4.0.0", "jest": "^29.0.0"}})
            self.assertIn("multiple", build_plan(make_args(project, "stryker"))["error"])
        with tempfile.TemporaryDirectory() as tmp, ALL_MANAGERS_PRESENT:
            project = make_js_project(tmp, {"scripts": {"test": "echo hi"}})
            self.assertIn("no supported JS test runner",
                          build_plan(make_args(project, "stryker"))["error"])

    def test_pit_gradle_without_pom_stops(self):
        with tempfile.TemporaryDirectory() as tmp:
            project = Path(tmp, "project"); project.mkdir()
            (project / "build.gradle.kts").write_text("plugins { kotlin(\"jvm\") }")
            plan = build_plan(make_args(project, "pit"))
            self.assertEqual("gradle", plan["pit"]["build"]["build_tool"])
            self.assertIn("Gradle project detected", plan["error"])

    def test_dotnet_and_cargo_scope_discovery_warns(self):
        with tempfile.TemporaryDirectory() as tmp:
            project = Path(tmp, "project")
            (project / "src/App").mkdir(parents=True)
            (project / "tests/App.Tests").mkdir(parents=True)
            (project / "src/App/App.csproj").write_text("<Project/>")
            (project / "tests/App.Tests/App.Tests.csproj").write_text(
                "<Project><PackageReference Include=\"Microsoft.NET.Test.Sdk\"/></Project>")
            plan = build_plan(make_args(project, "stryker-net"))
            self.assertEqual("tests/App.Tests/App.Tests.csproj",
                             plan["stryker_net"]["discovery"]["suggested_test_project"])
            self.assertIn("whole solution", plan["stryker_net"]["scope_warning"])
        with tempfile.TemporaryDirectory() as tmp:
            project = Path(tmp, "project"); (project / "src").mkdir(parents=True)
            (project / "Cargo.toml").write_text('[package]\nname = "reservation"\n')
            (project / "src/lib.rs").write_text("pub fn f() {}")
            plan = build_plan(make_args(project, "cargo-mutants"))
            self.assertEqual("reservation",
                             plan["cargo_mutants"]["discovery"]["suggested_package"])
            self.assertIn("whole crate", plan["cargo_mutants"]["scope_warning"])

    def test_mutmut_package_root_and_test_selection(self):
        with tempfile.TemporaryDirectory() as tmp:
            project = Path(tmp, "project")
            (project / "pkg/sub").mkdir(parents=True)
            (project / "pkg/__init__.py").write_text("")
            (project / "pkg/sub/__init__.py").write_text("")
            (project / "pkg/sub/mod.py").write_text("x = 1\n")
            sug = run_mutation.mutmut_package_root(project, ["pkg/sub/mod.py"])
            self.assertEqual("pkg", sug[0]["package_root"])
            args = make_args(project, "mutmut", source_paths=["pkg/sub/mod.py"],
                             only_mutate=[], test_files=["tests/test_mod.py"],
                             test_selection="exact_remaining")
            status = run_mutation.ensure_mutmut_config(project, args)
            cfg = (project / "pyproject.toml").read_text()
            self.assertIn('source_paths = ["pkg"]', cfg)
            self.assertIn('only_mutate = ["pkg/sub/mod.py"]', cfg)
            self.assertIn('"-k", "exact_remaining"', cfg)
            self.assertIn("-k exact_remaining",
                          run_mutation.mutmut_preflight_command(
                              "/tmp/tool", ["tests/test_mod.py"], "exact_remaining"))

    def test_no_coverage_scoped_label_and_manual_validation(self):
        mutants = [{"file": "a.ts", "line": 1, "status": "NoCoverage",
                    "mutator": "M", "description": ""}]
        self.assertIn("selected tests",
                      summarise(mutants, scoped_test_files=["a.test.ts"])["no_coverage_label"])
        with tempfile.TemporaryDirectory() as tmp:
            project = make_project(tmp)
            args = make_args(project, "manual", file="src/missing.py",
                             find="x", replace="y", claim="c", witness="true")
            plan = build_plan(args)
            self.assertIn("manual file not found", plan["error"])
            args.file = "src/reservation.py"; args.find = "not present"
            self.assertIn("exactly once", build_plan(args)["error"])


class Eval20261227FixesTest(unittest.TestCase):
    def test_partial_range_and_lockfile_version(self):
        with tempfile.TemporaryDirectory() as tmp:
            project = make_js_project(tmp, {"devDependencies": {
                "vitest": "^3", "typescript": "^5.7"}},
                ["package-lock.json"])
            (project / "package-lock.json").write_text(json.dumps(
                {"packages": {"node_modules/vitest": {"version": "3.2.4"}}}))
            record = test_runner_compat(project, "vitest")
            self.assertEqual("compatible", record["status"])
            self.assertEqual("3.2.4", record["checked_version"])
            self.assertEqual("lockfile", record["version_source"])
        with tempfile.TemporaryDirectory() as tmp:
            project = make_js_project(tmp, {"devDependencies": {"vitest": "^3"}})
            record = test_runner_compat(project, "vitest")
            self.assertEqual("compatible", record["status"])
            self.assertEqual("declared-range-floor", record["version_source"])

    def test_manifest_required_per_adapter(self):
        with tempfile.TemporaryDirectory() as tmp:
            project = Path(tmp, "project"); (project / "files").mkdir(parents=True)
            (project / "files" / "loose.rs").write_text("fn main() {}")
            plan = build_plan(make_args(project, "cargo-mutants"))
            self.assertIn("no Cargo.toml", plan["error"])
            self.assertIsNone(plan["mutation_command"])
            self.assertIsNone(plan["preflight"])

    def test_timeout_labelled_incomplete_not_killed(self):
        mutants = [{"file": "a.py", "line": 1, "status": "Timeout",
                    "mutator": "M", "description": ""},
                   {"file": "a.py", "line": 2, "status": "Killed",
                    "mutator": "M", "description": ""}]
        summary = summarise(mutants)
        self.assertTrue(summary["incomplete"])
        self.assertIn("inconclusive", summary["timeout_label"])
        self.assertIn("not proven killed", summary["timeout_label"])

    def test_mutmut_plugins_from_addopts_and_dependency_groups(self):
        with tempfile.TemporaryDirectory() as tmp:
            project = Path(tmp, "project"); project.mkdir()
            (project / "pyproject.toml").write_text(
                "[project]\nname='x'\n[tool.pytest.ini_options]\n"
                "addopts='--cov=src -q'\n[dependency-groups]\n"
                "dev=['pytest-mock>=3']\n")
            self.assertEqual(["pytest-cov", "pytest-mock"],
                             run_mutation.mutmut_test_plugins(project))
            plan = build_plan(make_args(project, "mutmut"))
            self.assertIn("pytest-cov", plan["tool_install_command"])
            self.assertEqual(["pytest-cov", "pytest-mock"],
                             plan["mutmut"]["detected_test_plugins"])

    def test_pit_modules_suggested_and_gradle_commands_null(self):
        with tempfile.TemporaryDirectory() as tmp:
            project = Path(tmp, "project"); project.mkdir()
            (project / "pom.xml").write_text(
                "<project><modules><module>core</module>"
                "<module>web</module></modules></project>")
            plan = build_plan(make_args(project, "pit"))
            self.assertEqual(["core", "web"], plan["pit"]["modules"])
            self.assertIn("whole Maven reactor", plan["pit"]["scope_warning"])
            self.assertIn("--module", plan["pit"]["scope_warning"])
        with tempfile.TemporaryDirectory() as tmp:
            project = Path(tmp, "project"); project.mkdir()
            (project / "build.gradle.kts").write_text("plugins {}")
            plan = build_plan(make_args(project, "pit"))
            self.assertIn("Gradle", plan["error"])
            self.assertIsNone(plan["preflight"])
            self.assertIsNone(plan["mutation_command"])

    def test_unsupported_runner_named_borp_karma(self):
        for script, name in (("borp --coverage", "borp"),
                             ("karma start", "karma")):
            with tempfile.TemporaryDirectory() as tmp:
                project = make_js_project(tmp, {"scripts": {"test": script}})
                found = run_mutation.detect_unsupported_js_runner(project)
                self.assertIn(name, found["runner"])
                self.assertIn(name, found["error"])


class Eval20261228Test(unittest.TestCase):
    def test_mass_runtime_error_is_incomplete_failed(self):
        mutants = ([{"file": "a.ts", "line": i, "status": "RuntimeError",
                     "mutator": "x", "description": ""} for i in range(54)]
                   + [{"file": "a.ts", "line": 99, "status": "NoCoverage",
                       "mutator": "x", "description": ""}])
        summary = summarise(mutants)
        self.assertTrue(summary["incomplete"])
        self.assertTrue(summary["error_run_failed"])
        self.assertIn("RuntimeError", summary["error_label"])

    def test_csv_string_not_characters(self):
        self.assertEqual(["pytest-cov"], run_mutation._csv("pytest-cov"))
        self.assertEqual(["a", "b"], run_mutation._csv("a,b"))

    def test_mutmut_plan_preflight_scoped_and_hypothesis(self):
        with tempfile.TemporaryDirectory() as tmp:
            project = Path(tmp, "project"); project.mkdir()
            (project / "pyproject.toml").write_text(
                "[project]\nname='x'\n[dependency-groups]\n"
                "dev=['pytest-cov>=5','hypothesis>=6']\n")
            args = make_args(project, "mutmut")
            args.test_files = ["test_x.py"]
            plan = build_plan(args)
            self.assertIn("tool/bin/python' -m pytest -q test_x.py",
                          plan["preflight"])
            self.assertEqual(["pytest-cov", "hypothesis"],
                             plan["mutmut"]["test_deps"])
            self.assertIn("hypothesis", plan["tool_install_command"])

    def test_pit_junit5_in_module(self):
        with tempfile.TemporaryDirectory() as tmp:
            project = Path(tmp, "project")
            (project / "rdm-ui").mkdir(parents=True)
            (project / "pom.xml").write_text(
                "<project><modules><module>rdm-ui</module></modules></project>")
            (project / "rdm-ui" / "pom.xml").write_text(
                "<project><dependency><artifactId>junit-jupiter-api"
                "</artifactId></dependency></project>")
            args = make_args(project, "pit"); args.module = "rdm-ui"
            plan = build_plan(args)
            self.assertTrue(plan["pit"]["junit5"]["detected"])
            self.assertTrue(plan["pit"]["junit5"]["enabled"])

    def test_manual_install_once_plan(self):
        with tempfile.TemporaryDirectory() as tmp:
            project = make_js_project(tmp, {"scripts": {"test": "node t.js"}})
            (project / "package-lock.json").write_text("{}")
            args = make_args(project, "manual")
            args.file = "src/a.js"; args.find = "x"; args.replace = "y"
            args.witness = "node t.js"; args.manual_install = True; args.claim = ""
            (project / "src").mkdir(exist_ok=True)
            (project / "src" / "a.js").write_text("x")
            plan = build_plan(args)
            self.assertEqual("npm ci", plan["install_command"])


class Eval20261229And30Test(unittest.TestCase):
    def test_tap_preflight_disables_coverage_gate(self):
        args = SimpleNamespace(tool="stryker", test_files=["test/a.js"],
                               test_runner="tap", module=None,
                               target_tests=[], package=[])
        self.assertEqual("npx tap --no-coverage test/a.js",
                         run_mutation.default_preflight(
                             args, {"js": {"manager": "npm"}}))
        args.test_files = []
        self.assertEqual("npx tap --no-coverage",
                         run_mutation.default_preflight(
                             args, {"js": {"manager": "npm"}}))

    def test_node_test_with_loader_flags_named_unsupported(self):
        for script in ("node --import tsx --test test/",
                       "node --loader ts-node/esm --test",
                       "node -r ./setup.js --test tests/",
                       "node --test"):
            with tempfile.TemporaryDirectory() as tmp:
                Path(tmp, "package.json").write_text(json.dumps(
                    {"scripts": {"test": script}}))
                found = run_mutation.detect_unsupported_js_runner(tmp)
                self.assertEqual("node --test", found["runner"], script)
                self.assertIn("manual mode", found["error"])
        with tempfile.TemporaryDirectory() as tmp:
            Path(tmp, "package.json").write_text(json.dumps(
                {"scripts": {"test": "node build.js --test"}}))
            self.assertIsNone(
                run_mutation.detect_unsupported_js_runner(tmp))

    def test_mismatched_slice_warning(self):
        mutants = ([{"file": "a.py", "line": i, "status": "NoCoverage",
                     "mutator": "x", "description": ""} for i in range(95)]
                   + [{"file": "a.py", "line": 100 + i, "status": st,
                       "mutator": "x", "description": ""}
                      for i, st in enumerate(
                          ["Killed", "Killed", "Killed",
                           "Survived", "Survived"])])
        summary = summarise(mutants, scoped_test_files=["test_a.py"])
        self.assertIn("mismatched slice", summary["slice_warning"])
        self.assertIn("95/100", summary["slice_warning"])
        self.assertIn("only 5 were decided", summary["slice_warning"])
        balanced = summarise(mutants[:10] + mutants[95:])
        self.assertNotIn("slice_warning", balanced)

    def test_mutmut_config_only_pyproject_not_installable(self):
        with tempfile.TemporaryDirectory() as tmp:
            project = Path(tmp, "project"); project.mkdir()
            (project / "pyproject.toml").write_text(
                "[tool.pytest.ini_options]\npythonpath = ['.']\n")
            deps = run_mutation.mutmut_project_deps(project)
            self.assertEqual("pip", deps["manager"])
            self.assertFalse(deps["installable"])
            self.assertIn("config-only", deps["reason"])
            plan = build_plan(make_args(project, "mutmut"))
            self.assertFalse(plan["mutmut_project_deps"]["installable"])
        with tempfile.TemporaryDirectory() as tmp:
            project = Path(tmp, "project"); project.mkdir()
            (project / "pyproject.toml").write_text(
                "[build-system]\nrequires = ['setuptools']\n"
                "[project]\nname = 'x'\nversion = '0.1'\n")
            self.assertTrue(
                run_mutation.mutmut_project_deps(project)["installable"])
        with tempfile.TemporaryDirectory() as tmp:
            project = Path(tmp, "project"); project.mkdir()
            (project / "setup.py").write_text("from setuptools import setup\n")
            self.assertTrue(
                run_mutation.mutmut_project_deps(project)["installable"])

    def test_mutmut_pythonpath_env_includes_src_layout(self):
        with tempfile.TemporaryDirectory() as tmp:
            copy_dir = Path(tmp, "copy"); (copy_dir / "src").mkdir(parents=True)
            env = run_mutation.mutmut_pythonpath_env(copy_dir)
            entries = env["PYTHONPATH"].split(run_mutation.os.pathsep)
            self.assertEqual([str(copy_dir), str(copy_dir / "src")],
                             entries[:2])


class Eval20261231Test(unittest.TestCase):
    def test_tsx_test_wrapper_named_unsupported(self):
        for script in ("tsx --test test/",
                       "npx tsx --test 'src/**/*.test.ts'",
                       "tsx --tsconfig tsconfig.json --test",
                       "ts-node --test tests/"):
            with tempfile.TemporaryDirectory() as tmp:
                Path(tmp, "package.json").write_text(json.dumps(
                    {"scripts": {"test": script}}))
                found = run_mutation.detect_unsupported_js_runner(tmp)
                self.assertIn("--test (node:test wrapper)",
                              found["runner"], script)
                self.assertIn("manual mode", found["error"])
                self.assertIn("witness via", found["error"])
        with tempfile.TemporaryDirectory() as tmp:
            Path(tmp, "package.json").write_text(json.dumps(
                {"scripts": {"test": "tsx build.ts --test"}}))
            self.assertIsNone(
                run_mutation.detect_unsupported_js_runner(tmp))

    def test_tsx_wrapper_plan_error_single_and_actionable(self):
        with tempfile.TemporaryDirectory() as tmp, ALL_MANAGERS_PRESENT:
            project = make_js_project(tmp, {
                "scripts": {"test": "tsx --test test/"},
                "devDependencies": {"tsx": "^4.0.0"}},
                ["package-lock.json"])
            plan = build_plan(make_args(project, "stryker"))
            self.assertIn("tsx --test", plan["error"])
            self.assertNotIn("no supported JS test runner", plan["error"])
            self.assertIsNone(plan["mutation_command"])

    def test_mutmut_file_in_package_suggests_root_with_siblings(self):
        with tempfile.TemporaryDirectory() as tmp:
            project = Path(tmp, "project")
            (project / "pkg").mkdir(parents=True)
            (project / "pkg/__init__.py").write_text("")
            (project / "pkg/constants.py").write_text("LIMIT = 8\n")
            (project / "pkg/rules.py").write_text(
                "from pkg.constants import LIMIT\n"
                "from .constants import LIMIT as L2\n")
            sug = run_mutation.mutmut_package_root(
                project, ["pkg/rules.py"])
            self.assertEqual(1, len(sug))
            self.assertEqual("pkg", sug[0]["package_root"])
            self.assertEqual("pkg/rules.py", sug[0]["only_mutate"])
            self.assertIn("constants", sug[0]["sibling_imports"])
            # Already the package root: no suggestion.
            self.assertEqual([], run_mutation.mutmut_package_root(
                project, ["pkg"]))
            args = make_args(project, "mutmut",
                             source_paths=["pkg/rules.py"],
                             only_mutate=[], test_files=[],
                             test_selection=None)
            run_mutation.ensure_mutmut_config(project, args)
            cfg = (project / "pyproject.toml").read_text()
            self.assertIn('source_paths = ["pkg"]', cfg)
            self.assertIn('only_mutate = ["pkg/rules.py"]', cfg)

    def test_mutmut_xdist_addopts_neutralised_for_mutmut_phases(self):
        with tempfile.TemporaryDirectory() as tmp:
            project = Path(tmp, "project"); project.mkdir()
            (project / "pyproject.toml").write_text(
                "[project]\nname='x'\n"
                "[tool.pytest.ini_options]\naddopts = '-n auto -q'\n")
            xdist = run_mutation.mutmut_xdist_addopts(project)
            self.assertTrue(xdist["detected"])
            self.assertEqual("auto", xdist["value"])
            self.assertIn("pytest-xdist",
                          run_mutation.mutmut_test_plugins(project))
            args = make_args(project, "mutmut", source_paths=["src"],
                             only_mutate=[], test_files=[],
                             test_selection=None)
            note = run_mutation.ensure_mutmut_config(project, args)
            cfg = (project / "pyproject.toml").read_text()
            self.assertIn(
                'pytest_add_cli_args = ["-n0"]', cfg)
            self.assertIn("neutralised for mutmut", note)
            plan = build_plan(make_args(project, "mutmut"))
            self.assertTrue(plan["mutmut"]["xdist_addopts"]["detected"])
        with tempfile.TemporaryDirectory() as tmp:
            project = Path(tmp, "project"); project.mkdir()
            (project / "pytest.ini").write_text(
                "[pytest]\naddopts = -n0 -q\n")
            self.assertFalse(
                run_mutation.mutmut_xdist_addopts(project)["detected"])

    def test_preflight_three_states(self):
        classify = run_mutation.classify_preflight
        self.assertEqual("timeout_inconclusive", classify(
            {"timed_out": True, "passed": False, "exit_code": None,
             "output_tail": "partial mocha output"}))
        self.assertEqual("no_tests_executed", classify(
            {"timed_out": False, "passed": False, "exit_code": 1,
             "output_tail": "No tests found, exiting with code 1\n"
                            "Tests: 0 total"}))
        self.assertEqual("no_tests_executed", classify(
            {"timed_out": False, "passed": True, "exit_code": 0,
             "output_tail": "0 passing (2ms)"}))
        self.assertEqual("no_tests_executed", classify(
            {"timed_out": False, "passed": False, "exit_code": 5,
             "output_tail": "collected 0 items"}))
        self.assertEqual("red_suite", classify(
            {"timed_out": False, "passed": False, "exit_code": 1,
             "output_tail": "1 failed, 3 passed"}))
        self.assertEqual("passed", classify(
            {"timed_out": False, "passed": True, "exit_code": 0,
             "output_tail": "running 0 tests\ntest result: ok. "
                            "5 passed"}))

    def test_run_command_timeout_preserves_partial_output(self):
        run = run_mutation.run_command(
            f"{sys.executable} -c \"print('progress-line', flush=True);"
            " import time; time.sleep(5)\"",
            "/tmp", timeout=1)
        self.assertTrue(run["timed_out"])
        self.assertIn("progress-line", run["output_tail"])
        self.assertEqual("timeout_inconclusive",
                         run_mutation.classify_preflight(run))

class P1_20270101(unittest.TestCase):
    def test_suggested_project_file_full_relative_path(self):
        with tempfile.TemporaryDirectory() as tmp:
            project = Path(tmp, "project")
            (project / "app").mkdir(parents=True)
            (project / "app/app.csproj").write_text("<Project/>")
            (project / "app_tests").mkdir()
            (project / "app_tests/app_tests.csproj").write_text(
                "<Project><ItemGroup><PackageReference "
                "Include=\"Microsoft.NET.Test.Sdk\"/></ItemGroup></Project>")
            scope = run_mutation.discover_dotnet_scope(project)
            self.assertEqual("app/app.csproj", scope["suggested_project_file"])
            self.assertEqual("app_tests/app_tests.csproj",
                             scope["suggested_test_project"])

    def test_mutmut_effective_config_recorded_in_plan_and_copy(self):
        with tempfile.TemporaryDirectory() as tmp:
            project = Path(tmp, "project")
            (project / "pkg").mkdir(parents=True)
            (project / "pkg/__init__.py").write_text("")
            (project / "pkg/utils.py").write_text("x = 1\n")
            (project / "pyproject.toml").write_text("[project]\nname='x'\n")
            args = make_args(project, "mutmut",
                             source_paths=["pkg/utils.py"], only_mutate=[],
                             test_files=[], test_selection=None)
            plan = build_plan(args)
            eff = plan["mutmut"]["effective_config"]
            self.assertEqual(["pkg/utils.py"], eff["requested_source_paths"])
            self.assertEqual(["pkg"], eff["effective_source_paths"])
            self.assertEqual(["pkg/utils.py"], eff["effective_only_mutate"])
            run_mutation.ensure_mutmut_config(project, args)
            rec = run_mutation.mutmut_config_record(project, args)
            self.assertEqual(["pkg"], rec["effective_source_paths"])
            self.assertEqual(["pkg/utils.py"], rec["effective_only_mutate"])


class Eval20270102Test(unittest.TestCase):
    def test_mass_timeout_is_incomplete_failed(self):
        mutants = ([{"file": "a.ts", "line": i, "status": "Timeout",
                     "mutator": "x", "description": ""} for i in range(28)]
                   + [{"file": "a.ts", "line": 90, "status": "Killed",
                       "mutator": "x", "description": ""}]
                   + [{"file": "a.ts", "line": 100 + i,
                       "status": "NoCoverage", "mutator": "x",
                       "description": ""} for i in range(26)])
        summary = summarise(mutants)
        self.assertTrue(summary["incomplete"])
        self.assertTrue(summary["timeout_run_failed"])

    def test_few_timeouts_stay_incomplete_not_failed(self):
        mutants = ([{"file": "a.ts", "line": i, "status": "Killed",
                     "mutator": "x", "description": ""} for i in range(20)]
                   + [{"file": "a.ts", "line": 99, "status": "Timeout",
                       "mutator": "x", "description": ""}])
        summary = summarise(mutants)
        self.assertTrue(summary["incomplete"])
        self.assertNotIn("timeout_run_failed", summary)

    def test_node_engines_incompatible_stops_plan(self):
        with tempfile.TemporaryDirectory() as tmp:
            project = make_js_project(tmp, {
                "engines": {"node": "16.x"},
                "scripts": {"test": "jest"},
                "devDependencies": {"jest": "^29.0.0"}})
            with mock.patch.object(run_mutation, "current_node_version",
                                   return_value="24.0.0"):
                plan = build_plan(make_args(project, "stryker"))
            self.assertEqual("incompatible",
                             plan["node_engines"]["status"])
            self.assertIn("16.x", plan["error"])
            self.assertIn("v24.0.0", plan["error"])
            self.assertIn("EBADENGINE", plan["error"])
            self.assertIsNone(plan["install_command"])
            self.assertIsNone(plan["mutation_command"])

    def test_node_engines_ranges(self):
        cases = [(">=18", "24.0.0", True), ("^20.0.0", "24.0.0", False),
                 ("18 || 20", "20.1.0", True),
                 ("16.x", "16.20.0", True),
                 ("~18.2.0", "18.3.0", False),
                 ("14 - 18", "18.9.0", True)]
        for required, current, expected in cases:
            self.assertEqual(
                expected,
                run_mutation._node_range_satisfied(required, current),
                (required, current))
