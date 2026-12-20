"""factory/ci/github_parity.py, lane P-L43 of wiki/projects/process-reset.md."""

from __future__ import annotations

import importlib.util
import io
import re
import subprocess
import sys
import tempfile
import time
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

    def test_a_file_with_no_time_logic_runs_once(self) -> None:
        rel = self.write(GP.ONE_ZONE[0])
        self.assertEqual([j for j in GP.jobs([rel], self.root) if j.test == rel], [GP.Job(rel, "", "")])

    def test_one_zone_files_hold_no_time_logic(self) -> None:
        for rel in GP.ONE_ZONE:
            text = (GP.ROOT / rel).read_text(encoding="utf-8")
            self.assertIsNone(re.search(r"\b(datetime|time\.|TZ|tzinfo|localtime)\b", text), rel)

    def test_deleted_left_out_and_non_test_files_make_no_run(self) -> None:
        left = self.write("archive/tests/test_old.py")
        paths = [left, "www/tests/test_gone.py", self.write("www/tests/helper.py"), self.write("www/test_top.py")]
        self.assertEqual(GP.jobs(paths, self.root), [])

    def test_python_the_hooks_may_load_or_ruff_toml_adds_the_hooks_py39_test(self) -> None:
        hook = GP.Job("factory/audit/tests/test_check_ruff.py", "test_what_the_hooks_run_or_load", "")
        for path in ("factory/agent/eta.py", ".claude/hooks/x.py", "tools/hartlib/src/hartlib/a.py", "ruff.toml"):
            with self.subTest(path=path):
                self.assertEqual(GP.jobs([path], self.root), [hook])
        for path in (
            "factory/agent/risky_paths.csv",
            "www/scripts/a.py",
            "factory/ci/a.py",
            "jmri/build/schematic/a.py",
        ):
            with self.subTest(path=path):
                self.assertEqual(GP.jobs([path], self.root), [])


