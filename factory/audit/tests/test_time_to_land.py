"""Build-times recorders in the step-timings log: wiki/projects/test-cleanup.md, lane H2."""

from __future__ import annotations

import io
import os
import sys
import tempfile
import unittest
from contextlib import redirect_stderr
from datetime import UTC, datetime
from pathlib import Path
from unittest import mock

sys.path[:0] = [
    str(p / "tools/hartlib/src") for p in Path(__file__).resolve().parents if (p / "tools/hartlib/src").is_dir()
][:1] or sys.exit(f"no tools/hartlib/src above {__file__}")
import hartlib.root  # noqa: E402

hartlib.root.use("factory/agent", "factory/pipeline")
import ready_tools  # noqa: E402
import run_progress as P  # noqa: E402
import time_to_land as T  # noqa: E402
import timing_rows  # noqa: E402
import timings  # noqa: E402


def cols(log: Path) -> list[list[str]]:
    return [line.split("\t") for line in log.read_text(encoding="utf-8").splitlines()]


def setUpModule() -> None:
    # why: rows end with host=<this machine> otherwise (run_progress.host); these tests compare whole rows and details
    pin = mock.patch.dict(os.environ, {"HART_TIMINGS_HOST": ""})
    pin.start()
    unittest.addModuleCleanup(pin.stop)


