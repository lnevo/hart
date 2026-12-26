from __future__ import annotations

import argparse
import contextlib
import importlib.util
import io
import os
import subprocess
import tempfile
import unittest
import unittest.mock
from pathlib import Path

ROOT = Path(__file__).resolve().parents[3]
_spec = importlib.util.spec_from_file_location("hart_ship_tests_under_test", ROOT / "factory/ship.py")
SHIP = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(SHIP)
T = SHIP.ship_tests
CSV = "folder,job\npkg/tests,unit-pkg\nwhole/tests,unit-whole\n"
CHECK = """#!/bin/sh
printf '%s' "$CHECK_ONLY" > only.txt
[ -z "$NO_JOB" ] || { echo "--- no job to run: CHECK_ONLY=$CHECK_ONLY matches none"; echo FAILED; exit 1; }
[ -z "$HANG" ] || { trap 'echo stopped > stopped.txt; exit 143' TERM; while :; do sleep 0.1; done; }
[ -z "$FAIL_JOB" ] || { echo "--- $FAIL_JOB FAILED (1s)"; exit 1; }
echo ALL PASSED
"""
CAPACITY = """import os, subprocess, sys, time
print("capacity: all 1 heavy slot(s) taken; waiting (0 s)", flush=True)
while os.environ.get("NO_SLOT"):
    time.sleep(0.1)
raise SystemExit(subprocess.run(sys.argv[3:]).returncode)
"""


def git(cwd: Path, *args: str) -> str:
    return subprocess.run(["git", *args], cwd=cwd, capture_output=True, text=True, check=True).stdout.strip()


