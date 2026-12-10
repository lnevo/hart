"""factory/ci/github_parity.py, lane P-L43 of wiki/projects/process-reset.md."""

from __future__ import annotations

import importlib.util
import io
import sys
import tempfile
import unittest
from contextlib import redirect_stderr, redirect_stdout
from pathlib import Path
from typing import Any
from unittest import mock

sys.path[:0] = [
    str(p / "tools/hartlib/src") for p in Path(__file__).resolve().parents if (p / "tools/hartlib/src").is_dir()
][:1] or sys.exit(f"no tools/hartlib/src above {__file__}")
from hartlib import root

ROOT = root.REPO_ROOT
spec = importlib.util.spec_from_file_location("hart_github_parity_test", ROOT / "factory/ci/github_parity.py")
assert spec is not None and spec.loader is not None
GP: Any = importlib.util.module_from_spec(spec)
spec.loader.exec_module(GP)

UTC_ONLY = """import time, unittest
class T(unittest.TestCase):
    def test_offset(self):
        self.assertEqual(time.localtime(0).tm_gmtoff, 0)
    def test_other(self):
        self.fail("not selected")
"""


class Scratch(unittest.TestCase):
    def setUp(self) -> None:
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name)

    def write(self, rel: str, text: str = "") -> str:
        (self.root / rel).parent.mkdir(parents=True, exist_ok=True)
        (self.root / rel).write_text(text, encoding="utf-8")
        return rel


class Jobs(Scratch):
    def test_a_changed_test_module_runs_in_local_time_and_in_utc(self) -> None:
        rel = self.write("tools/x/tests/test_a.py")
        self.assertEqual(GP.jobs([rel, "www/a.py"], self.root), [GP.Job(rel, "", ""), GP.Job(rel, "", "UTC")])

    def test_deleted_left_out_and_non_test_files_make_no_run(self) -> None:
        left = self.write("archive/tests/test_old.py")
        paths = [left, "www/tests/test_gone.py", self.write("www/tests/helper.py"), self.write("www/test_top.py")]
        self.assertEqual(GP.jobs(paths, self.root), [])

    def test_python_the_hooks_may_load_or_ruff_toml_adds_the_hooks_py39_test(self) -> None:
        hook = GP.Job("factory/audit/tests/test_check_ruff.py", "test_what_the_hooks_run_or_load", "")
        for path in ("tools/agent/eta.py", ".claude/hooks/x.py", "tools/hartlib/src/hartlib/a.py", "ruff.toml"):
            with self.subTest(path=path):
                self.assertEqual(GP.jobs([path], self.root), [hook])
        for path in ("tools/agent/risky_paths.csv", "www/scripts/a.py", "factory/ci/a.py", "jmri/build/schematic/a.py"):
            with self.subTest(path=path):
                self.assertEqual(GP.jobs([path], self.root), [])


