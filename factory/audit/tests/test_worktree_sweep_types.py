from __future__ import annotations

import sys
import unittest
from pathlib import Path
from unittest import mock

sys.path[:0] = [
    str(p / "tools/hartlib/src") for p in Path(__file__).resolve().parents if (p / "tools/hartlib/src").is_dir()
][:1] or sys.exit(f"no tools/hartlib/src above {__file__}")
import hartlib.root  # noqa: E402

hartlib.root.use("factory/agent")
import worktree_sweep_types as T  # noqa: E402


def clock(removing: float, elapsed: float) -> T.Clock:
    c = T.Clock()
    c.removing = removing
    c.began -= elapsed
    return c


class Budget(unittest.TestCase):
    def test_spent_counts_only_removal_time_and_never_without_a_budget(self) -> None:
        self.assertFalse(T.spent(None, clock(999.0, 999.0)))
        self.assertFalse(T.spent(5.0, clock(5.0, 999.0)))
        self.assertTrue(T.spent(5.0, clock(5.1, 0.0)))

    def test_out_of_time_once_removal_is_spent_or_the_sweep_runs_past_the_slack(self) -> None:
        self.assertFalse(T.SweepRun(False, [], 5.0, clock(1.0, 1.0)).out_of_time())
        self.assertTrue(T.SweepRun(False, [], 5.0, clock(6.0, 6.0)).out_of_time())
        self.assertTrue(T.SweepRun(False, [], 5.0, clock(0.0, 5.0 + T.SUBMODULE_SLACK + 1)).out_of_time())
        self.assertFalse(T.SweepRun(False, [], 5.0, clock(0.0, 5.0 + T.SUBMODULE_SLACK - 1)).out_of_time())

    def test_a_dry_run_or_no_budget_is_never_out_of_time(self) -> None:
        late = clock(1e6, 1e6)
        self.assertFalse(T.SweepRun(True, [], 5.0, late).out_of_time())
        self.assertFalse(T.SweepRun(False, [], None, late).out_of_time())

    def test_elapsed_reads_the_monotonic_clock(self) -> None:
        with mock.patch.object(T.time, "monotonic", side_effect=[100.0, 130.0]):
            self.assertEqual(T.Clock().elapsed(), 30.0)


if __name__ == "__main__":
    unittest.main()
