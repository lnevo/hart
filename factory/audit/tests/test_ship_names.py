# why: the names switch (plan C): make ready, wt, sync-main, wt-rm, wt-submodules, land and land-wait run factory/ship.py

from __future__ import annotations

import contextlib
import importlib.util
import io
import os
import shutil
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path
from unittest import mock

sys.path[:0] = [
    str(p / "tools/hartlib/src") for p in Path(__file__).resolve().parents if (p / "tools/hartlib/src").is_dir()
][:1] or sys.exit(f"no tools/hartlib/src above {__file__}")
import hartlib.root  # noqa: E402

ROOT = hartlib.root.REPO_ROOT
_spec = importlib.util.spec_from_file_location("hart_ship_names_under_test", ROOT / "factory/ship.py")
SHIP = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(SHIP)


def main(*argv: str) -> tuple[int, str]:
    err = io.StringIO()
    with contextlib.redirect_stderr(err):
        return SHIP.main(list(argv)), err.getvalue()


class Refused(unittest.TestCase):
    def test_each_old_ready_variable_gets_one_line_and_exit_2(self) -> None:
        names = ["REMOTE", "BG", "NEW_PR", "ETA", "BRANCH", "TOPIC", "ONEOFF", "BODY"]
        code, err = main("refuse", "ready", *names)
        self.assertEqual(code, 2)
        self.assertEqual([line.split("=")[0] for line in err.splitlines()], [f"make ready: {n}" for n in names])

    def test_wt_rm_refuses_its_two_gone_variables_and_nothing_given_passes(self) -> None:
        self.assertEqual(main("refuse", "wt-rm", "FORCE_LOCK", "SAVE_PATCH")[0], 2)
        self.assertEqual(main("refuse", "wt-rm"), (0, ""))
        self.assertEqual(main("refuse", "ready"), (0, ""))


class Subcommands(unittest.TestCase):
    def test_wt2_still_makes_a_worktree_for_the_deploy_script_that_calls_it(self) -> None:
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        jobs = mock.patch.dict(os.environ, {"HART_JOBS_DIR": tmp.name})
        for name in ("wt", "wt2"):
            with self.subTest(name=name), jobs, mock.patch.object(SHIP, "make_worktree", return_value="/w") as made:
                with contextlib.redirect_stdout(io.StringIO()), mock.patch.object(SHIP.ship_rows, "wt_row"):
                    self.assertEqual(main(name, "topic"), (0, ""))
                made.assert_called_once_with("topic", "claude")


class Isolation(unittest.TestCase):
    def test_a_lane_builders_worktree_branch_is_renamed_like_the_agent_tools(self) -> None:
        for branch in ("worktree-wf_20261224-3", "worktree-agent-aac95c07fa4e590e8"):
            self.assertTrue(SHIP.ISOLATION.fullmatch(branch), branch)
        self.assertIsNone(SHIP.ISOLATION.fullmatch("agent/claude/x"))


class Submodules(unittest.TestCase):
    def test_the_command_links_the_current_worktree_to_the_main_checkout(self) -> None:
        with mock.patch.object(SHIP, "link_and_init") as link, mock.patch.object(SHIP, "git", return_value="/w"):
            self.assertEqual(SHIP.main(["submodules"]), 0)
        self.assertEqual(link.call_args.args[0], Path("/w"))


@unittest.skipUnless(shutil.which("make"), "no make")
class Targets(unittest.TestCase):
    def dry(self, *args: str) -> str:
        return subprocess.run(
            ["make", "-s", "-n", "--no-print-directory", "-C", str(ROOT), "PY=python3", *args],
            capture_output=True,
            text=True,
            check=True,
            timeout=60,
        ).stdout

    def test_the_names_run_ship_py(self) -> None:
        for args, want in (
            (("wt", "TOPIC=x"), "factory/ship.py wt 'x'"),
            (("ready", "TITLE=t"), "factory/ship.py ready --escaped"),
            (("sync-main", "PR=3"), "factory/ship.py sync-main "),
            (("wt-rm", "WT=x"), "factory/ship.py rm 'x'"),
            (("wt-submodules",), "factory/ship.py submodules"),
            (("land", "PR=3"), " -I factory/land/ship.py land --pr '3'"),
            (("land-wait", "PR=3"), "factory/ship.py land-wait --pr '3'"),
        ):
            with self.subTest(args=args):
                self.assertIn(want, self.dry(*args))

    def test_a_gone_ready_variable_is_named_to_the_refusal(self) -> None:
        out = self.dry("ready", "TITLE=t", "BG=1", "ETA=+5m")
        self.assertRegex(out, r"factory/ship\.py refuse ready\s+BG\s+ETA\s*\n")


if __name__ == "__main__":
    unittest.main()
