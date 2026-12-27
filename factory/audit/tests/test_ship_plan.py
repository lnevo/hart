# why: the plan checks of factory/ship_plan.py (make ready); commands are faked, no plan file is read

from __future__ import annotations

import subprocess
import sys
import tempfile
import unittest
import unittest.mock
from pathlib import Path

ROOT = Path(__file__).resolve().parents[3]
sys.path[:0] = [
    str(ROOT / "tools/hartlib/src"),
    str(ROOT / "factory/pipeline"),
    str(ROOT / "factory"),
    str(ROOT / "factory/ci"),
]
import changed_kind  # noqa: E402
import ship_base  # noqa: E402
import ship_plan as P  # noqa: E402
from ship_base import ShipError  # noqa: E402


class ShipPlanCase(unittest.TestCase):
    def setUp(self) -> None:
        patch = unittest.mock.patch.dict("os.environ", {"HART_STEP_TIMINGS_LOG": ""})
        patch.start()
        self.addCleanup(patch.stop)

    def check(self, command: str) -> None:
        step = [("job", [sys.executable, "-c", command], P.SKIPPED_JOB)]
        with unittest.mock.patch.object(P, "steps", return_value=step), unittest.mock.patch.object(P, "say"):
            P.plan_checks(Path(tempfile.gettempdir()), lambda: None)

    def test_failing_job_refuses(self) -> None:
        with self.assertRaisesRegex(ShipError, "1 of 1 failed.*no PR opens"):
            self.check("raise SystemExit(3)")

    def test_skipped_job_refuses(self) -> None:
        with self.assertRaisesRegex(ShipError, "skipped a check"):
            self.check("print('SKIPPED: no plan file'); print('x' * 5000)")

    def test_a_plan_job_missing_from_check_sh_refuses(self) -> None:
        lines = "levels-page python3 jmri/build/anyrail/levels_page.py\n"
        with unittest.mock.patch.object(P, "run", return_value=lines):
            with self.assertRaisesRegex(ShipError, "check.sh has no job panels-plan-lengths"):
                P.steps(Path("."))

    def test_the_plan_jobs_are_changed_kinds_plan_readers(self) -> None:
        self.assertEqual(sorted(changed_kind.PLAN_READERS), sorted(P.JOBS))

    def test_the_plan_tests_are_the_files_that_skip_without_the_plan(self) -> None:
        tracked = subprocess.run(
            ["git", "ls-files", "-z", "--", "*test_*.py"], cwd=ROOT, capture_output=True, text=True, check=True
        ).stdout.split("\0")
        found = [f for f in tracked if f and P.PLAN_SKIP.search((ROOT / f).read_text(encoding="utf-8"))]
        self.assertEqual(sorted(changed_kind.PLAN_TESTS), sorted(found))

    def test_pass_returns(self) -> None:
        self.assertIsNone(self.check("print('ok')"))

    def test_bash_and_python3_only(self) -> None:
        self.assertEqual([sys.executable, "x.py"], P.job_argv("j", ["python3", "x.py"]))
        self.assertEqual(["env", "A=1", sys.executable, "x"], P.job_argv("j", ["env", "A=1", "python3", "x"]))
        self.assertEqual(["bash", "x.sh"], P.job_argv("j", ["bash", "x.sh"]))
        with self.assertRaisesRegex(ShipError, "not python3"):
            P.job_argv("j", ["perl", "x"])

    def test_makes_variables_reach_neither_a_plan_step_nor_a_run_step(self) -> None:
        sample = {"PR": "9", "MAKEFLAGS": "-j", "AGENT": "a", "MSG_FILE": "m", "HOME": "/h", "KEEP": "k"}
        show = "import os; print(os.environ.get('PR'), os.environ.get('MAKEFLAGS'), os.environ.get('KEEP'))"
        with unittest.mock.patch.dict("os.environ", sample, clear=True):
            self.assertEqual(P.clean_env(X="1"), {"HOME": "/h", "KEEP": "k", "X": "1"})
            self.assertEqual(P.clean_env(KEEP="x"), {"HOME": "/h", "KEEP": "x"})
            self.assertEqual(ship_base.run(Path.cwd(), sys.executable, "-c", show), "None None k")
            given = {"PR": "3", "KEEP": "g"}
            self.assertEqual(ship_base.run(Path.cwd(), sys.executable, "-c", show, env=given), "3 None g")


if __name__ == "__main__":
    unittest.main()
