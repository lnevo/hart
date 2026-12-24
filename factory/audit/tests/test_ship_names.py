# why: the names switch (plan C): make ready, wt, sync-main, wt-rm and wt-submodules run factory/ship.py; make land is retired

from __future__ import annotations

import contextlib
import importlib.util
import io
import shutil
import subprocess
import sys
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


class Retired(unittest.TestCase):
    def test_each_retired_target_names_what_to_use_and_exits_2(self) -> None:
        for target, words in (
            ("land", "make highball PR=N"),
            ("land-wait", "make highball-wait PR=N"),
            ("ready-wait", "BG=1 is gone"),
            ("dependabot-batch", "auto-merge in check.yml"),
        ):
            with self.subTest(target=target):
                code, err = main("retired", target)
                self.assertEqual(code, 2)
                self.assertIn(f"make {target}: ", err)
                self.assertIn(words, err)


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
            (("wt", "TOPIC=x"), "factory/ship.py wt2 'x'"),
            (("ready", "TITLE=t"), "factory/ship.py ready2 --escaped"),
            (("sync-main", "PR=3"), "factory/ship.py sync-main2"),
            (("wt-rm", "WT=x"), "factory/ship.py rm 'x'"),
            (("wt-submodules",), "factory/ship.py submodules"),
        ):
            with self.subTest(args=args):
                self.assertIn(want, self.dry(*args))

    def test_the_two_suffixed_names_stay_as_aliases(self) -> None:
        for alias, name, args in (
            ("wt2", "wt", ("TOPIC=x",)),
            ("ready2", "ready", ("TITLE=t",)),
            ("sync-main2", "sync-main", ()),
            ("wt-rm2", "wt-rm", ("WT=x",)),
        ):
            with self.subTest(alias=alias):
                self.assertEqual(self.dry(alias, *args), self.dry(name, *args))

    def test_the_retired_targets_run_the_pointer(self) -> None:
        for target in ("land", "land-wait", "ready-wait", "dependabot-batch"):
            with self.subTest(target=target):
                done = subprocess.run(
                    ["make", "-s", "-C", str(ROOT), target, "PR=1"], capture_output=True, text=True, timeout=60
                )
                self.assertEqual(done.returncode, 2)
                self.assertIn(f"make {target}: ", done.stderr)

    def test_a_gone_ready_variable_is_named_to_the_refusal(self) -> None:
        out = self.dry("ready", "TITLE=t", "BG=1", "ETA=+5m")
        self.assertRegex(out, r"factory/ship\.py refuse ready\s+BG\s+ETA\s*\n")


if __name__ == "__main__":
    unittest.main()