class Moves(Scratch):
    def git(self, *args: str) -> str:
        who = ["-c", "user.name=t", "-c", "user.email=t@example.invalid"]
        done = subprocess.run(["git", *who, *args], cwd=self.root, check=True, capture_output=True, text=True)
        return done.stdout

    def test_renames_reads_the_moves_against_the_merge_base_and_counts_a_staged_one(self) -> None:
        self.git("init", "-q", "-b", "main")
        self.write("tools/wiring/a.py", "A = 1\n" * 20)
        self.write("tools/wiring/b.py", "B = 2\n" * 20)
        self.write("notes.txt", "one\n")
        self.git("add", "-A")
        self.git("commit", "-q", "-m", "base")
        base = self.git("rev-parse", "HEAD").strip()
        self.git("checkout", "-q", "-b", "topic")
        (self.root / "docs/wiring/scripts").mkdir(parents=True)
        self.git("mv", "tools/wiring/a.py", "docs/wiring/scripts/a.py")
        self.write("notes.txt", "two\n")
        self.git("commit", "-q", "-am", "move a")
        self.git("mv", "tools/wiring/b.py", "docs/wiring/scripts/b.py")
        moves, merge_base = GP.renames(self.root, "main")
        self.assertEqual(merge_base, base)
        self.assertEqual(
            sorted(moves),
            [("tools/wiring/a.py", "docs/wiring/scripts/a.py"), ("tools/wiring/b.py", "docs/wiring/scripts/b.py")],
        )

    def test_a_move_that_rewrote_the_file_counts_by_its_old_path(self) -> None:
        self.git("init", "-q", "-b", "main")
        self.write("tools/wiring/small.py", "a = 1\nb = 2\nc = 3\nd = 4\n")
        self.git("add", "-A")
        self.git("commit", "-q", "-m", "base")
        self.git("checkout", "-q", "-b", "topic")
        (self.root / "tools/wiring/small.py").unlink()
        self.write("docs/wiring/scripts/small.py", "a = 1\nx = 7\ny = 8\nz = 9\n")
        self.git("add", "-A")
        self.git("commit", "-q", "-m", "move and rewrite")
        moves, _ = GP.renames(self.root, "main")
        self.assertEqual(moves, [("tools/wiring/small.py", "")])
        names = GP.moved_names(moves, ["docs/wiring/scripts/small.py"], ["tools/wiring/small.py"])
        self.assertEqual(names, {"tools/wiring/small.py", "tools/wiring"})

    def test_no_merge_base_is_a_changed_files_error(self) -> None:
        self.git("init", "-q", "-b", "main")
        with self.assertRaises(GP.ChangedFilesError):
            GP.renames(self.root, "main")

    def test_names_are_both_paths_and_the_folders_the_move_emptied_or_made(self) -> None:
        moves = [("tools/wiring/a.py", "docs/wiring/scripts/a.py"), ("tools/ops/c.py", "tools/ops/sub/c.py")]
        now = ["docs/wiring/scripts/a.py", "docs/wiring/x.md", "tools/ops/sub/c.py", "tools/ops/d.py"]
        before = ["tools/wiring/a.py", "docs/wiring/x.md", "tools/ops/c.py", "tools/ops/d.py"]
        self.assertEqual(
            GP.moved_names(moves, now, before),
            {
                "tools/wiring/a.py",
                "docs/wiring/scripts/a.py",
                "tools/wiring",
                "docs/wiring/scripts",
                "tools/ops/c.py",
                "tools/ops/sub/c.py",
                "tools/ops/sub",
            },
        )

    def test_a_test_naming_a_moved_path_or_folder_runs_and_one_naming_a_longer_name_does_not(self) -> None:
        always = [self.write(t) for t in GP.MOVE_ALWAYS]
        named = {
            "a/tests/test_folder.py": 'ROOT / "tools/wiring/head_plan.py"',
            "a/tests/test_bare.py": "hartlib.root.use('tools/wiring')",
            "a/tests/test_longer.py": '"tools/wiring_old/x.py" "xtools/wiring" "tools/wiring.bak"',
            "a/tests/test_other.py": '"tools/ops/x.py"',
        }
        for rel, text in named.items():
            self.write(rel, text)
        got = GP.move_tests({"tools/wiring", "tools/wiring/a.py"}, self.root, [*named, *always])
        self.assertEqual(got, [*GP.MOVE_ALWAYS, "a/tests/test_folder.py", "a/tests/test_bare.py"])
        self.assertEqual(GP.move_tests(set(), self.root, list(named)), [])

    def test_a_name_matches_whole_path_parts_anywhere_in_a_token(self) -> None:
        finder = GP.Finder.of({"tools/wiring", "a b/c.py"})
        for text in ("x/tools/wiring/y.py", "'tools/wiring/'", "(tools/wiring)", 'open("a b/c.py")'):
            with self.subTest(text=text):
                self.assertTrue(finder.search(text))
        for text in ("tools/wiringx", "tools.wiring", "my-tools/wiring", "tools / wiring", "xa b/c.py"):
            with self.subTest(text=text):
                self.assertFalse(finder.search(text))

    def test_a_thousand_moves_scan_the_repo_tests_in_seconds(self) -> None:
        moves = [(f"tools/m{i}/f{i}.py", f"docs/m{i}/sub/f{i}.py") for i in range(1000)]
        names = GP.moved_names(moves, [], [])
        tests = [str(p.relative_to(ROOT)) for p in (ROOT / "factory/ci/tests").glob("test_*.py")]
        texts = {t: (ROOT / t).read_text("utf-8") * 20 for t in tests}
        start = time.monotonic()
        GP.move_tests(names, ROOT, tests, read=lambda p: texts[str(p.relative_to(ROOT))])
        self.assertLess(time.monotonic() - start, 5)

    def test_the_always_run_tests_are_in_the_repo(self) -> None:
        self.assertEqual([t for t in GP.MOVE_ALWAYS if not (ROOT / t).is_file()], [])

    def test_a_moved_files_tests_run_once_in_local_time(self) -> None:
        rel = self.write("tools/x/tests/test_a.py")
        other = self.write("tools/x/tests/test_b.py")
        got = GP.jobs([rel], self.root, [rel, other])
        self.assertEqual(got, [GP.Job(rel, "", ""), GP.Job(rel, "", "UTC"), GP.Job(other)])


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
        # why: unit_env's defaults (HART_EVENTS_DIR=off, #2637) and its forced HART_WIN_SSH (#2870) are part of the job's environment, like on GitHub
        got = GP.github_env({"MAKEFLAGS": "PR=1770", "PR": "1770", "HOME": "/h"}, "")
        self.assertEqual(got, {"HOME": "/h", "HART_EVENTS_DIR": "off", "HART_WIN_SSH": "unit@x.invalid"})
        got = GP.github_env({"MAKEFLAGS": "-j4 --jobserver-auth=3,4", "HOME": "/h"}, "UTC")
        self.assertEqual(got, {"HOME": "/h", "HART_EVENTS_DIR": "off", "HART_WIN_SSH": "unit@x.invalid", "TZ": "UTC"})

    def test_a_k_name_that_matches_nothing_fails(self) -> None:
        rel = self.write("t/tests/test_zone.py", UTC_ONLY)
        self.assertFalse(GP.run_job(GP.Job(rel, "test_renamed_away", ""), self.root, None)[0])

    def test_the_hooks_py39_test_name_still_matches_a_test(self) -> None:
        ok, out = GP.run_job(GP.Job(*GP.HOOK_TEST), ROOT, None)
        self.assertTrue(ok, out)


