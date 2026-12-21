"""check.yml has no trim gate or job: a fall in the test count is a habits notice (owner 12-20 Q5, PR #2958)."""

from __future__ import annotations

import re
import unittest
from pathlib import Path

ROOT = next(p for p in Path(__file__).resolve().parents if (p / ".github/workflows/check.yml").is_file())
WORKFLOW = ROOT / ".github/workflows/check.yml"
JOB = re.compile(r"^  ([\w-]+):\s*$", re.M)


def jobs() -> dict[str, str]:
    text = WORKFLOW.read_text(encoding="utf-8")
    marks = list(JOB.finditer(text))
    return {
        m.group(1): text[m.end() : (marks[i + 1].start() if i + 1 < len(marks) else len(text))]
        for i, m in enumerate(marks)
    }


class NoTrimPath(unittest.TestCase):
    def test_no_trim_measure_or_habits_job(self) -> None:
        found = jobs()
        self.assertIn("guards", found)
        self.assertNotIn("trim-measure", found)
        self.assertNotIn("habits", found)

    def test_guards_runs_every_guard_with_no_trim_gate(self) -> None:
        guards = jobs()["guards"]
        self.assertIn("      - id: guards\n        run: bash factory/ci/guards.sh\n", guards)
        self.assertNotIn("trim_coverage.py", guards)
        self.assertNotIn("SKIP_HABITS", guards)
        self.assertNotIn("outputs:", guards.split("    steps:")[0])

    def test_check_reads_no_trim_result(self) -> None:
        check = jobs()["check"]
        self.assertIn("    needs: [plan, shard, docs-light, guards, report-cards]\n", check)
        for gone in ("trim-measure", "needs.habits", "outputs.fell", "$TRIM", "$MEASURE"):
            self.assertNotIn(gone, check)


if __name__ == "__main__":
    unittest.main()
