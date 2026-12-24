# why: the plan checks of factory/ship_plan.py (make ready2); commands are faked, no plan file is read

from __future__ import annotations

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
import ship_plan as P  # noqa: E402
from ship_base import ShipError  # noqa: E402


class ShipPlanCase(unittest.TestCase):
    def check(self, command: str) -> None:
        step = [("job", [sys.executable, "-c", command], P.SKIPPED_JOB)]
        with unittest.mock.patch.object(P, "steps", return_value=step), unittest.mock.patch.object(P, "say"):
            P.plan_checks(Path(tempfile.gettempdir()), lambda: None)

    def test_failing_job_refuses(self) -> None:
        with self.assertRaisesRegex(ShipError, "1 of 1 failed.*no PR opens"):
            self.check("raise SystemExit(3)")

    def test_skipped_job_refuses(self) -> None:
        with self.assertRaisesRegex(ShipError, "skipped a check"):
            self.check("print('SKIPPED: no plan file')")

    def test_a_plan_job_missing_from_check_sh_refuses(self) -> None:
        lines = "levels-page python3 jmri/build/anyrail/levels_page.py\n"
        with unittest.mock.patch.object(P, "run", return_value=lines):
            with self.assertRaisesRegex(ShipError, "check.sh has no job panels-plan-lengths"):
                P.steps(Path("."))

    def test_the_plan_jobs_are_changed_kinds_plan_readers(self) -> None:
        self.assertEqual(sorted(changed_kind.PLAN_READERS), sorted(P.JOBS))

    def test_pass_returns(self) -> None:
        self.assertIsNone(self.check("print('ok')"))

    def test_bash_and_python3_only(self) -> None:
        self.assertEqual([sys.executable, "x.py"], P.job_argv("j", ["python3", "x.py"]))
        self.assertEqual(["env", "A=1", sys.executable, "x"], P.job_argv("j", ["env", "A=1", "python3", "x"]))
        self.assertEqual(["bash", "x.sh"], P.job_argv("j", ["bash", "x.sh"]))
        with self.assertRaisesRegex(ShipError, "not python3"):
            P.job_argv("j", ["perl", "x"])


if __name__ == "__main__":
    unittest.main()