class ReadyStep(unittest.TestCase):
    def test_make_ready_runs_this_script_after_the_data_tests_on_every_change(self) -> None:
        ready_spec = importlib.util.spec_from_file_location("hart_ready_parity_test", ROOT / "factory/agent/ready.py")
        assert ready_spec is not None and ready_spec.loader is not None
        ready: Any = importlib.util.module_from_spec(ready_spec)
        sys.modules[ready_spec.name] = ready  # why: ready.py's dataclasses look their module up there
        ready_spec.loader.exec_module(ready)
        step = list(ready.Tools().data_tests)[-1]
        self.assertEqual(step.argv, (sys.executable, "factory/ci/github_parity.py", "--git"))
        self.assertEqual(step.only_if_changed, "")


class Main(Scratch):
    def main(self, paths: object, run: Any = None, moves: Any = ()) -> tuple[int, str]:
        side = {"side_effect": paths} if isinstance(paths, Exception) else {"return_value": paths}
        out, err = io.StringIO(), io.StringIO()
        with (
            mock.patch.object(GP, "changed_files", **side),
            mock.patch.object(GP, "renames", return_value=(list(moves), "base")),
            mock.patch.object(GP, "git_paths", return_value=[]),
            mock.patch.object(GP, "git_lines", return_value=["t/tests/test_names.py"]),
            redirect_stdout(out),
            redirect_stderr(err),
        ):
            code = GP.main(["--git"], root=self.root, run=run or (lambda job, root, main: (True, "")))
        return code, out.getvalue() + err.getvalue()

    def test_a_move_runs_the_tests_that_name_it(self) -> None:
        self.write("t/tests/test_names.py", '"tools/wiring/a.py"')
        ran: list[str] = []

        def run(job: Any, root: Path, main: Path | None) -> tuple[bool, str]:
            ran.append(job.test)
            return True, ""

        code, out = self.main(
            ["docs/wiring/scripts/a.py", "tools/wiring/a.py"],
            run=run,
            moves=[("tools/wiring/a.py", "docs/wiring/scripts/a.py")],
        )
        self.assertEqual((code, ran), (0, ["t/tests/test_names.py"]))
        self.assertIn("1 moved or deleted file(s)", out)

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
