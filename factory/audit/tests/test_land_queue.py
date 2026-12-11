"""make land's queue on land_case.py's fake GitHub (wiki/projects/process-reset.md, P-L38)."""

from __future__ import annotations

import contextlib
import io
import shutil
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path
from typing import Any

sys.path[:0] = [
    str(p / "tools/hartlib/src") for p in Path(__file__).resolve().parents if (p / "tools/hartlib/src").is_dir()
][:1] or sys.exit(f"no tools/hartlib/src above {__file__}")
import hartlib.root  # noqa: E402

hartlib.root.use("factory/audit/tests")
import land_case as T  # noqa: E402

import land_queue as LQ  # noqa: E402

ME = 4242


def setUpModule() -> None:
    T.ENV.start()


def tearDownModule() -> None:
    T.ENV.stop()


class Lane:
    def __init__(self, *pids: int) -> None:
        self.pids = set(pids) | {ME}

    def __call__(self, pid: int) -> bool:
        return pid in self.pids


class QueueFile(unittest.TestCase):
    def setUp(self) -> None:
        self.dir = Path(tempfile.mkdtemp())
        self.addCleanup(shutil.rmtree, self.dir, True)

    def test_order_is_the_order_landings_started(self) -> None:
        q = LQ.Queue(self.dir, alive=Lane(1, 2, 3))
        for pr, pid in ((10, 1), (11, 2), (12, 3)):
            q.join(pr, pid)
        self.assertEqual(q.ahead(10), [])
        self.assertEqual(q.ahead(12), [10, 11])
        q.leave(10, 1)
        self.assertEqual(q.ahead(12), [11])
        self.assertEqual(q.ahead(99), [], "a PR not in line waits for nobody")

    def test_a_second_join_keeps_the_place(self) -> None:
        q = LQ.Queue(self.dir, alive=Lane(1, 2, 5))
        q.join(10, 1)
        q.join(11, 2)
        q.join(10, 5)
        self.assertEqual(q.ahead(11), [10])
        q.leave(10, 1)
        self.assertEqual(q.ahead(11), [10], "another job's entry for the same PR stays")

    def test_a_crashed_job_leaves_the_line(self) -> None:
        alive = Lane(1, 2)
        q = LQ.Queue(self.dir, alive=alive)
        q.join(10, 1)
        q.join(11, 2)
        alive.pids.discard(1)
        self.assertEqual(q.ahead(11), [])
        self.assertEqual([(e.pr, e.pid) for e in q.dropped], [(10, 1)])
        self.assertNotIn('"pr": 10', (self.dir / "queue.json").read_text())

    def test_a_waiting_job_whose_entry_vanished_joins_again_at_the_back(self) -> None:
        q = LQ.Queue(self.dir, alive=Lane(1, 2, 5))
        q.join(10, 1)
        q.join(11, 2)
        q.join(11, 5)  # why: a second job for #11 takes the entry, then its leave removes #11 from the line
        q.leave(11, 5)
        self.assertEqual(q.turn(11, 2), ([10], True))
        self.assertEqual(q.turn(11, 2), ([10], False))
        (self.dir / "queue.json").unlink()
        self.assertEqual(q.turn(11, 2), ([], True))

    def test_a_reused_pid_that_joins_for_another_pr_drops_the_dead_jobs_entry(self) -> None:
        q = LQ.Queue(self.dir, alive=Lane(5000))
        q.join(10, 5000)  # why: #10's job died and PID 5000 now runs land.py for #11
        q.join(11, 5000)
        self.assertEqual(q.ahead(11), [])
        self.assertEqual([(e.pr, e.pid) for e in q.dropped], [(10, 5000)])
        self.assertEqual([(e.pr, e.pid) for e in q.read()], [(11, 5000)])

    def test_an_unreadable_queue_file_is_an_error(self) -> None:
        (self.dir / "queue.json").write_text("{not json")
        with self.assertRaisesRegex(LQ.QueueError, "cannot be read"):
            LQ.Queue(self.dir).ahead(10)

    def test_runs_land_needs_the_land_command(self) -> None:
        proc = subprocess.Popen([sys.executable, "-c", "import time; time.sleep(60)", "land.py"])
        other = subprocess.Popen([sys.executable, "-c", "import time; time.sleep(60)", "other.py"])
        for p in (proc, other):
            self.addCleanup(p.wait)
            self.addCleanup(p.kill)
        self.assertTrue(LQ.runs_land(proc.pid))
        self.assertFalse(LQ.runs_land(other.pid), "a reused PID is not the land job")
        self.assertFalse(LQ.runs_land(999999))

    def test_waiting_line(self) -> None:
        self.assertEqual(LQ.waiting_line([7]), "waiting: 2nd in line behind #7")
        self.assertEqual(LQ.waiting_line([7, 8]), "waiting: 3rd in line behind #7, #8")
        self.assertEqual(
            [LQ.ordinal(n) for n in (1, 4, 11, 12, 13, 21, 22, 112)], "1st 4th 11th 12th 13th 21st 22nd 112th".split()
        )