class PickCase(unittest.TestCase):
    def setUp(self) -> None:
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.repo = Path(tmp.name).resolve()
        git(self.repo, "init", "-q", "-b", "main")
        git(self.repo, "config", "user.email", "t@example.com")
        git(self.repo, "config", "user.name", "t")
        self.write("factory/ci/unit_folders.csv", CSV)
        self.write("factory/check.sh", CHECK)
        (self.repo / "factory/check.sh").chmod(0o755)
        self.write("factory/agent/capacity.py", CAPACITY)
        self.write("pkg/mover.py", "x = 1\n")
        self.write("pkg/tests/test_mover.py", "import mover\n")
        self.write("pkg/eta.py", "x = 1\n")
        self.write("pkg/gone.py", "x = 1\n")
        self.write("pkg/old_name.py", "x = 1\n")
        self.write("a/util.py", "x = 1\n")
        self.write("b/util.py", "x = 1\n")
        self.write("pkg/tests/test_eta.py", "import eta\n")
        self.write("pkg/tests/test_beta.py", "beta = 'betamax'\n")
        self.write("pkg/tests/test_gone.py", "PATH = 'pkg/gone.py'\n")
        self.write("pkg/tests/test_old.py", "NAME = 'old_name.py'\n")
        self.write("pkg/tests/test_util_base.py", "NAME = 'util.py'\n")
        self.write("pkg/tests/test_util_path.py", "NAME = 'a/util.py'\n")
        self.write("pkg/tests/test_dead.py", "NAME = 'pkg/eta.py'\n")
        self.write("whole/tests/test_own.py", "x = 1\n")
        git(self.repo, "add", "-A")
        git(self.repo, "commit", "-qm", "base")
        self.base = git(self.repo, "rev-parse", "HEAD")

    def write(self, name: str, text: str) -> None:
        (self.repo / name).parent.mkdir(parents=True, exist_ok=True)
        (self.repo / name).write_text(text)

    def commit(self) -> None:
        git(self.repo, "add", "-A")
        git(self.repo, "commit", "-qm", "change")

    def picked(self) -> list[str]:
        return T.pick(self.repo, self.base)[0]

    def test_a_test_that_names_a_changed_file_by_its_stem_is_picked_and_a_longer_word_is_not(self) -> None:
        self.write("pkg/eta.py", "x = 2\n")
        self.commit()
        self.assertIn("pkg/tests/test_eta.py", self.picked())
        self.assertNotIn("pkg/tests/test_beta.py", self.picked())

    def test_a_test_that_names_a_deleted_file_is_picked(self) -> None:
        git(self.repo, "rm", "-q", "pkg/gone.py")
        self.commit()
        self.assertEqual(["pkg/tests/test_gone.py"], self.picked())

    def test_a_renamed_files_old_name_picks(self) -> None:
        git(self.repo, "mv", "pkg/old_name.py", "pkg/new_name.py")
        self.commit()
        self.assertEqual(["pkg/tests/test_old.py"], self.picked())

    def test_a_file_moved_to_another_folder_keeps_its_stem_match(self) -> None:
        (self.repo / "other").mkdir()
        git(self.repo, "mv", "pkg/mover.py", "other/mover.py")
        self.commit()
        self.assertEqual(["pkg/tests/test_mover.py"], self.picked())

    def test_a_touched_test_file_is_picked(self) -> None:
        self.write("whole/tests/test_own.py", "x = 2\n")
        self.commit()
        self.assertEqual(["whole/tests/test_own.py"], self.picked())

    def test_a_deleted_test_file_is_not_run(self) -> None:
        git(self.repo, "rm", "-q", "pkg/tests/test_dead.py")
        self.commit()
        self.assertEqual([], self.picked())

    def test_a_basename_two_files_share_matches_by_path_only(self) -> None:
        self.write("a/util.py", "x = 2\n")
        self.commit()
        self.assertEqual(["pkg/tests/test_util_path.py"], self.picked())

    def test_nothing_picked_passes_with_one_line(self) -> None:
        self.write("notes.txt", "hello\n")
        self.commit()
        out = io.StringIO()
        with contextlib.redirect_stdout(out):
            T.run_tests(self.repo, self.base)
        self.assertEqual(["named tests: no test file names any of the 1 changed file(s)"], out.getvalue().splitlines())
        self.assertFalse((self.repo / "only.txt").exists())

    def test_the_picked_files_run_as_check_sh_jobs(self) -> None:
        self.write("pkg/eta.py", "x = 2\n")
        self.write("whole/tests/test_own.py", "x = 2\n")
        self.commit()
        with contextlib.redirect_stdout(io.StringIO()) as out:
            T.run_tests(self.repo, self.base)
        self.assertRegex(out.getvalue(), r"named tests: 3 test file\(s\) name 2 changed file\(s\); \d+ s")
        only = (self.repo / "only.txt").read_text()
        for job, hit in [
            ("unit-pkg test_eta", True),
            ("unit-pkg test_dead", True),
            ("unit-pkg test_eta.EtaTests", True),
            ("unit-pkg layout-editor (test_x test_eta)", True),
            ("unit-pkg test_beta", False),
            ("unit-whole", True),
            ("unit-whole test_own", True),
            ("unit-pkg", True),
            ("unit-whole skipped (no ops/hart-ops/.venv)", True),
            ("unit-whole skipped", False),
            ("unit-other test_eta", False),
        ]:
            self.assertEqual(
                hit, subprocess.run(["bash", "-c", '[[ "$1" =~ $2 ]]', "_", job, only]).returncode == 0, job
            )

    @staticmethod
    def matches(regex: str, job: str) -> bool:
        return subprocess.run(["bash", "-c", '[[ "$1" =~ $2 ]]', "_", job, regex]).returncode == 0

    def test_a_picked_tiny_file_runs_in_its_folders_tiny_job_alone_and_beside_a_solo_file(self) -> None:
        folders = {"pkg/tests": "unit-pkg"}
        solo = frozenset({"unit-pkg test_eta"})
        alone, _ = T.only(["pkg/tests/test_mover.py"], folders, solo)
        self.assertTrue(self.matches(alone, "unit-pkg tiny"))
        self.assertFalse(self.matches(alone, "unit-pkg test_eta"))
        beside, _ = T.only(["pkg/tests/test_eta.py", "pkg/tests/test_mover.py"], folders, solo)
        for job in ("unit-pkg tiny", "unit-pkg test_eta", "unit-pkg test_mover", "unit-pkg skipped (no venv)"):
            self.assertTrue(self.matches(beside, job), job)

    def test_a_picked_solo_file_does_not_run_the_tiny_job(self) -> None:
        only, _ = T.only(["pkg/tests/test_eta.py"], {"pkg/tests": "unit-pkg"}, frozenset({"unit-pkg test_eta"}))
        self.assertTrue(self.matches(only, "unit-pkg test_eta"))
        self.assertFalse(self.matches(only, "unit-pkg tiny"))

    def test_the_solo_list_of_the_checkout_decides_which_picked_file_is_tiny(self) -> None:
        self.write("factory/ci/unit_solo.txt", "# a comment\nunit-pkg test_eta\n")
        self.assertEqual(frozenset({"unit-pkg test_eta"}), T.solo_jobs(self.repo))
        self.write("pkg/mover.py", "x = 2\n")
        self.commit()
        with contextlib.redirect_stdout(io.StringIO()):
            T.run_tests(self.repo, self.base)
        self.assertTrue(self.matches((self.repo / "only.txt").read_text(), "unit-pkg tiny"))

    def run_eta(self, **env: str) -> str:
        self.write("pkg/eta.py", "x = 2\n")
        self.commit()
        with unittest.mock.patch.dict(os.environ, env), contextlib.redirect_stdout(io.StringIO()) as out:
            T.run_tests(self.repo, self.base)
        return out.getvalue()

    def test_a_regex_that_matches_no_job_is_a_ship_error(self) -> None:
        with self.assertRaisesRegex(T.ShipError, "(?s)named tests failed, so nothing was pushed.*no job to run"):
            self.run_eta(NO_JOB="1")

    def test_the_wait_for_the_heavy_slot_prints_a_line(self) -> None:
        self.assertIn("named tests: capacity: all 1 heavy slot(s) taken; waiting (0 s)", self.run_eta())

    def test_no_heavy_slot_in_time_is_a_ship_error_not_a_pass(self) -> None:
        with (
            unittest.mock.patch.object(T, "TIMEOUT", 1),
            self.assertRaisesRegex(T.ShipError, "no heavy slot within 1 s, so nothing was pushed"),
        ):
            self.run_eta(NO_SLOT="1")
        self.assertFalse((self.repo / "only.txt").exists())

    def test_a_timeout_stops_check_sh_with_term_and_raises(self) -> None:
        with (
            unittest.mock.patch.object(T, "TIMEOUT", 2),
            self.assertRaisesRegex(T.ShipError, "(?s)nothing was pushed.*check.sh did not finish in 2 s"),
        ):
            self.run_eta(HANG="1")
        self.assertEqual("stopped\n", (self.repo / "stopped.txt").read_text())

    def test_a_failing_picked_test_raises_with_its_name_and_the_replay(self) -> None:
        self.write("pkg/eta.py", "x = 2\n")
        self.commit()
        with (
            unittest.mock.patch.dict(os.environ, {"FAIL_JOB": "unit-pkg test_eta"}),
            contextlib.redirect_stdout(io.StringIO()),
            self.assertRaisesRegex(
                T.ShipError, r"nothing was pushed; failed: unit-pkg test_eta\nreplay: CHECK_GUARDS="
            ),
        ):
            T.run_tests(self.repo, self.base)


