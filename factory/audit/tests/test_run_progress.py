"""factory/agent/run_progress.py: wiki/projects/repo-trim.md, lane P1."""

from __future__ import annotations

import io
import os
import subprocess
from contextlib import redirect_stderr, redirect_stdout
import sys
import tempfile
import time
import unittest
from datetime import datetime
from pathlib import Path
from unittest import mock

sys.path[:0] = [
    str(p / "tools/hartlib/src") for p in Path(__file__).resolve().parents if (p / "tools/hartlib/src").is_dir()
][:1] or sys.exit(f"no tools/hartlib/src above {__file__}")
import hartlib.root  # noqa: E402

hartlib.root.use("factory/agent", "factory/pipeline")
import run_progress as P  # noqa: E402
import timings  # noqa: E402

NOW = datetime(2026, 12, 13, 7, 0)
NAMES = ("start", "checks", "open pr")


def setUpModule() -> None:
    # why: rows end with host=<this machine> otherwise (run_progress.host); these tests compare whole rows and details
    pin = mock.patch.dict(os.environ, {"HART_TIMINGS_HOST": ""})
    pin.start()
    unittest.addModuleCleanup(pin.stop)


class Clock:
    def __init__(self) -> None:
        self.t = 0.0

    def __call__(self) -> float:
        return self.t


class Steps(unittest.TestCase):
    def run_steps(self, history: dict[str, float]) -> tuple[list[str], list[tuple[str, str, float, str]]]:
        said: list[str] = []
        logged: list[tuple[str, str, float, str]] = []
        clock = Clock()
        steps = P.Steps("make ready", "ready", NAMES, said.append, history, clock, lambda: NOW)
        steps.log = lambda *row: logged.append(row)
        for name, took in (("start", 5.0), ("checks", 60.0), ("open pr", 3.0)):
            steps.step(name)
            clock.t += took
        steps.finish(True)
        return said, logged

    def test_with_no_past_runs_the_line_says_step_n_of_m_and_eta_unknown(self) -> None:
        said, _ = self.run_steps({})
        self.assertEqual(
            said,
            [
                "progress: make ready step 1 of 3 (0%): start; ETA unknown (no past runs)",
                "progress: make ready step 2 of 3 (33%): checks; ETA unknown (no past runs)",
                "progress: make ready step 3 of 3 (66%): open pr; ETA unknown (no past runs)",
                "progress: make ready done after 68s",
            ],
        )

    def test_past_runs_give_the_eta_and_weight_the_percent(self) -> None:
        said, _ = self.run_steps({"start": 10.0, "checks": 280.0, "open-pr": 10.0})
        self.assertEqual(said[0], "progress: make ready step 1 of 3 (0%): start; ETA 07:05 (~5m left, from past runs)")
        self.assertEqual(
            said[2], "progress: make ready step 3 of 3 (96%): open pr; ETA 07:00 (~10s left, from past runs)"
        )

    def test_a_step_with_no_past_run_ahead_leaves_the_eta_unknown(self) -> None:
        said, _ = self.run_steps({"start": 10.0, "checks": 280.0})
        self.assertTrue(all(line.endswith(P.NO_HISTORY) for line in said[:3]))

    def test_each_step_is_recorded_with_its_seconds(self) -> None:
        _, logged = self.run_steps({})
        self.assertEqual(
            logged, [("ready", "start", 5.0, "ok"), ("ready", "checks", 60.0, "ok"), ("ready", "open pr", 3.0, "ok")]
        )

    def test_a_stopped_run_records_its_last_step_failed(self) -> None:
        logged: list[tuple[str, str, float, str]] = []
        steps = P.Steps("make ready", "ready", NAMES, lambda _: None, {}, Clock())
        steps.log = lambda *row: logged.append(row)
        steps.step("checks")
        steps.finish(False)
        self.assertEqual(logged, [("ready", "checks", 0.0, "failed")])
        self.assertEqual((steps.stopped, steps.current), ("checks", None))

    def test_a_passed_run_names_no_stopped_step(self) -> None:
        steps = P.Steps("make ready", "ready", NAMES, lambda _: None, {}, Clock())
        steps.log = lambda *row: None
        steps.step("checks")
        steps.finish(True)
        self.assertEqual(steps.stopped, "")