class Turns(unittest.TestCase):
    def setUp(self) -> None:
        self.dir = Path(tempfile.mkdtemp())
        self.addCleanup(shutil.rmtree, self.dir, True)
        self.alive = Lane(1, 2)
        self.queue = LQ.Queue(self.dir, alive=self.alive)

    def land(self, gh: T.FakeGitHub, on_sleep: Any = None) -> tuple[int, str, Any]:
        lander = T.lander(gh, queue=self.queue, pid=ME)
        plain = lander.sleep

        def sleep(seconds: float) -> None:
            plain(seconds)
            if on_sleep is not None:
                on_sleep(lander)

        lander.sleep = sleep
        buf = io.StringIO()
        with contextlib.redirect_stdout(buf):
            code = lander.land(12, watch_main=False)
        return code, buf.getvalue(), lander

    def test_alone_in_line_the_output_is_as_before(self) -> None:
        code, out, _ = self.land(T.FakeGitHub())
        plain_code, plain_out = T.land(T.FakeGitHub(), watch_main=False)
        self.assertEqual((code, out), (plain_code, plain_out))
        self.assertEqual(self.queue.ahead(12), [])
        self.assertEqual(self.queue.read(), [], "the PR leaves the line once merged")

    def test_it_waits_unarmed_then_goes_when_the_one_ahead_ends(self) -> None:
        self.queue.join(7, 1)
        self.queue.join(8, 2)
        gh = T.FakeGitHub()
        seen: list[int] = []

        def on_sleep(lander: Any) -> None:
            seen.append(len(seen))
            if len(seen) > 4:
                return
            self.assertIsNone(gh.merge_call(), "nothing is armed while it waits")
            self.assertFalse(any(c[:2] == ["pr", "update-branch"] for c in gh.calls), "nor updated")
            if len(seen) == 2:
                self.queue.leave(7, 1)
            if len(seen) == 4:
                self.alive.pids.discard(2)

        code, out, _ = self.land(gh, on_sleep)
        self.assertEqual(code, 0, out)
        self.assertIn("#12 waiting: 3rd in line behind #7, #8", out)
        self.assertIn("#12 waiting: 2nd in line behind #8", out)
        self.assertIn("#8's land job (PID 2) is gone: it leaves the queue", out)
        self.assertIn("#12's turn", out)
        self.assertEqual(gh.merge_call(), ["pr", "merge", "12", "--auto", "--merge", "--match-head-commit", T.HEAD])
        views = [i for i, c in enumerate(gh.calls) if c[:2] == ["pr", "view"]]
        arm = gh.calls.index(gh.merge_call())
        self.assertGreaterEqual(sum(i < arm for i in views), 2, "the PR is read again after its turn")

    def test_a_lost_place_waits_behind_the_line_again(self) -> None:
        self.queue.join(7, 1)
        gh = T.FakeGitHub()
        seen: list[int] = []

        def on_sleep(lander: Any) -> None:
            seen.append(len(seen))
            if len(seen) == 1:
                self.queue.leave(12, ME)  # why: as a second job for #12 would on its way out
            if len(seen) == 3:
                self.queue.leave(7, 1)
            if len(seen) < 3:
                self.assertIsNone(gh.merge_call(), "it does not go ahead of #7")

        code, out, _ = self.land(gh, on_sleep)
        self.assertEqual(code, 0, out)
        self.assertIn("#12's place in the land queue was gone: it joins again at the back", out)
        self.assertIn("#12's turn", out)
        self.assertIsNotNone(gh.merge_call())

    def test_a_stop_gives_up_the_place(self) -> None:
        gh = T.FakeGitHub()
        gh.pr["mergeable"] = "CONFLICTING"
        code, out, _ = self.land(gh)
        self.assertEqual(code, 1, out)
        self.assertEqual(self.queue.read(), [])

    def test_closed_while_waiting_stops_it(self) -> None:
        self.queue.join(7, 1)
        gh = T.FakeGitHub()

        def on_sleep(lander: Any) -> None:
            gh.pr["state"] = "CLOSED"
            lander.clock.now += T.LAND.HEARTBEAT

        code, out, _ = self.land(gh, on_sleep)
        self.assertEqual(code, 1, out)
        self.assertIn("PR #12 is CLOSED while it waited its turn", out)
        self.assertIsNone(gh.merge_call())
        self.assertEqual(self.queue.ahead(7), [])
        self.assertEqual([e.pr for e in self.queue.read()], [7])

    def test_an_unreadable_queue_stops_before_arming(self) -> None:
        (self.dir / "queue.json").write_text("[{}]")
        code, out, _ = self.land(T.FakeGitHub())
        self.assertEqual(code, 1, out)
        self.assertIn("cannot be read", out)
        self.assertIn("Nothing was merged", out)


if __name__ == "__main__":
    unittest.main()
