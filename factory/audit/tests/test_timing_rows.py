from __future__ import annotations

import os
import subprocess
import sys
import tempfile
import unittest
from datetime import datetime
from pathlib import Path
from unittest import mock

sys.path[:0] = [
    str(p / "tools/hartlib/src") for p in Path(__file__).resolve().parents if (p / "tools/hartlib/src").is_dir()
][:1] or sys.exit(f"no tools/hartlib/src above {__file__}")
import hartlib.root  # noqa: E402

hartlib.root.use("factory/pipeline")
import timing_rows as R  # noqa: E402


class ReadyPath(unittest.TestCase):
    def setUp(self) -> None:
        R.KIND.clear()
        self.addCleanup(R.KIND.clear)

    def test_the_path_is_the_word_before_the_colon_of_changed_kinds_line_and_is_asked_once(self) -> None:
        done = mock.Mock(returncode=0, stdout="docs: 1 changed path, all Markdown docs\n")
        with mock.patch.object(R.subprocess, "run", return_value=done) as run:
            self.assertEqual((R.ready_path(), R.ready_path()), ("docs", "docs"))
        run.assert_called_once()

    def test_an_unreadable_or_unknown_answer_is_no_path(self) -> None:
        with mock.patch.object(R.subprocess, "run", return_value=mock.Mock(returncode=1, stdout="full: x")):
            self.assertEqual(R.ready_path(), "")
        R.KIND.clear()
        with mock.patch.object(R.subprocess, "run", side_effect=OSError("no python")):
            self.assertEqual(R.ready_path(), "")
        R.KIND.clear()
        with mock.patch.object(R.subprocess, "run", return_value=mock.Mock(returncode=0, stdout="other: x")):
            self.assertEqual(R.ready_path(), "")


class Host(unittest.TestCase):
    def test_cloud_then_windows_then_mac_else_none(self) -> None:
        mac = {"platform": "darwin", "release": ""}
        self.assertEqual(R.host({}, **mac), "mac")
        self.assertEqual(R.host({"CLAUDE_CODE_REMOTE": "true"}, platform="linux", release=""), "cloud")
        self.assertEqual(R.host({"CLAUDE_CODE_REMOTE": "false"}, **mac), "mac")
        self.assertEqual(R.host({}, platform="linux", release="5.15.167.4-microsoft-standard-WSL2"), "windows")
        self.assertEqual(R.host({"WSL_DISTRO_NAME": "Ubuntu-24.04"}, platform="linux", release=""), "windows")
        self.assertEqual(R.host({}, platform="win32", release=""), "windows")
        self.assertEqual(R.host({}, platform="linux", release="6.8.0-generic"), "")  # why: unknown is never guessed

    def test_the_pin_names_it_and_any_other_value_is_none(self) -> None:
        self.assertEqual(
            R.host({"HART_TIMINGS_HOST": " windows ", "CLAUDE_CODE_REMOTE": "true"}, platform="darwin"), "windows"
        )
        self.assertEqual(R.host({"HART_TIMINGS_HOST": ""}, platform="darwin", release=""), "")
        self.assertEqual(R.host({"HART_TIMINGS_HOST": "linux"}, platform="darwin", release=""), "")

    def test_every_row_ends_its_detail_with_the_host(self) -> None:
        with (
            tempfile.TemporaryDirectory() as tmp,
            # why: no caller's HART_* value and no note left by another test
            mock.patch.dict(os.environ, {"HART_TIMINGS_HOST": "cloud"}, clear=True),
            mock.patch.dict(R.PENDING, clear=True),
        ):
            log = Path(tmp) / "t.tsv"
            R.record("review", "start", 0, "ok", log)
            with mock.patch.object(R, "ready_path", return_value="full"):
                R.record("ready", "pr", 3, "ok", log)
            rows = [r.split("\t") for r in log.read_text(encoding="utf-8").splitlines()]
        self.assertEqual([(r[7], r[10]) for r in rows], [("", "host=cloud"), ("", "host=cloud path=full")])