class Recorders(unittest.TestCase):
    def setUp(self) -> None:
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.log = Path(tmp.name) / "step-timings.tsv"
        P.PENDING.clear()
        patch = mock.patch.object(
            timing_rows, "ready_path", return_value=""
        )  # why: ready rows are checked without a path word
        patch.start()
        self.addCleanup(patch.stop)
        # why: a make ready run that runs this suite sets its own run id, which would join these rows
        env = mock.patch.dict(os.environ)
        env.start()
        self.addCleanup(env.stop)
        for name in (P.RUN_ENV, P.WAITS_ENV):
            os.environ.pop(name, None)

    def test_a_start_that_went_on_is_ran_and_one_that_stopped_is_refused(self) -> None:
        P.record("ready", "start", 3, "ok", self.log)
        P.record("ready", "start", 2, "failed", self.log)
        P.record("ready", "commit", 9, "failed", self.log)
        self.assertEqual([c[5] for c in cols(self.log)], ["ran", "refused", ""])
        self.assertEqual(timings.parse_log(self.log.read_text(encoding="utf-8"))[1], 0)

    def test_the_pr_row_names_the_pr_attempt_and_first_real_start(self) -> None:
        P.record("ready", "start", 2, "failed", self.log)
        P.record("ready", "start", 4, "ok", self.log)
        T.note_pr(7, log=self.log)
        P.record("ready", "pr", 1, "ok", self.log)
        self.assertEqual(T.detail_of(cols(self.log)[-1]).get("pr"), "7")
        self.assertEqual(T.detail_of(cols(self.log)[-1]).get("attempt"), "1")
        self.assertIn("first", T.detail_of(cols(self.log)[-1]))
        T.note_pr(7, log=self.log)
        self.assertIn("attempt=1 pushes=2", P.PENDING["ready:pr"][1])
        runs, bad = timings.parse_log(self.log.read_text(encoding="utf-8"))
        self.assertEqual((bad, len(runs)), (0, 3))

    def test_a_review_fix_push_is_not_a_try_but_a_push_after_a_failed_run_or_a_red_check_is(self) -> None:
        def push(after_red: bool = False) -> dict[str, str]:
            T.note_pr(8, log=self.log, after_red=after_red)
            P.record("ready", "pr", 1, "ok", self.log)
            return T.detail_of(cols(self.log)[-1])

        P.record("ready", "start", 3, "ok", self.log)
        self.assertEqual((push()["attempt"], push().get("retry")), ("1", None))  # first push, then a review fix
        P.record("ready", "start", 3, "ok", self.log)
        P.record("ready", "commit", 9, "failed", self.log)  # a make ready that stopped
        P.record("ready", "start", 3, "ok", self.log)
        row = push()
        self.assertEqual((row["attempt"], row["pushes"], row["retry"]), ("2", "3", "1"))
        P.record("ready", "start", 3, "ok", self.log)
        self.assertEqual(push(after_red=True)["attempt"], "3")  # the PR's check was red before this push
        P.record("ready", "start", 3, "ok", self.log)
        row = push()
        self.assertEqual((row["attempt"], row["pushes"]), ("3", "5"))

    def test_the_first_start_is_kept_across_attempts_and_stops_at_another_pr(self) -> None:
        rows = [
            ["2026-12-19T01:00:10Z", "ready", "start", "10", "ok", "ran", "w"],
            ["2026-12-19T01:05:00Z", "ready", "pr", "1", "ok", "", "w", "", "", "", "pr=5 attempt=1"],
            ["2026-12-19T02:00:10Z", "ready", "start", "10", "ok", "ran", "w"],
            ["2026-12-19T03:00:10Z", "ready", "start", "10", "ok", "ran", "other"],
        ]
        self.assertEqual(T.first_start(rows, "w", 6), "2026-12-19T02:00:00Z")
        self.assertEqual(T.first_start(rows[:3], "w", 5), "2026-12-19T01:00:00Z")

    def test_a_landed_row_runs_from_the_first_start_and_names_the_cause_of_a_stop(self) -> None:
        start = datetime.now(UTC).strftime(T.STAMP)
        P.note("pr", detail=f"pr=9 attempt=1 first={start}")
        P.record("ready", "pr", 1, "ok", self.log)
        T.landed(9, True, "", self.log)
        T.landed(9, False, "conflict", self.log)
        ok, stopped = [c for c in cols(self.log) if c[1] == "land"]
        self.assertEqual((ok[2], ok[4], T.detail_of(ok)["pr"], T.detail_of(ok)["start"]), ("landed", "ok", "9", start))
        self.assertEqual((stopped[4], T.detail_of(stopped)["cause"]), ("failed", "conflict"))
        self.assertNotIn("cause", T.detail_of(ok))
        self.assertEqual(timings.parse_log(self.log.read_text(encoding="utf-8"))[1], 0)

    def test_causes_of_a_stopped_land(self) -> None:
        self.assertEqual(T.cause_of("STOP: PR #3 has merge conflicts"), "conflict")
        self.assertEqual(T.cause_of("STOP: `check` on abcdef1 ended failure: not merged"), "ci-red")
        self.assertEqual(T.cause_of("merged abc, main red"), "ci-red")
        self.assertEqual(T.cause_of("STOP: stopped by signal SIGINT"), "other")
        armed = "STOP: gh failed 20 times in a row. Auto-merge may be armed: check PR #3 on GitHub."
        self.assertEqual(T.cause_of(armed), "other")
        self.assertEqual(T.cause_of(f"{armed} {armed}"), "other")
        real = "STOP: `check` on abcdef1 ended failure: not merged. Nothing was merged."
        self.assertEqual(T.cause_of(f"{real} {real}"), "ci-red")

    def test_a_log_that_cannot_be_written_fails_nothing_and_says_one_line(self) -> None:
        bad = Path(self.log.parent, "a-file")
        bad.write_text("x", encoding="utf-8")
        err = io.StringIO()
        with redirect_stderr(err):
            P.record("land", "landed", 1, "ok", bad / "log.tsv")
            T.note_pr(3, "w", bad / "log.tsv")
            T.landed(3, True, "", bad / "log.tsv")
        self.assertLessEqual(len(err.getvalue().splitlines()), 2)

    def test_the_golden_gate_writes_hit_or_built_in_the_tests_row_and_its_own_part_row(self) -> None:
        # why: D1220-2b96 A; the golden gate runs inside the tests step, so its note is on that row, not the gate's
        ready_tools.note_golden("base abc123: reused\nhead def456: reused")
        P.record("ready", "tests", 5, "ok", self.log)
        P.record(P.SUB_RUNNER, "golden", 4, "ok", self.log)
        ready_tools.note_golden("base abc123: reused\nhead def456: built in 40 s\nbase abc123: built in 2 s")
        P.record("ready", "tests", 5, "ok", self.log)
        P.record(P.SUB_RUNNER, "golden", 4, "ok", self.log)
        P.record("ready", "tests", 5, "ok", self.log)
        P.record("ready", "gate", 5, "ok", self.log)
        self.assertEqual([(c[2], c[5]) for c in cols(self.log)],
                         [("tests", "hit"), ("golden", "hit"), ("tests", "built"), ("golden", "built"),
                          ("tests", ""), ("gate", "")])  # fmt: skip
        self.assertEqual(T.detail_of(cols(self.log)[0]), {})
        self.assertEqual(T.detail_of(cols(self.log)[2]), {"secs": "42"})
        self.assertEqual(T.detail_of(cols(self.log)[3]), {"secs": "42"})
        with mock.patch.object(timing_rows, "PENDING", {}):
            self.assertEqual(timing_rows.marks("ready", "tests", "ok"), ("", ""))


if __name__ == "__main__":
    unittest.main()
