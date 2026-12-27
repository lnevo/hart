from __future__ import annotations

import contextlib
import fcntl
import io
import sys
import tempfile
import unittest
from collections.abc import Callable
from pathlib import Path

sys.path[:0] = [
    str(p / "tools/hartlib/src") for p in Path(__file__).resolve().parents if (p / "tools/hartlib/src").is_dir()
][:1] or sys.exit(f"no tools/hartlib/src above {__file__}")
import hartlib.root  # noqa: E402

hartlib.root.use("factory/agent")
import triage_gate as gate  # noqa: E402
from capacity import Clock  # noqa: E402


class FakeClock:
    def __init__(self) -> None:
        self.now, self.slept = 0.0, list[float]()

    def sleep(self, s: float) -> None:
        self.slept.append(s)
        self.now += s

    def clock(self) -> Clock:
        return Clock(self.sleep, lambda: self.now)


def make_cap(
    fake: FakeClock, counts: Callable[[], int], budget: float = 60, shared: Path | None = None
) -> gate.SessionCap:
    return gate.SessionCap(10, counts, clock=fake.clock(), waits=gate.CapWaits(15, 0, budget), shared=shared)


class Gate(unittest.TestCase):
    def setUp(self) -> None:
        quiet = contextlib.redirect_stdout(io.StringIO())
        quiet.__enter__()
        self.addCleanup(quiet.__exit__, None, None, None)
        self.fake = FakeClock()

    def test_the_cap_wait_sleeps_no_further_than_the_allowance(self) -> None:
        # why: a full 15 s poll after 15 s of a 20 s allowance waited 30 s
        cap = make_cap(self.fake, lambda: 12)
        self.assertEqual(cap.wait("f", 20), (False, 20))
        self.assertEqual(self.fake.slept, [15, 5])

    def test_launch_runs_once_the_cap_is_free_and_under_the_shared_lock(self) -> None:
        counts = iter([12, 9])
        with tempfile.TemporaryDirectory() as tmp:
            lock = Path(tmp) / "start.lock"
            cap = make_cap(self.fake, lambda: next(counts), shared=lock)
            locked: list[bool] = []

            def launch() -> None:
                with open(lock, "a") as other:
                    try:
                        fcntl.flock(other, fcntl.LOCK_EX | fcntl.LOCK_NB)
                        locked.append(False)
                    except BlockingIOError:
                        locked.append(True)

            self.assertEqual(cap.admit("f", launch), gate.Admission(True, 0, 15))
        self.assertEqual((locked, cap.spent), ([True], 15))

    def test_verifying_time_is_not_charged_and_a_spent_budget_launches_nothing(self) -> None:
        busy = iter([0, 12, 12, 12, 12])
        cap = make_cap(self.fake, lambda: next(busy), budget=45)
        launched: list[str] = []
        self.assertTrue(cap.admit("a", lambda: launched.append("a")).free)
        self.fake.now += 1800
        self.assertEqual(cap.admit("b", lambda: launched.append("b")), gate.Admission(False, 0, 45))
        self.assertEqual(cap.admit("c", lambda: launched.append("c")), gate.Admission(False))
        self.assertEqual((launched, cap.spent, self.fake.slept), (["a"], 45, [15, 15, 15]))
        self.assertEqual(
            cap.gave_up(gate.Admission(False, 0, 45)),
            "waited 45 s at the capacity ceiling of 10 Claude processes; the run's starts waited 45 s of the 45 s allowed",
        )

    def test_an_unreadable_process_list_is_not_called_a_ceiling(self) -> None:
        cap = make_cap(self.fake, lambda: None, budget=30)
        given = cap.admit("a", self.fail)
        self.assertEqual(given, gate.Admission(False, 0, 30, True))
        self.assertEqual(
            cap.gave_up(given),
            "waited 30 s with the process list unreadable, cap 10; the run's starts waited 30 s of the 30 s allowed",
        )
        busy = make_cap(self.fake, lambda: 10, budget=30)
        self.assertIn("at the capacity ceiling of 10 Claude processes", busy.gave_up(busy.admit("b", self.fail)))

    def test_a_queue_that_outlasts_the_budget_gives_up_at_the_budget(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            lock = Path(tmp) / "start.lock"
            cap = make_cap(self.fake, lambda: 0, budget=20, shared=lock)
            with gate.held(lock):
                self.assertEqual(cap.admit("f", self.fail), gate.Admission(False, 20))
        self.assertEqual((self.fake.slept, cap.spent), ([15, 5], 20))


if __name__ == "__main__":
    unittest.main()
