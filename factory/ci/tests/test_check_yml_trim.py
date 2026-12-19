"""check.yml's guards job: the trim gate and habits on every event, lane F46 of wiki/projects/process-followups.md."""

from __future__ import annotations

import os
import subprocess
import tempfile
import unittest
from pathlib import Path

ROOT = next(p for p in Path(__file__).resolve().parents if (p / ".github/workflows/check.yml").is_file())
WORKFLOW = ROOT / ".github/workflows/check.yml"
NOTICE = "::notice title=habits left out::"
# why: the guards step's shell runs as written in check.yml against this guards.sh stand-in

STAND_IN = """if [ "${1:-}" = --names ]; then
  [ -n "${NAMES_FAIL:-}" ] && exit 2
  printf '%s\\n' ruff habits py-sizes
  exit 0
fi
echo "CHECK_ONLY=${CHECK_ONLY:-all}"
exit "${GUARD_EXIT:-0}"
"""


def guards_job() -> list[str]:
    lines, inside = [], False
    for line in WORKFLOW.read_text(encoding="utf-8").splitlines():
        if line.startswith("  ") and not line.startswith("   ") and line.strip().endswith(":"):
            inside = line.strip() == "guards:"
            continue
        if inside:
            lines.append(line)
    if not lines:
        raise AssertionError("check.yml has no guards job")
    return lines


def step(step_id: str) -> list[str]:
    lines = guards_job()
    start = lines.index(f"      - id: {step_id}")
    end = next((i for i in range(start + 1, len(lines)) if lines[i].startswith("      - ")), len(lines))
    return lines[start:end]


def run_block(lines: list[str]) -> str:
    at = lines.index("        run: |")
    return "\n".join(line[10:] for line in lines[at + 1 :] if line.startswith("          ")) + "\n"


class GuardsStep(unittest.TestCase):
    def setUp(self) -> None:
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.dir = Path(tmp.name)
        (self.dir / "factory/ci").mkdir(parents=True)
        (self.dir / "factory/ci/guards.sh").write_text(STAND_IN, encoding="utf-8")
        self.script = run_block(step("guards"))

    def run_step(self, event: str, fell: str, **extra: str) -> subprocess.CompletedProcess[str]:
        env = {"PATH": os.environ["PATH"], "GITHUB_EVENT_NAME": event, "SKIP_HABITS": fell, **extra}
        return subprocess.run(
            ["bash", "-e", "-c", self.script], cwd=self.dir, env=env, capture_output=True, text=True, check=False
        )

    def test_a_push_whose_count_fell_leaves_habits_out_and_says_so(self) -> None:
        done = self.run_step("push", "true")
        self.assertEqual(0, done.returncode, done.stderr)
        self.assertIn("CHECK_ONLY=^(ruff|py-sizes)$", done.stdout)
        self.assertEqual(1, done.stdout.count(NOTICE))
        self.assertIn("pull request's CI judged", done.stdout)

    def test_a_scheduled_run_whose_count_fell_leaves_habits_out(self) -> None:
        done = self.run_step("schedule", "true")
        self.assertIn("CHECK_ONLY=^(ruff|py-sizes)$", done.stdout)
        self.assertIn(NOTICE, done.stdout)

    def test_a_pull_request_whose_count_fell_leaves_habits_to_its_job_without_the_notice(self) -> None:
        done = self.run_step("pull_request", "true")
        self.assertEqual(0, done.returncode, done.stderr)
        self.assertIn("CHECK_ONLY=^(ruff|py-sizes)$", done.stdout)
        self.assertNotIn(NOTICE, done.stdout)

    def test_no_fall_or_no_answer_from_the_gate_runs_every_guard(self) -> None:
        for fell in ("false", ""):
            with self.subTest(fell=fell):
                done = self.run_step("push", fell)
                self.assertEqual(0, done.returncode, done.stderr)
                self.assertIn("CHECK_ONLY=all", done.stdout)
                self.assertNotIn(NOTICE, done.stdout)

    def test_another_failing_guard_still_fails_a_push_whose_count_fell(self) -> None:
        done = self.run_step("push", "true", GUARD_EXIT="1")
        self.assertEqual(1, done.returncode)

    def test_a_guard_list_that_fails_fails_the_step(self) -> None:
        done = self.run_step("push", "true", NAMES_FAIL="1")
        self.assertNotEqual(0, done.returncode)
        self.assertNotIn("CHECK_ONLY=", done.stdout)


class TrimStep(unittest.TestCase):
    def test_the_gate_runs_on_every_event_and_cannot_fail_the_job(self) -> None:
        lines = step("trim")
        self.assertFalse([line for line in lines if line.strip().startswith("if:")], "the gate runs on push too")
        self.assertIn("        continue-on-error: true", lines)
        self.assertIn("trim_coverage.py --fewer HEAD^1", "\n".join(lines))

    def test_the_guards_step_reads_the_gate(self) -> None:
        self.assertIn("          SKIP_HABITS: ${{ steps.trim.outputs.fell }}", step("guards"))


class OneGateRun(unittest.TestCase):
    """The gate runs once, in the guards job; no separate trim job repeats it (CI waste report, item 3)."""

    def text(self) -> str:
        return WORKFLOW.read_text(encoding="utf-8")

    def test_there_is_no_trim_job_and_guards_publishes_the_answer(self) -> None:
        text = self.text()
        self.assertNotIn("\n  trim:\n", text)
        self.assertNotIn("needs.trim.", text)
        self.assertEqual(1, text.count("trim_coverage.py --fewer HEAD^1"))
        self.assertTrue(
            any(line.startswith("      fell: ${{ steps.trim.outputs.fell }}") for line in guards_job_lines_before_steps())
        )

    def test_measure_and_habits_wait_for_guards_on_pull_requests_only(self) -> None:
        text = self.text()
        self.assertIn("    needs: guards\n    if: github.event_name == 'pull_request' && needs.guards.outputs.fell == 'true'", text)
        self.assertIn("    needs: [guards, trim-measure]\n    if: always() && github.event_name == 'pull_request'", text)


def guards_job_lines_before_steps() -> list[str]:
    lines = guards_job()
    return lines[: lines.index("    steps:")]


if __name__ == "__main__":
    unittest.main()