class Runs(Scratch):
    def test_the_utc_run_sets_tz_and_k_selects_one_test(self) -> None:
        rel = self.write("t/tests/test_zone.py", UTC_ONLY)
        ok, out = GP.run_job(GP.Job(rel, "test_offset", "UTC"), self.root, None)
        self.assertTrue(ok, out)
        ok, _ = GP.run_job(GP.Job(rel, "", "UTC"), self.root, None)
        self.assertFalse(ok)

    def test_a_zone_off_utc_fails_the_utc_only_test(self) -> None:
        rel = self.write("t/tests/test_zone.py", UTC_ONLY)
        ok, _ = GP.run_job(GP.Job(rel, "test_offset", "EST5"), self.root, None)
        self.assertFalse(ok)

    def test_the_run_sees_no_variables_of_the_make_that_started_it(self) -> None:
        rel = self.write(
            "t/tests/test_env.py",
            "import os, unittest\nclass T(unittest.TestCase):\n    def test_env(self):\n"
            "        self.assertEqual([k for k in os.environ if k.startswith(('MAKE', 'MFLAGS'))], [])\n"
            "        self.assertEqual([k for k in ('PR', 'ETA', 'TITLE') if k in os.environ], [])\n"
            "        self.assertEqual(os.environ.get('KEEP_ME'), 'yes')\n"
            "        self.assertIn('b', os.environ)\n",
        )
        outer = {
            "MAKEFLAGS": r"s -- TITLE=a\ b=c PR=1770 ETA=+50m",
            "PR": "1770",
            "ETA": "+50m",
            "TITLE": "a b=c",
            "MFLAGS": "-s",
            "MAKELEVEL": "1",
            "KEEP_ME": "yes",
            "b": "kept, b=c sits inside an escaped value",
        }
        with mock.patch.dict(GP.os.environ, outer):
            for zone in GP.ZONES:
                with self.subTest(zone=zone):
                    ok, out = GP.run_job(GP.Job(rel, "", zone), self.root, None)
                    self.assertTrue(ok, out)

    def test_make_with_no_flags_writes_only_the_assignments(self) -> None:
        got = GP.github_env({"MAKEFLAGS": "PR=1770", "PR": "1770", "HOME": "/h"}, "")
        self.assertEqual(got, {"HOME": "/h"})
        got = GP.github_env({"MAKEFLAGS": "-j4 --jobserver-auth=3,4", "HOME": "/h"}, "UTC")
        self.assertEqual(got, {"HOME": "/h", "TZ": "UTC"})

    def test_a_k_name_that_matches_nothing_fails(self) -> None:
        rel = self.write("t/tests/test_zone.py", UTC_ONLY)
        self.assertFalse(GP.run_job(GP.Job(rel, "test_renamed_away", ""), self.root, None)[0])

    def test_the_hooks_py39_test_name_still_matches_a_test(self) -> None:
        ok, out = GP.run_job(GP.Job(*GP.HOOK_TEST), ROOT, None)
        self.assertTrue(ok, out)


class ReadyStep(unittest.TestCase):
    def test_make_ready_runs_this_script_after_the_data_tests_on_every_change(self) -> None:
        ready_spec = importlib.util.spec_from_file_location("hart_ready_parity_test", ROOT / "tools/agent/ready.py")
        assert ready_spec is not None and ready_spec.loader is not None
        ready: Any = importlib.util.module_from_spec(ready_spec)
        sys.modules[ready_spec.name] = ready  # why: ready.py's dataclasses look their module up there
        ready_spec.loader.exec_module(ready)
        step = list(ready.Tools().data_tests)[-1]
        self.assertEqual(step.argv, ("python3", "factory/ci/github_parity.py", "--git"))
        self.assertEqual(step.only_if_changed, "")


class Main(Scratch):
    def main(self, paths: object, run: Any = None) -> tuple[int, str]:
        side = {"side_effect": paths} if isinstance(paths, Exception) else {"return_value": paths}
        out, err = io.StringIO(), io.StringIO()
        with mock.patch.object(GP, "changed_files", **side), redirect_stdout(out), redirect_stderr(err):
            code = GP.main(["--git"], root=self.root, run=run or (lambda job, root, main: (True, "")))
        return code, out.getvalue() + err.getvalue()

    def test_nothing_to_run_is_one_line_and_exit_0(self) -> None:
        code, out = self.main(["www/a.css"])
        self.assertEqual((code, out.count("\n")), (0, 1))

    def test_git_unable_to_say_is_exit_2(self) -> None:
        self.assertEqual(self.main(GP.ChangedFilesError("no base"))[0], 2)

    def test_a_failed_run_names_it_and_exits_1(self) -> None:
        rel = self.write("t/tests/test_a.py")
        code, out = self.main([rel], run=lambda job, root, main: (job.tz != "UTC", "boom"))
        self.assertEqual(code, 1)
        self.assertIn(f"FAILED {rel} (TZ=UTC)", out)
        self.assertIn(f"ok {rel} (local time)", out)
        self.assertIn("1 of 2 failed", out)


if __name__ == "__main__":
    unittest.main()