class Store(unittest.TestCase):
    def setUp(self) -> None:
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.log = Path(tmp.name) / "step-timings.tsv"
        for patch in (
            # why: whole rows are compared, so no host= word and no path= word
            mock.patch.dict(os.environ, {"HART_TIMINGS_HOST": ""}),
            mock.patch.dict(R.PENDING, clear=True),
            mock.patch.object(R, "ready_path", return_value=""),
        ):
            patch.start()
            self.addCleanup(patch.stop)
        for name in (R.RUN_ENV, R.WAITS_ENV):
            os.environ.pop(name, None)

    def rows(self) -> list[list[str]]:
        return [line.split("\t") for line in self.log.read_text(encoding="utf-8").splitlines()]

    def test_a_ready_row_carries_the_ci_path_as_a_detail_word_and_a_failed_read_leaves_it_off(self) -> None:
        with mock.patch.object(R, "ready_path", return_value="docs"):
            R.record("ready", "pr", 3, "ok", self.log)
        self.assertEqual(self.rows()[0][10], "path=docs")

    def test_a_start_that_went_on_is_ran_and_one_that_stopped_is_refused(self) -> None:
        R.record("ready", "start", 3, "ok", self.log)
        R.record("ready", "start", 2, "failed", self.log)
        R.record("ready", "commit", 9, "failed", self.log)
        self.assertEqual([c[5] for c in self.rows()], ["ran", "refused", ""])

    def test_a_log_that_cannot_be_written_fails_nothing(self) -> None:
        bad = Path(self.log.parent, "a-file")
        bad.write_text("x", encoding="utf-8")
        R.record("land", "landed", 1, "ok", bad / "log.tsv")

    def test_the_median_of_ok_runs(self) -> None:
        for secs, result in ((10, "ok"), (30, "ok"), (20, "ok"), (999, "failed")):
            R.record("ready", "Open PR", secs, result, self.log)
        R.record("unit", "factory/audit/tests", 50, "ok", self.log)
        self.assertEqual(R.past("ready", self.log), {"open-pr": 20.0})

    def test_a_ready_tests_row_carries_the_load(self) -> None:
        R.record("ready", "tests", 30, "ok", self.log)
        R.record("ready", "start", 1, "ok", self.log)
        tests, start = self.rows()
        self.assertEqual((len(tests), tests[8], start[8]), (10, "", ""))
        self.assertNotEqual(tests[9], "")

    def test_a_cpu_figure_is_the_last_column_of_a_ready_or_other_row(self) -> None:
        R.write_row("ready", "checks", R.Took(12, 3.26), "ok", self.log)
        R.write_row("unit", "factory/ci/tests", R.Took(20, 7.0), "ok", self.log)
        R.record("unit", "factory/audit/tests", 21, "ok", self.log)
        ready, unit, plain = self.rows()
        # why: ready rows end detail then CPU (column 11 is empty without a detail); other rows have 4 empty columns first
        self.assertEqual((len(ready), ready[10], ready[11]), (12, "", "3.3"))
        self.assertEqual((len(unit), unit[7:11], unit[11]), (12, ["", "", "", ""], "7.0"))
        self.assertEqual(len(plain), 7)

    def test_cpu_since_counts_the_children_and_is_none_without_resource(self) -> None:
        before = R.children_cpu()
        self.assertIsNotNone(before)
        subprocess.run([sys.executable, "-c", "sum(range(2_000_000))"], check=True)
        self.assertGreater(R.cpu_since(before) or 0.0, 0.0)
        self.assertIsNone(R.cpu_since(None))
        with mock.patch.object(R, "resource", None):
            self.assertEqual((R.children_cpu(), R.cpu_since(1.0)), (None, None))
            R.record("unit", "x", 1, "ok", self.log)
        self.assertEqual(len(self.rows()[0]), 7)

    def test_a_timed_phase_writes_its_cpu(self) -> None:
        with R.timed("wait", "build", self.log):
            subprocess.run([sys.executable, "-c", "sum(range(1_000_000))"], check=True)
        (row,) = self.rows()
        self.assertEqual((row[1], len(row)), ("wait", 12))
        self.assertGreaterEqual(float(row[11]), 0.0)

    def test_a_wait_is_recorded_and_a_failure_is_marked(self) -> None:
        with R.timed("wait", "land-queue", self.log):
            pass
        with self.assertRaises(ValueError), R.timed("wait", "land-ci", self.log):
            raise ValueError("x")
        self.assertEqual(
            [("wait", "land-queue", "ok"), ("wait", "land-ci", "failed")], [(r[1], r[2], r[4]) for r in self.rows()]
        )

    def test_no_log_gives_no_history_and_an_empty_setting_writes_nothing(self) -> None:
        self.assertEqual(R.past("ready", self.log), {})
        with mock.patch.dict(os.environ, {R.LOG_ENV: " "}):
            self.assertIsNone(R.store())
            R.record("ready", "start", 1, "ok")
            self.assertEqual(R.past("ready"), {})

    def test_a_row_written_under_a_run_names_it_and_a_wait_adds_its_seconds_to_the_waits_file(self) -> None:
        waits = self.log.with_name("waits")
        R.record("wait", "heavy-slot", 12, "ok", self.log)
        with mock.patch.dict(os.environ, {R.RUN_ENV: "r1", R.WAITS_ENV: str(waits)}):
            R.record("wait", "golden-slot", 30, "ok", self.log)
            R.record("ready", "push", 1, "ok", self.log)
        plain, wait, push = self.rows()
        self.assertEqual((plain[3], plain[10:11]), ("12", []))
        self.assertEqual((wait[10], push[10]), ("run=r1", "run=r1"))
        self.assertEqual(waits.read_text(encoding="utf-8"), "30.0\n")


class Eta(unittest.TestCase):
    def test_eta_with_no_history_and_with_some(self) -> None:
        now = datetime(2026, 12, 13, 7, 0)
        self.assertEqual(R.eta(None, now), "ETA unknown (no past runs)")
        self.assertEqual(R.eta(150, now), "ETA 07:02 (~2m left, from past runs)")


if __name__ == "__main__":
    unittest.main()
