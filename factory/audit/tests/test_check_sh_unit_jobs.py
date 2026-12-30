"""factory/check.sh's unit jobs: one per test file, and a plan and a seed reach them."""

from __future__ import annotations

import re
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path
from typing import Any, ClassVar

sys.path[:0] = [
    str(p / "tools/hartlib/src") for p in Path(__file__).resolve().parents if (p / "tools/hartlib/src").is_dir()
][:1] or sys.exit(f"no tools/hartlib/src above {__file__}")
import hartlib.root  # noqa: E402

ROOT = hartlib.root.REPO_ROOT

# their folder is on sys.path under discover
from test_pipeline_manifest import OWN, STATIC, STATIC_ONLY, scratch_check_sh  # noqa: E402


class CheckShUnitJobs(unittest.TestCase):
    """check.sh in a scratch repo (test_pipeline_manifest.scratch_check_sh)."""

    tmp: ClassVar[tempfile.TemporaryDirectory[str]]
    s: ClassVar[Any]  # test_check_docs_only.Scratch

    @classmethod
    def setUpClass(cls) -> None:
        cls.tmp = tempfile.TemporaryDirectory()
        cls.s = scratch_check_sh(Path(cls.tmp.name))

    @classmethod
    def tearDownClass(cls) -> None:
        cls.tmp.cleanup()

    def run_check(self, **env: str) -> subprocess.CompletedProcess:
        base = {"STUB_PIN": "", "STUB_STATIC": STATIC, "STUB_OWN": OWN, "FULL": "1", "CHECK_ONLY": STATIC_ONLY}
        return self.s.check_sh(**{**base, "PORTAL_CHECK": "1", **env})

    def portal_tests(self, *names: str) -> Path:
        """Portal test files that each add their module name to the returned file when they run."""
        ran = self.s.repo / "ran.txt"
        ran.write_text("", encoding="utf-8")
        for name in names:
            test = (
                "import unittest\nclass T(unittest.TestCase):\n    def test_x(self):\n"
                f"        open({str(ran)!r}, 'a').write('{name}\\n')\n"
            )
            self.s.write(f"www/scripts/tests/{name}.py", test)
            self.addCleanup((self.s.repo / f"www/scripts/tests/{name}.py").unlink)
        return ran

    @staticmethod
    def portal_jobs(done: subprocess.CompletedProcess) -> list[str]:
        return sorted(re.findall(r"(?m)^--- (unit-portal [^\n]*?) \(\d+s\)$", done.stdout))

    def test_each_portal_file_is_a_job(self) -> None:
        ran = self.portal_tests("test_a", "test_b")
        done = self.run_check(CHECK_ONLY="^unit-portal ")
        self.assertEqual(0, done.returncode, done.stdout + done.stderr)
        self.assertEqual(["unit-portal test_a", "unit-portal test_b"], self.portal_jobs(done))
        self.assertEqual(["test_a", "test_b"], sorted(ran.read_text(encoding="utf-8").split()))

    def test_a_plan_runs_exactly_the_jobs_it_names_and_no_path_skips_a_kind(self) -> None:
        ran = self.portal_tests("test_a", "test_b", "test_slow")
        only = "^(unit-portal test_a|unit-portal test_slow)$"
        done = self.run_check(CHECK_ONLY="", CHECK_PLAN_ONLY=only)
        self.assertEqual(0, done.returncode, done.stdout + done.stderr)
        self.assertEqual(["unit-portal test_a", "unit-portal test_slow"], self.portal_jobs(done))
        self.assertEqual(["test_a", "test_slow"], sorted(ran.read_text(encoding="utf-8").split()))
        ran.write_text("", encoding="utf-8")
        only_slow = self.run_check(CHECK_ONLY="", CHECK_PLAN_ONLY="^unit-portal test_slow$")
        self.assertEqual(["unit-portal test_slow"], self.portal_jobs(only_slow))
        self.assertEqual(["test_slow"], ran.read_text(encoding="utf-8").split())
        self.assertNotIn("path gate", only_slow.stdout)

    def test_check_plan_only_is_check_only_and_check_only_wins(self) -> None:
        self.portal_tests("test_a", "test_slow")
        plan = self.run_check(CHECK_PLAN_ONLY="^unit-portal test_a$", CHECK_ONLY="^unit-portal test_slow$")
        self.assertEqual(["unit-portal test_slow"], self.portal_jobs(plan))
        none = self.run_check(CHECK_ONLY="", CHECK_PLAN_ONLY="^unit-portal test_a$")
        self.assertEqual(["unit-portal test_a"], self.portal_jobs(none))

    def test_a_job_never_sees_the_plan_variables(self) -> None:
        self.s.write("tools/e.py", "import os\nprint('sees', [k for k in os.environ if k.startswith('CHECK_P')])\n")
        envy = self.run_check(CHECK_ONLY="", CHECK_PLAN_ONLY="^envy$", STUB_STATIC=STATIC + "envy python3 tools/e.py\n")
        self.assertIn("sees []\n", envy.stdout)

    def test_a_seed_runs_each_unit_job_in_its_order_and_a_failure_names_the_replay(self) -> None:
        bad = "import unittest\nclass T(unittest.TestCase):\n    def test_x(self):\n        self.fail('order')\n"
        self.s.write("www/scripts/tests/test_order_bad.py", bad)
        self.addCleanup((self.s.repo / "www/scripts/tests/test_order_bad.py").unlink)
        only = "^unit-portal test_order_bad$"
        done = self.run_check(CHECK_ONLY=only, CHECK_TEST_SEED="7")
        self.assertEqual(1, done.returncode, done.stdout + done.stderr)
        self.assertIn("unit order: seed 7; replay: python3 factory/ci/unit_order.py --seed 7 discover", done.stdout)
        self.assertIn("test_order_bad.T.test_x", done.stdout, "a failure names its test file")
        plain = self.run_check(CHECK_ONLY=only, CHECK_TEST_SEED="x7")
        self.assertIn("CHECK_TEST_SEED=x7 is not a number", plain.stdout)
        self.assertNotIn("unit order:", plain.stdout)


if __name__ == "__main__":
    unittest.main()
