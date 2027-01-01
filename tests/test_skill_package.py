"""Package-level gates from the NVIDIA SkillEvaluator review (2027-01-01).

The frontmatter test needs PyYAML (a real YAML parser): the bug it
guards against was a second ':' in an unquoted scalar, which lenient
hand-rolled parsers accept and strict harness parsers reject. CI's
skill-gate job installs PyYAML; locally the test skips without it.
"""
import json
import os
import sys
import tempfile
import unittest
from pathlib import Path
from unittest import mock

ROOT = Path(__file__).parents[1]
SKILL = ROOT / "skills" / "mutation-testing"
sys.path.insert(0, str(SKILL / "scripts"))
import run_mutation  # noqa: E402
from normalise_pit_report import normalise, parse_xml_hardened  # noqa: E402

try:
    import yaml
except ImportError:  # pragma: no cover - CI installs it
    yaml = None


@unittest.skipUnless(yaml, "PyYAML not installed (CI skill-gate has it)")
class FrontmatterTest(unittest.TestCase):
    def test_frontmatter_parses_with_strict_yaml(self):
        text = (SKILL / "SKILL.md").read_text(encoding="utf-8")
        fields = yaml.safe_load(text.split("---", 2)[1])
        self.assertEqual("mutation-testing", fields["name"])
        self.assertIsInstance(fields["description"], str)
        self.assertTrue(fields["description"].strip())
        self.assertIn("Adapters:", fields["compatibility"])
        manifest = json.loads((ROOT / "skills.json").read_text())
        self.assertEqual(manifest["version"],
                         str(fields["metadata"]["version"]))
        self.assertEqual(manifest["skills"][0]["description"],
                         fields["description"])


class PackageShapeTest(unittest.TestCase):
    def test_no_api_key_tool_inside_installed_package(self):
        # measure_trigger.py reads ANTHROPIC_API_KEY and calls a model
        # API; it is a repo dev tool (tools/), never part of the skill
        # a user installs.
        self.assertFalse((SKILL / "evals" / "measure_trigger.py").exists())
        self.assertTrue((ROOT / "tools" / "measure_trigger.py").is_file())
        for path in SKILL.rglob("*.py"):
            self.assertNotIn("api.anthropic.com",
                             path.read_text(encoding="utf-8"), str(path))

    def test_scripts_table_lists_every_bundled_script(self):
        text = (SKILL / "SKILL.md").read_text(encoding="utf-8")
        for script in sorted((SKILL / "scripts").glob("*.py")):
            self.assertIn(f"| `scripts/{script.name}` |", text)


class SubprocessEnvTest(unittest.TestCase):
    def test_credentials_not_handed_to_project_code(self):
        with mock.patch.dict(os.environ,
                             {"MY_SECRET_TOKEN": "shh", "PATH": "/usr/bin",
                              "LC_ALL": "C", "https_proxy": "http://x"}):
            env = run_mutation.command_env()
        self.assertNotIn("MY_SECRET_TOKEN", env)
        self.assertEqual("/usr/bin", env["PATH"])
        self.assertIn("LC_ALL", env)
        self.assertIn("https_proxy", env)

    def test_pass_env_is_explicit_and_recorded_by_name_only(self):
        with mock.patch.dict(os.environ, {"APPROVED_VAR": "v"}):
            env = run_mutation.command_env(pass_env=["APPROVED_VAR"])
        self.assertEqual("v", env["APPROVED_VAR"])
        run = run_mutation.run_trusted_shell_command(
            f"{sys.executable} -c \"print('ok')\"", "/tmp",
            origin="user-supplied")
        self.assertEqual("user-supplied", run["command_origin"])
        self.assertTrue(run["trusted_shell_command"])
        self.assertIn("PATH", run["env_keys"])


class HardenedXmlTest(unittest.TestCase):
    def test_doctype_and_entities_rejected(self):
        xml = ('<?xml version="1.0"?><!DOCTYPE m [<!ENTITY x "y">]>'
               "<mutations/>")
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp, "mutations.xml")
            path.write_text(xml)
            with self.assertRaises(ValueError):
                normalise(path)
            with self.assertRaises(ValueError):
                parse_xml_hardened(path)

    def test_plain_xml_still_parses(self):
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp, "pom.xml")
            path.write_text("<project><modelVersion>4</modelVersion>"
                            "</project>")
            root = parse_xml_hardened(path)
            self.assertEqual("project", root.tag)


if __name__ == "__main__":
    unittest.main()
