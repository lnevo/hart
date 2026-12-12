from __future__ import annotations

import io
import os
import sys
import unittest
from pathlib import Path
from unittest import mock

sys.path[:0] = [
    str(p / "tools/hartlib/src") for p in Path(__file__).resolve().parents if (p / "tools/hartlib/src").is_dir()
][:1] or sys.exit(f"no tools/hartlib/src above {__file__}")
import hartlib.root  # noqa: E402

hartlib.root.use("factory/agent")
import capacity  # noqa: E402
import claude_busy  # noqa: E402

Count = claude_busy.ClaudeCount


def ps(*rows: tuple[int, int, str, str]) -> str:
    return "".join(f"{pid:>6} {ppid:>6} {time:>11} {name}\n" for pid, ppid, time, name in rows)


# why: 100 is the asking session (me = 150 under it); 200 idle, 300 busy itself, 400 busy through a child tool
BEFORE = ps(
    (100, 1, "5:00.00", "claude"),
    (150, 100, "0:00.10", "/bin/bash"),
    (200, 1, "42:44.03", "/usr/local/bin/claude"),
    (300, 1, "1-02:03:04.50", "claude"),
    (400, 1, "0:30.00", "claude"),
    (410, 400, "0:01.00", "node"),
)


class Parse(unittest.TestCase):
    def test_ps_times_parse_with_days_hours_and_fractions(self) -> None:
        for text, want in (("0:01.50", 1.5), ("42:44.03", 2564.03), ("1:00:00", 3600.0), ("1-02:03:04.50", 93784.5)):
            self.assertAlmostEqual(claude_busy.cpu_seconds(text), want, msg=text)
        self.assertIsNone(claude_busy.cpu_seconds("n/a"))

    def test_bad_lines_are_skipped(self) -> None:
        rows = claude_busy.parse("garbage\n12 x 0:01.00 claude\n7 1 ?? claude\n8 1 0:02.00 claude\n")
        self.assertEqual(list(rows), [8])


class Busy(unittest.TestCase):
    def after(self, idle: str = "42:44.05", busy: str = "1-02:03:05.00", child: str = "0:03.00") -> str:
        return ps(
            (100, 1, "5:01.00", "claude"),
            (150, 100, "0:00.20", "/bin/bash"),
            (200, 1, idle, "/usr/local/bin/claude"),
            (300, 1, busy, "claude"),
            (400, 1, "0:30.01", "claude"),
            (410, 400, child, "node"),
        )

    def test_idle_sessions_are_running_but_not_busy(self) -> None:
        self.assertEqual(claude_busy.count(BEFORE, self.after(), 2.0, me=150), Count(busy=2, running=3))

    def test_a_session_counts_busy_from_its_own_cpu_or_its_tools(self) -> None:
        quiet = self.after(busy="1-02:03:04.55", child="0:01.05")
        self.assertEqual(claude_busy.count(BEFORE, quiet, 2.0, me=150), Count(busy=0, running=3))
        tool_only = self.after(busy="1-02:03:04.55", child="0:01.20")
        self.assertEqual(claude_busy.count(BEFORE, tool_only, 2.0, me=150).busy, 1)

    def test_the_threshold_is_five_percent_of_a_core_over_the_window(self) -> None:
        at = self.after(idle="42:44.13", busy="1-02:03:04.50", child="0:01.00")
        under = self.after(idle="42:44.12", busy="1-02:03:04.50", child="0:01.00")
        self.assertEqual(claude_busy.count(BEFORE, at, 2.0, me=150).busy, 1)
        self.assertEqual(claude_busy.count(BEFORE, under, 2.0, me=150).busy, 0)

    def test_a_process_new_in_the_window_counts_its_whole_time(self) -> None:
        after = self.after(busy="1-02:03:04.50", child="0:01.00") + ps((500, 1, "0:00.40", "claude"))
        self.assertEqual(claude_busy.count(BEFORE, after, 2.0, me=150), Count(busy=1, running=4))
        tool = self.after(busy="1-02:03:04.50", child="0:01.00") + ps((420, 400, "0:00.30", "python3"))
        self.assertEqual(claude_busy.count(BEFORE, tool, 2.0, me=150).busy, 1)

    def test_a_reused_pid_or_an_exited_child_does_not_go_negative(self) -> None:
        exited = ps((100, 1, "5:00.00", "claude"), (150, 100, "0:00.10", "bash"), (400, 1, "0:30.00", "claude"))
        self.assertEqual(claude_busy.count(BEFORE, exited, 2.0, me=150), Count(busy=0, running=1))

    def test_a_failed_read_returns_none_and_two_reads_wait_the_window(self) -> None:
        reads = iter([BEFORE, self.after()])
        slept: list[float] = []
        got = claude_busy.sample(lambda: next(reads), slept.append, window=3.0, me=150)
        self.assertEqual((got, slept), (Count(2, 3), [3.0]))
        self.assertIsNone(claude_busy.sample(lambda: None, slept.append, me=150))
        second = iter([BEFORE, None])
        self.assertIsNone(claude_busy.sample(lambda: next(second), slept.append, me=150))


def snapshot(seen: claude_busy.ClaudeCount | None, load1: float = 1.0) -> capacity.Snapshot:
    with mock.patch.dict(os.environ, {"HART_CORES": "8", "HART_MAX_AGENTS": "8", "HART_HEAVY_SLOTS": "1"}):
        with mock.patch.object(capacity, "heavy_busy", return_value=0):
            return capacity.snapshot(load=lambda: (load1, load1, load1), claude=lambda: seen)


class Ceiling(unittest.TestCase):
    def test_idle_sessions_do_not_fill_the_ceiling(self) -> None:
        go, line = snapshot(Count(busy=1, running=8)).can("edit")
        self.assertTrue(go, line)
        self.assertIn("1 of 8 Claude busy (8 running)", line)

    def test_eight_busy_sessions_hold_at_the_ceiling(self) -> None:
        go, line = snapshot(Count(busy=8, running=9)).can("light")
        self.assertFalse(go)
        self.assertIn("8 busy Claude processes at the ceiling of 8", line)

    def test_the_load_limit_holds_with_no_session_busy(self) -> None:
        go, line = snapshot(Count(busy=0, running=8), load1=7.8).can("edit")
        self.assertFalse(go)
        self.assertIn("load leaves 0.2 of 8 cores", line)

    def test_an_unread_process_list_holds_at_the_ceiling(self) -> None:
        snap = snapshot(None)
        self.assertEqual((snap.free_light, snap.claude), (0, 8))
        go, line = snap.can("light")
        self.assertFalse(go)
        self.assertIn("Claude processes not read; held at the ceiling of 8", line)

    def test_the_cli_keeps_its_exit_codes(self) -> None:
        for seen, code in ((Count(0, 8), capacity.EXIT_GO), (Count(8, 8), capacity.EXIT_HOLD)):
            with mock.patch.object(capacity, "snapshot", return_value=snapshot(seen)):
                self.assertEqual(capacity.main(["--can", "edit"], io.StringIO()), code)

    def test_wait_goes_once_sessions_turn_idle(self) -> None:
        seen = iter([Count(8, 8), Count(8, 8), Count(3, 8)])
        slept: list[float] = []
        clock = capacity.Clock(slept.append, lambda: len(slept) * 30.0)
        go, line = capacity.wait_for("edit", 600, snap=lambda: snapshot(next(seen)), clock=clock, say=lambda _: None)
        self.assertTrue(go, line)
        self.assertEqual(len(slept), 2)


if __name__ == "__main__":
    unittest.main()
