"""The change-path rows (factory/agent/flow_rows.py, worktrees.py new, golden_warm.py): wiki/pipelines/factory-status.md."""

from __future__ import annotations

import io
import os
import subprocess
import sys
import tempfile
import time
import unittest
from contextlib import redirect_stdout
from pathlib import Path
from types import SimpleNamespace
from unittest import mock

sys.path[:0] = [
    str(p / "tools/hartlib/src") for p in Path(__file__).resolve().parents if (p / "tools/hartlib/src").is_dir()
][:1] or sys.exit(f"no tools/hartlib/src above {__file__}")
import hartlib.root  # noqa: E402

hartlib.root.use("factory/agent", "factory/pipeline")
import events  # noqa: E402
import flow_rows as F  # noqa: E402
import golden_warm as W  # noqa: E402
import holds  # noqa: E402
import lanes  # noqa: E402
import run_progress as P  # noqa: E402
import timings  # noqa: E402
import worktrees as WT  # noqa: E402


def stamp(ago: float) -> str:
    return time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime(time.time() - ago))


def setUpModule() -> None:
    # why: rows end with host=<this machine> otherwise (run_progress.host); these tests compare whole rows and details
    pin = mock.patch.dict(os.environ, {"HART_TIMINGS_HOST": ""})
    pin.start()
    unittest.addModuleCleanup(pin.stop)


class Case(unittest.TestCase):
    def setUp(self) -> None:
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.tmp = Path(tmp.name)
        self.log = self.tmp / "timings.tsv"
        env = {
            P.LOG_ENV: str(self.log),
            "HART_EVENTS_DIR": str(self.tmp / "events"),
            holds.HOLDS_ENV: str(self.tmp / "holds"),
            holds.SESSIONS_ENV: str(self.tmp / "sessions"),
        }
        patch = mock.patch.dict(os.environ, env)
        patch.start()
        self.addCleanup(patch.stop)
        P.PENDING.clear()

    def rows(self, runner: str) -> list[list[str]]:
        text = self.log.read_text(encoding="utf-8") if self.log.exists() else ""
        return [r.split("\t") for r in text.splitlines() if r.split("\t")[1] == runner]

    def seed(self, *rows: str) -> None:
        self.log.write_text("".join(f"{r}\n" for r in rows), encoding="utf-8")

    def words(self, row: list[str]) -> dict[str, str]:
        return P.detail_words(row)


class Review(Case):
    def test_a_review_start_and_end_note_write_rows_paired_by_project_and_lane(self) -> None:
        self.seed(
            f"{stamp(300)}\treview\tstart\t0\tok\t\thart\t\t\t\tproject=unowned lane=U-9",
            f"{stamp(120)}\treview\tstart\t0\tok\t\thart\t\t\t\tproject=unowned lane=U-7",
        )
        lanes.post_note(lanes.Note("review done, fix round next", "unowned", "U-9", "", "", "", "", ""))
        end = self.rows("review")[-1]
        self.assertEqual((end[2], end[4]), ("end", "ok"))
        self.assertAlmostEqual(int(end[3]), 300, delta=5)
        self.assertEqual(self.words(end)["next"], "fix")
        self.assertEqual(self.words(end)["lane"], "U-9")

    def test_review_started_writes_a_start_row(self) -> None:
        lanes.post_note(lanes.Note("review started", "unowned", "U-5", "+20m", "", "", "", ""))
        row = self.rows("review")[-1]
        self.assertEqual((row[2], row[3], row[4]), ("start", "0", "ok"))
        self.assertEqual(self.words(row), {"project": "unowned", "lane": "U-5"})

    def test_each_end_word_and_a_missing_start(self) -> None:
        for text, word in (
            ("review done, apply round next", "apply"),
            ("review done, waits on check", "check"),
            ("review done", "other"),
        ):
            F.review_mark(text, "p", "L1")
            row = self.rows("review")[-1]
            self.assertEqual((self.words(row)["next"], self.words(row)["start"], row[3]), (word, "none", "0"))

    def test_other_notes_and_notes_with_no_lane_write_nothing(self) -> None:
        F.review_mark("build started", "p", "L1")
        F.review_mark("review started", "p", "")
        self.assertEqual(self.rows("review"), [])


