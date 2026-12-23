import io
import json
import sys
import tempfile
import unittest
from contextlib import redirect_stdout
from pathlib import Path

sys.path.insert(0, str(Path(__file__).parents[1] / "skills/mutation-testing/scripts"))
import run_mutation  # noqa: E402
from run_mutation import (  # noqa: E402
    build_plan, copy_project, install_command, main, summarise)


def make_project(root):
    project = Path(root, "project")
    (project / "src").mkdir(parents=True)
    (project / "src" / "pay.py").write_text(
        "def can_charge(amount, balance):\n    return amount <= balance\n")
    (project / "test_pay.py").write_text(
        "from src.pay import can_charge\n"
        "assert can_charge(100, 100)\n"
        "assert not can_charge(101, 100)\n")
    for excluded in (".git", "node_modules", "target", "build", "reports"):
        folder = project / excluded
        folder.mkdir()
        (folder / "junk.txt").write_text("junk")
    return project


WITNESS = f"{sys.executable} test_pay.py"


class CopyTest(unittest.TestCase):
    def test_exclusions_and_original_untouched(self):
        with tempfile.TemporaryDirectory() as tmp:
            project = make_project(tmp)
            dest = copy_project(project, Path(tmp, "copy"))
            for excluded in (".git", "node_modules", "target", "build", "reports"):
                self.assertFalse((dest / excluded).exists(), excluded)
            self.assertTrue((dest / "src" / "pay.py").is_file())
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

    def test_stryker_command_is_pinned(self):
        class Args:
            project, tool, out = ".", "stryker", None
            version = preflight = changed_ranges = None
            rerun = skip_install = False
        plan = build_plan(Args())
        self.assertIn("@stryker-mutator/core@10.1.1", plan["mutation_command"])
        self.assertIn(plan["install_command"], ("npm ci", "npm install"))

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


class ManualTest(unittest.TestCase):
    def run_manual(self, tmp, find, replace):
        project = make_project(tmp)
        out = Path(tmp, "out")
        buffer = io.StringIO()
        with redirect_stdout(buffer):
            code = main(["--project", str(project), "--tool", "manual",
                         "--out", str(out), "--file", "src/pay.py",
                         "--find", find, "--replace", replace,
                         "--claim", "exact-balance charge allowed",
                         "--witness", WITNESS])
        result = json.loads((out / "result.json").read_text())
        return code, result, project

    def test_boundary_mutant_is_killed_and_restored(self):
        with tempfile.TemporaryDirectory() as tmp:
            code, result, project = self.run_manual(
                tmp, "amount <= balance", "amount < balance")
            self.assertEqual(0, code)
            self.assertEqual("Killed", result["manual"]["verdict"])
            self.assertTrue(result["manual"]["restored"])
            self.assertTrue(result["preflight"]["passed"])
            self.assertIn("amount <= balance",
                          (project / "src" / "pay.py").read_text())

    def test_unwitnessed_mutant_survives(self):
        with tempfile.TemporaryDirectory() as tmp:
            code, result, _ = self.run_manual(
                tmp, "return amount <= balance",
                "return amount <= balance or amount == 0")
            self.assertEqual(0, code)
            self.assertEqual("Survived", result["manual"]["verdict"])

    def test_find_must_occur_once(self):
        with tempfile.TemporaryDirectory() as tmp:
            code, result, _ = self.run_manual(tmp, "amount", "amt")
            self.assertEqual(4, code)
            self.assertTrue(any("exactly once" in n for n in result["notes"]))

    def test_result_json_shape(self):
        with tempfile.TemporaryDirectory() as tmp:
            _, result, _ = self.run_manual(
                tmp, "amount <= balance", "amount < balance")
            for key in ("schema_version", "tool", "version", "project",
                        "started_at", "finished_at", "preflight", "counts",
                        "diff", "unstable_note", "notes", "original_modified"):
                self.assertIn(key, result)
            self.assertEqual("manual", result["tool"])
            self.assertFalse(result["original_modified"])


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
        report = {"files": {"src/pay.ts": {"mutants": [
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


if __name__ == "__main__":
    unittest.main()