class ReadyOrderCase(unittest.TestCase):
    def test_a_named_tests_failure_stops_ready_before_the_gate_and_the_push(self) -> None:
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        env = {"HART_STEP_TIMINGS_LOG": str(Path(tmp.name) / "t.tsv"), "HART_EVENTS_DIR": "off"}
        start = SHIP.Start("agent/claude/x", {}, unittest.mock.Mock(), "msg", [])
        mock = unittest.mock.patch.object
        with (
            unittest.mock.patch.dict(os.environ, env),
            mock(SHIP, "begin", return_value=start),
            mock(SHIP, "change_files", return_value=[]),
            mock(SHIP, "stage"),
            mock(SHIP, "merge_up"),
            mock(SHIP, "git", return_value="base"),
            mock(SHIP, "paths", return_value=["pkg/eta.py"]),
            mock(SHIP, "checks"),
            mock(T, "run_tests", side_effect=SHIP.ShipError("named tests failed")),
            mock(SHIP, "gate") as gate,
            mock(SHIP, "push") as push,
            self.assertRaisesRegex(SHIP.ShipError, "named tests failed"),
        ):
            SHIP.ship_steps(Path(tmp.name), argparse.Namespace(body_file=""))
        gate.assert_not_called()
        push.assert_not_called()


if __name__ == "__main__":
    unittest.main()