class ReadyPath(unittest.TestCase):
    def setUp(self) -> None:
        P.KIND.clear()
        self.addCleanup(P.KIND.clear)

    def test_the_path_is_the_word_before_the_colon_of_changed_kinds_line_and_is_asked_once(self) -> None:
        done = mock.Mock(returncode=0, stdout="light: data only\n")
        with mock.patch.object(P.subprocess, "run", return_value=done) as run:
            self.assertEqual((P.ready_path(), P.ready_path()), ("light", "light"))
        run.assert_called_once()

    def test_an_unreadable_or_unknown_answer_is_no_path(self) -> None:
        with mock.patch.object(P.subprocess, "run", return_value=mock.Mock(returncode=1, stdout="full: x")):
            self.assertEqual(P.ready_path(), "")
        P.KIND.clear()
        with mock.patch.object(P.subprocess, "run", side_effect=OSError("no python")):
            self.assertEqual(P.ready_path(), "")
        P.KIND.clear()
        with mock.patch.object(P.subprocess, "run", return_value=mock.Mock(returncode=0, stdout="other: x")):
            self.assertEqual(P.ready_path(), "")


class Store(unittest.TestCase):
    def setUp(self) -> None:
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.log = Path(tmp.name) / "step-timings.tsv"
        P.PENDING.clear()  # why: another test file may leave a pending pr detail (pr=7 attempt=1) behind
        patch = mock.patch.object(
            P, "ready_path", return_value=""
        )  # why: these rows are checked without a path word; Paths below sets one
        patch.start()
        self.addCleanup(patch.stop)

    def test_a_ready_row_carries_the_ci_path_as_a_detail_word_and_a_failed_read_leaves_it_off(self) -> None:
        with mock.patch.object(P, "ready_path", return_value="docs"):
            P.record("ready", "pr", 3, "ok", self.log)
        row = self.log.read_text(encoding="utf-8").splitlines()[0].split("\t")
        self.assertEqual(row[10], "path=docs")
        runs, bad = timings.parse_log(self.log.read_text(encoding="utf-8"))
        self.assertEqual((bad, len(runs)), (0, 1))

    def test_a_record_reads_back_as_a_timings_run_and_the_median_of_ok_runs(self) -> None:
        for secs, result in ((10, "ok"), (30, "ok"), (20, "ok"), (999, "failed")):
            P.record("ready", "Open PR", secs, result, self.log)
        P.record("unit", "factory/audit/tests", 50, "ok", self.log)
        runs, bad = timings.parse_log(self.log.read_text(encoding="utf-8"))
        self.assertEqual((bad, {r.key for r in runs}), (0, {"ready:open-pr", "unit:factory-audit-tests"}))
        self.assertEqual(P.past("ready", self.log), {"open-pr": 20.0})

    def test_a_ready_tests_row_carries_the_tests_run_and_the_load_and_still_parses(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            ran = Path(tmp) / "ran"
            ran.write_text("42", encoding="utf-8")
            with mock.patch.dict(os.environ, {P.TESTS_ENV: str(ran)}):
                P.record("ready", "tests", 30, "ok", self.log)
                self.assertNotIn(P.TESTS_ENV, os.environ)
            self.assertFalse(ran.exists())
        P.record("ready", "start", 1, "ok", self.log)
        tests, start = (line.split("\t") for line in self.log.read_text(encoding="utf-8").splitlines())
        self.assertEqual((len(tests), tests[8], start[8]), (10, "42", ""))
        self.assertNotEqual(tests[9], "")
        runs, bad = timings.parse_log(self.log.read_text(encoding="utf-8"))
        self.assertEqual((bad, len(runs)), (0, 2))

    def test_a_cpu_figure_is_the_last_column_of_a_ready_or_other_row_and_still_parses(self) -> None:
        P.write_row("ready", "checks", P.Took(12, 3.26), "ok", self.log)
        P.write_row("unit", "factory/ci/tests", P.Took(20, 7.0), "ok", self.log)
        P.record("unit", "factory/audit/tests", 21, "ok", self.log)
        ready, unit, plain = (line.split("\t") for line in self.log.read_text(encoding="utf-8").splitlines())
        # why: ready rows end detail then CPU (column 11 is empty without a detail); other rows have 4 empty columns first
        self.assertEqual((len(ready), ready[10], ready[11]), (12, "", "3.3"))
        self.assertEqual((len(unit), unit[7:11], unit[11]), (12, ["", "", "", ""], "7.0"))
        self.assertEqual(len(plain), 7)
        runs, bad = timings.parse_log(self.log.read_text(encoding="utf-8"))
        self.assertEqual((bad, len(runs)), (0, 3))

    def test_cpu_since_counts_the_children_and_is_none_without_resource(self) -> None:
        before = P.children_cpu()
        self.assertIsNotNone(before)
        subprocess.run([sys.executable, "-c", "sum(range(2_000_000))"], check=True)
        spent = P.cpu_since(before)
        self.assertGreater(spent or 0.0, 0.0)
        self.assertIsNone(P.cpu_since(None))
        with mock.patch.object(P, "resource", None):
            self.assertEqual((P.children_cpu(), P.cpu_since(1.0)), (None, None))
            P.record("unit", "x", 1, "ok", self.log)
        self.assertEqual(len(self.log.read_text(encoding="utf-8").split("\t")), 7)

    def test_a_timed_phase_and_a_default_steps_run_write_their_cpu(self) -> None:
        with P.timed("wait", "build", self.log):
            subprocess.run([sys.executable, "-c", "sum(range(1_000_000))"], check=True)
        steps = P.Steps("make ready", "ready", ("start",), lambda _text: None, {}, time.monotonic, lambda: NOW)
        steps.log = P.record
        with mock.patch.object(P, "store", return_value=self.log):
            steps.step("start")
            subprocess.run([sys.executable, "-c", "pass"], check=True)
            steps.finish(True)
        rows = [line.split("\t") for line in self.log.read_text(encoding="utf-8").splitlines()]
        self.assertEqual([r[1] for r in rows], ["wait", "ready"])
        self.assertTrue(all(len(r) == 12 and float(r[11]) >= 0.0 for r in rows))

    def test_no_log_gives_no_history_and_an_empty_setting_writes_nothing(self) -> None:
        self.assertEqual(P.past("ready", self.log), {})
        with mock.patch.dict(os.environ, {P.LOG_ENV: " "}):
            self.assertIsNone(P.store())
            P.record("ready", "start", 1, "ok")
            self.assertEqual(P.past("ready"), {})

    def test_the_summary_leaves_the_progress_runners_out(self) -> None:
        P.record("ready", "start", 1, "ok", self.log)
        out = self.log.with_name("timings.json")
        with mock.patch.object(timings, "known_steps", return_value=set()):
            with redirect_stdout(io.StringIO()), redirect_stderr(io.StringIO()):
                timings.cmd_summarize(self.log, out)
        self.assertNotIn("ready:", out.read_text(encoding="utf-8") if out.exists() else "")


class Host(unittest.TestCase):
    def test_cloud_then_windows_then_mac_else_none(self) -> None:
        mac = {"platform": "darwin", "release": ""}
        self.assertEqual(P.host({}, **mac), "mac")
        self.assertEqual(P.host({"CLAUDE_CODE_REMOTE": "true"}, platform="linux", release=""), "cloud")
        self.assertEqual(P.host({"CLAUDE_CODE_REMOTE": "false"}, **mac), "mac")
        self.assertEqual(P.host({}, platform="linux", release="5.15.167.4-microsoft-standard-WSL2"), "windows")
        self.assertEqual(P.host({"WSL_DISTRO_NAME": "Ubuntu-24.04"}, platform="linux", release=""), "windows")
        self.assertEqual(P.host({}, platform="win32", release=""), "windows")
        self.assertEqual(P.host({}, platform="linux", release="6.8.0-generic"), "")  # why: unknown is never guessed

    def test_the_pin_names_it_and_any_other_value_is_none(self) -> None:
        self.assertEqual(
            P.host({"HART_TIMINGS_HOST": " windows ", "CLAUDE_CODE_REMOTE": "true"}, platform="darwin"), "windows"
        )
        self.assertEqual(P.host({"HART_TIMINGS_HOST": ""}, platform="darwin", release=""), "")
        self.assertEqual(P.host({"HART_TIMINGS_HOST": "linux"}, platform="darwin", release=""), "")

    def test_every_row_ends_its_detail_with_the_host_and_still_parses(self) -> None:
        with tempfile.TemporaryDirectory() as tmp, mock.patch.dict(os.environ, {"HART_TIMINGS_HOST": "cloud"}):
            log = Path(tmp) / "t.tsv"
            P.record("review", "start", 0, "ok", log)
            with mock.patch.object(P, "ready_path", return_value="full"):
                P.record("ready", "pr", 3, "ok", log)
            rows = [r.split("\t") for r in log.read_text(encoding="utf-8").splitlines()]
            runs, bad = timings.parse_log(log.read_text(encoding="utf-8"))
        self.assertEqual([(r[7], r[10]) for r in rows], [("", "host=cloud"), ("", "host=cloud path=full")])
        self.assertEqual([(r.runner, r.step) for r in runs], [("ready", "pr")])  # why: review is no timings runner


class Counts(unittest.TestCase):
    def test_eta_with_no_history_and_with_some(self) -> None:
        self.assertEqual(P.eta(None, NOW), "ETA unknown (no past runs)")
        self.assertEqual(P.eta(150, NOW), "ETA 07:02 (~2m left, from past runs)")

    def test_tenths_print_once_per_tenth(self) -> None:
        said: list[str] = []
        tenths = P.Tenths("make test t", 20, None, said.append, Clock())
        for done in range(21):
            tenths.ran(done)
        self.assertEqual(len(said), 11)
        self.assertEqual(said[1], "progress: make test t 2 of 20 tests (10%); ETA unknown (no past runs)")

    def test_tests_are_estimated_from_def_lines_and_read_from_ran(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            Path(tmp, "test_a.py").write_text("class A:\n    def test_x(self):\n    async def test_y(self):\n")
            Path(tmp, "helper.py").write_text("def test_not_a_test_file(): pass\n")
            self.assertEqual(P.estimate_tests(Path(tmp)), 2)
        self.assertEqual(P.tests_ran("...\nRan 12 tests in 0.3s\n"), 12)
        self.assertIsNone(P.tests_ran("could not start"))


class RunLog(unittest.TestCase):
    # why: D1220-2b96 A log gaps: a run id on every row, step rows net of waits, a row per part of a step
    def setUp(self) -> None:
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.log = Path(tmp.name) / "step-timings.tsv"
        env = mock.patch.dict(os.environ, {P.LOG_ENV: str(self.log)})
        env.start()
        self.addCleanup(env.stop)
        for name in (P.RUN_ENV, P.WAITS_ENV):
            os.environ.pop(name, None)
        self.addCleanup(P.end_run)
        patch = mock.patch.object(P, "ready_path", return_value="")  # why: these rows are checked without a path word
        patch.start()
        self.addCleanup(patch.stop)

    def rows(self) -> list[list[str]]:
        return [line.split("\t") for line in self.log.read_text(encoding="utf-8").splitlines()]

    def test_waits_come_off_the_step_and_the_part_and_every_row_names_the_run(self) -> None:
        run = P.begin_run()
        waits = Path(os.environ[P.WAITS_ENV])
        clock = Clock()
        steps = P.Steps("make ready", "ready", ("tests", "push"), lambda _: None, {}, clock, lambda: NOW)
        steps.step("tests")
        clock.t += 100
        P.record("wait", "golden-slot", 30, "ok")
        with steps.sub("golden"):
            clock.t += 50
            P.record("wait", "heavy-load", 10, "ok")
        steps.step("push")
        steps.finish(True)
        got = {(r[1], r[2]): r for r in self.rows()}
        self.assertEqual(got[("ready", "tests")][3], "110")
        self.assertEqual(got[("ready", "tests")][10], f"wait=40 run={run}")
        self.assertEqual((got[("ready-step", "golden")][3], got[("ready-step", "golden")][10]), ("40", f"run={run}"))
        self.assertEqual(got[("wait", "golden-slot")][10], f"run={run}")
        self.assertEqual(got[("ready", "push")][10], f"run={run}")
        self.assertFalse(waits.exists(), "finish removes the waits file")
        self.assertNotIn(P.RUN_ENV, os.environ)
        runs, bad = timings.parse_log(self.log.read_text(encoding="utf-8"))
        self.assertEqual((len(runs), bad), (2, 3), "ready rows parse; wait and ready-step rows are not timings runs")

    def test_a_failed_part_is_recorded_failed_and_a_tests_steps_part_has_no_row(self) -> None:
        P.begin_run()
        steps = P.Steps("make ready", "ready", ("tests",), lambda _: None, {}, Clock())
        with self.assertRaises(RuntimeError), steps.sub("changed tests"):
            raise RuntimeError("red")
        self.assertEqual([(r[1], r[2], r[4]) for r in self.rows()], [("ready-step", "changed-tests", "failed")])
        quiet = P.Steps("make ready", "ready", ("tests",), lambda _: None, {}, Clock())
        quiet.log = lambda *row: None
        with quiet.sub("golden"):
            pass
        self.assertEqual(len(self.rows()), 1, "a Steps whose log is replaced writes no part rows")

    def test_a_replaced_log_leaves_no_wait_word_for_the_next_real_row(self) -> None:
        P.begin_run()
        clock = Clock()
        quiet = P.Steps("make ready", "ready", ("tests",), lambda _: None, {}, clock)
        quiet.log = lambda *row: None
        quiet.step("tests")
        P.record("wait", "heavy-slot", 30, "ok")
        quiet.finish(True)
        self.assertNotIn("ready:tests", P.PENDING)
        P.record("ready", "tests", 5, "ok")
        self.assertNotIn("wait=", "\t".join(self.rows()[-1]))

    def test_end_run_twice_is_harmless(self) -> None:
        P.begin_run()
        P.end_run()
        P.end_run()
        self.assertNotIn(P.WAITS_ENV, os.environ)

    def test_no_run_means_no_run_word_and_no_waits_taken_off(self) -> None:
        P.record("wait", "heavy-slot", 12, "ok")
        self.assertEqual((self.rows()[0][3], self.rows()[0][10:11]), ("12", []))
        self.assertEqual(P.run_waits(), 0.0)


if __name__ == "__main__":
    unittest.main()
