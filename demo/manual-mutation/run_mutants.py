"""Apply each manual mutant to a temporary copy, run the tests, write report.json."""
import json
import shutil
import subprocess
import sys
import tempfile
from pathlib import Path

HERE = Path(__file__).parent
MUTANTS = [
    ("control: deduction removed", "self.remaining -= seats", "pass", "Killed"),
    ("idempotency check dropped", "if idempotency_key in self.seen_keys:", "if False:", "Killed"),
    ("remaining-seats guard removed", 'raise ValueError("not enough seats")', "pass", "Killed"),
    ("remaining-seats boundary: > becomes >=", "seats > self.remaining", "seats >= self.remaining", "Killed"),
    ("positive-quantity guard removed", 'raise ValueError("quantity must be positive")', "pass", "Killed"),
    # Deliberate gap: no test asserts the quantity on a first confirmation.
    (
        "confirmation quantity zeroed on return",
        "self.seen_keys[idempotency_key] = confirmation\n        return confirmation",
        'self.seen_keys[idempotency_key] = confirmation\n        return {**confirmation, "quantity": 0}',
        "Survived",
    ),
]


def run_tests(source):
    with tempfile.TemporaryDirectory() as tmp:
        shutil.copy(HERE / "test_reservation.py", tmp)
        Path(tmp, "reservation.py").write_text(source, encoding="utf-8")
        command = [sys.executable, "-m", "pytest", "-q", "-p", "no:cacheprovider", tmp]
        return subprocess.run(command, capture_output=True).returncode


def main():
    original = (HERE / "reservation.py").read_text(encoding="utf-8")
    if run_tests(original) != 0:
        sys.exit("error: the suite must be green before mutating (is pytest installed?)")
    report, unexpected = [], []
    for name, old, new, expected in MUTANTS:
        if original.count(old) != 1:
            sys.exit(f"error: mutant does not apply exactly once: {name}")
        code = run_tests(original.replace(old, new))
        if code not in (0, 1):
            sys.exit(f"error: pytest failed to run for: {name}")
        status = "Survived" if code == 0 else "Killed"
        report.append({"mutant": name, "status": status})
        if status != expected:
            unexpected.append(name)
    text = json.dumps(report, indent=2) + "\n"
    (HERE / "report.json").write_text(text, encoding="utf-8")
    print(text, end="")
    if unexpected:
        sys.exit(f"error: unexpected verdict for: {unexpected}")


if __name__ == "__main__":
    main()