class Deploy(Case):
    def live_pid(self) -> int:
        proc = subprocess.Popen(["sleep", "60"])
        self.addCleanup(proc.wait)
        self.addCleanup(proc.kill)
        return proc.pid

    def test_taking_the_lock_writes_a_start_row_and_the_deploy_event_the_end_row(self) -> None:
        pid = self.live_pid()
        self.assertEqual(holds.deploy_take(pid, "site deploy", "/x", 0), 0)
        start = self.rows("deploy")[-1]
        self.assertEqual((start[2], self.words(start)["what"]), ("start", "site"))
        events.main(["deploy", "website deploy exit 0", "host=website", "exit=0", "commit=abcdef1234567890"])
        end = self.rows("deploy")[-1]
        self.assertEqual((end[2], end[4]), ("site", "ok"))
        self.assertEqual(self.words(end)["start"], start[0])
        self.assertEqual(self.words(end)["commit"], "abcdef123456")

    def test_a_failed_layout_deploy_takes_its_seconds_from_the_newest_start(self) -> None:
        self.seed(
            f"{stamp(900)}\tdeploy\tstart\t0\tok\t\thart\t\t\t\twhat=site pid=1",
            f"{stamp(400)}\tdeploy\tstart\t0\tok\t\thart\t\t\t\twhat=layout pid=2",
        )
        F.deploy_end({"host": "pi+win", "exit": 1, "commit": "c"})
        end = self.rows("deploy")[-1]
        self.assertEqual((end[2], end[4], self.words(end)["what"]), ("pi-win", "failed", "layout"))
        self.assertAlmostEqual(int(end[3]), 400, delta=5)

    def test_an_end_with_no_open_start_says_start_none(self) -> None:
        self.seed(f"{stamp(60)}\tdeploy\tpi\t50\tok\t\thart\t\t\t\thost=pi")
        F.deploy_end({"host": "pi", "exit": 0})
        end = self.rows("deploy")[-1]
        self.assertEqual((end[3], self.words(end)["start"], self.words(end)["what"]), ("0", "none", "none"))

    def test_a_refused_lock_writes_no_row(self) -> None:
        self.assertEqual(holds.deploy_take(self.live_pid(), "site deploy", "/x", 0), 0)
        with mock.patch("sys.stderr", io.StringIO()):
            self.assertEqual(holds.deploy_take(self.live_pid(), "layout deploy", "/y", 0), holds.HELD)
        self.assertEqual([self.words(r)["what"] for r in self.rows("deploy")], ["site"])

    def test_a_unit_run_with_events_off_writes_none(self) -> None:
        with mock.patch.dict(os.environ, {"HART_EVENTS_DIR": "off"}):
            F.deploy_start("site deploy", 1)
            F.deploy_end({"host": "website", "exit": 0})
            F.review_mark("review started", "p", "L1")
            with F.timed("wt", "created", "topic=t"):
                pass
        self.assertFalse(self.log.exists())


class Worktree(Case):
    def test_make_wt_writes_a_created_row_with_topic_and_lane(self) -> None:
        with (
            mock.patch.object(WT, "new", return_value="/x/t"),
            mock.patch.object(WT, "record_new"),
            redirect_stdout(io.StringIO()),
        ):
            self.assertEqual(WT.main(["new", "t", "--project", "code-sweep", "--lane", "S6"]), 0)
        row = self.rows("wt")[-1]
        self.assertEqual((row[2], row[4]), ("created", "ok"))
        self.assertEqual(self.words(row), {"topic": "t", "project": "code-sweep", "lane": "S6"})

    def test_a_worktree_that_could_not_be_made_writes_a_failed_row(self) -> None:
        with mock.patch.object(WT, "new", side_effect=WT.WorktreeError("there")), mock.patch("sys.stderr"):
            self.assertEqual(WT.main(["new", "t"]), 1)
        self.assertEqual([(r[4], self.words(r)) for r in self.rows("wt")], [("failed", {"topic": "t"})])


class GoldenWarm(Case):
    def test_a_cached_tip_writes_one_hit_row_per_commit(self) -> None:
        commit = "1234567890abcdef"
        gold = SimpleNamespace(has_contract=lambda *_a: True, all_ok=lambda _e: True, entry=lambda *_a: None)
        gate = SimpleNamespace(cache=None, engine=())
        for _ in range(3):
            self.assertIn("already cached", W.not_needed(self.tmp, commit, gate, gold))  # type: ignore[arg-type]
        rows = self.rows(W.RUNNER)
        self.assertEqual(
            [(r[2], r[3], r[5], self.words(r)["commit"]) for r in rows], [("build", "0", "hit", commit[:12])]
        )

    def test_a_built_row_reads_back_with_its_mode(self) -> None:
        P.note("build", "built", "commit=abc", runner=W.RUNNER)
        P.record(W.RUNNER, "build", 92, "ok")
        line = self.log.read_text(encoding="utf-8").splitlines()[-1]
        self.assertEqual(line.split("\t")[5], "built")
        self.assertIn("built", timings.MODES)


class LastRow(Case):
    def test_the_newest_matching_row_or_none(self) -> None:
        self.seed("x\treview\tstart\t0\tok\t\th\t\t\t\tlane=A", "y\treview\tstart\t0\tok\t\th\t\t\t\tlane=B", "bad")
        self.assertEqual(P.last_row("review", "start", lane="A")[0], "x")
        self.assertEqual(P.last_row("review")[0], "y")
        self.assertEqual(P.last_row("review", lane="C"), [])
        self.assertIsNone(P.seconds_since("not a time"))

    def test_an_unreadable_or_off_log_reads_as_none(self) -> None:
        self.assertEqual(P.last_row("review"), [])
        with mock.patch.dict(os.environ, {P.LOG_ENV: ""}):
            self.assertEqual(P.last_row("review"), [])


if __name__ == "__main__":
    unittest.main()
