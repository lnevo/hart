"""factory/agent/run_progress.py: wiki/projects/repo-trim.md, lane P1."""

from __future__ import annotations

import io
import os
from contextlib import redirect_stderr, redirect_stdout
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

hartlib.root.use("factory/agent", "factory/pipeline")
import run_progress as P  # noqa: E402
import timings  # noqa: E402

NOW = datetime(2026, 12, 13, 7, 0)
NAMES = ("start", "checks", "open pr")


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


class Store(unittest.TestCase):
    def setUp(self) -> None:
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.log = Path(tmp.name) / "step-timings.tsv"

    def test_a_record_reads_back_as_a_timings_run_and_the_median_of_ok_runs(self) -> None:
        for secs, result in ((10, "ok"), (30, "ok"), (20, "ok"), (999, "failed")):
            P.record("ready", "Open PR", secs, result, self.log)
        P.record("unit", "factory/audit/tests", 50, "ok", self.log)
        runs, bad = timings.parse_log(self.log.read_text(encoding="utf-8"))
        self.assertEqual((bad, {r.key for r in runs}), (0, {"ready:open-pr", "unit:factory-audit-tests"}))
        self.assertEqual(P.past("ready", self.log), {"open-pr": 20.0})

    def test_a_row_with_a_mode_has_it_in_the_sixth_column_and_still_parses(self) -> None:
        P.record("ready", "tests", 30, "ok", self.log, mode="cold")
        runs, bad = timings.parse_log(self.log.read_text(encoding="utf-8"))
        self.assertEqual((bad, [(r.key, r.mode) for r in runs]), (0, [("ready:tests", "cold")]))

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


if __name__ == "__main__":
    unittest.main()
