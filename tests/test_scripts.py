import json
import sys
import tempfile
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).parents[1] / "skills/mutation-testing/scripts"))
from diff_score import scope, score  # noqa: E402
from normalise_pit_report import normalise  # noqa: E402
from normalise_stryker_report import normalise as normalise_stryker  # noqa: E402

MUTANT = {"file": "com/x/A.java", "line": 5, "status": "Killed"}


def report(status="KILLED", tag="killingTest"):
    xml = (f'<mutations><mutation status="{status}" detected="true">'
           f"<sourceFile>A.java</sourceFile><mutatedClass>com.x.A</mutatedClass>"
           f"<lineNumber>5</lineNumber><{tag}>t1</{tag}></mutation></mutations>")
    with tempfile.TemporaryDirectory() as tmp:
        path = Path(tmp, "mutations.xml")
        path.write_text(xml)
        return normalise(path)


class DiffScoreTest(unittest.TestCase):
    def test_equivalents_are_subtracted_once(self):
        statuses = ["Killed", "Killed", "Survived", "Equivalent"]
        result = score([{"status": s} for s in statuses])
        self.assertEqual(0.5, result["diff_score"])
        self.assertEqual(0.6667, result["diff_score_excl_equivalents"])

    def test_repository_path_matches_package_path(self):
        ranges = {"src/main/java/com/x/A.java": [[5, 5]]}
        self.assertEqual([MUTANT], scope([MUTANT], ranges))

    def test_partial_segment_and_no_match_fail(self):
        with self.assertRaises(ValueError):
            scope([MUTANT], {"src/xcom/x/A.java": [[1, 9]]})

    def test_ambiguous_path_fails(self):
        ranges = {"a/com/x/A.java": [[1, 9]], "b/com/x/A.java": [[1, 9]]}
        with self.assertRaises(ValueError):
            scope([MUTANT], ranges)

    def test_unchanged_line_is_out_of_scope(self):
        self.assertEqual([], scope([MUTANT], {"com/x/A.java": [[6, 9]]}))

    def test_unknown_status_fails(self):
        with self.assertRaises(ValueError):
            score([{"status": "Oops"}])


class NormaliseTest(unittest.TestCase):
    def test_reads_both_killing_test_tags(self):
        for tag in ("killingTest", "killingTests"):
            self.assertEqual(["t1"], report(tag=tag)[0]["killing_tests"])

    def test_unknown_status_fails(self):
        with self.assertRaises(ValueError):
            report(status="OOPS")


def stryker(status):
    data = {
        "files": {"src/a.ts": {"mutants": [{
            "mutatorName": "EqualityOperator", "status": status,
            "location": {"start": {"line": 3}}, "killedBy": ["0"],
        }]}},
        "testFiles": {"a.test.ts": {"tests": [{"id": "0", "name": "t1"}]}},
    }
    with tempfile.TemporaryDirectory() as tmp:
        path = Path(tmp, "mutation.json")
        path.write_text(json.dumps(data))
        return normalise_stryker(path)


class NormaliseStrykerTest(unittest.TestCase):
    def test_maps_fields(self):
        mutant = stryker("Killed")[0]
        self.assertEqual("src/a.ts", mutant["file"])
        self.assertEqual(3, mutant["line"])
        self.assertEqual(["t1"], mutant["killing_tests"])

    def test_unfinished_status_fails(self):
        with self.assertRaises(ValueError):
            stryker("Pending")


if __name__ == "__main__":
    unittest.main()
