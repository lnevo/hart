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


def snap(load1: float, cores: int = 8, busy: int = 0, busy_load: float | None = None) -> capacity.Snapshot:
    return capacity.Snapshot(
        cores=cores,
        load1=load1,
        load5=load1,
        claude=0,
        max_agents=cores,
        heavy_slots=1,
        heavy_busy=busy,
        busy_load=busy_load,
    )


def box(state: str = "up", busy: int = 0) -> capacity.Remote:
    return capacity.Remote(state, 2, busy, 8, "box.example")  # type: ignore[arg-type]


def no_box() -> capacity.Remote:
    raise AssertionError("the box was probed")


class Busy(unittest.TestCase):
    def test_busy_starts_over_three_eighths_of_the_cores(self) -> None:
        self.assertEqual((snap(0, cores=8).busy_at, snap(0, cores=16).busy_at), (3.0, 6.0))
        self.assertFalse(snap(3.0).busy)
        self.assertTrue(snap(3.1).busy)

    def test_no_heavy_room_is_busy_at_any_load(self) -> None:
        self.assertTrue(snap(0.0, busy=1).busy)

    def test_a_set_hart_busy_load_is_the_whole_test(self) -> None:
        self.assertFalse(snap(0.0, busy=1, busy_load=100.0).busy)
        self.assertFalse(snap(5.0, busy_load=100.0).busy)
        self.assertEqual(snap(5.0, busy_load=100.0).free_heavy, 0)
        self.assertTrue(snap(2.5, busy_load=2.0).busy)
        self.assertFalse(snap(0.0, busy=1, busy_load=0.0).busy)

    def test_hart_busy_load_sets_the_threshold_and_bad_values_keep_the_default(self) -> None:
        for raw, want in (("5", 5.0), ("0", 0.0), ("x", 3.0), ("-1", 3.0), ("nan", 3.0), ("inf", 3.0), ("", 3.0)):
            with mock.patch.dict(os.environ, {"HART_BUSY_LOAD": raw, "HART_CORES": "8", "HART_HEAVY_SLOTS": "1"}):
                got = capacity.snapshot(
                    load=lambda: (1.0, 1.0, 1.0), claude=lambda: capacity.claude_busy.ClaudeCount(0, 0)
                ).busy_at
            self.assertEqual(got, want, raw)

    def test_the_threshold_shows_in_the_status_line(self) -> None:
        self.assertIn("(busy over 3)", snap(1.0).describe())


class CanHeavy(unittest.TestCase):
    def test_a_quiet_mac_says_go_on_the_mac_without_probing_the_box(self) -> None:
        go, line = capacity.heavy_can(snap(2.0), no_box)
        self.assertTrue(go)
        self.assertTrue(line.startswith("go: 1 heavy slot(s) free") and line.endswith("runs on the Mac"), line)

    def test_a_full_mac_and_a_free_windows_slot_say_go_naming_windows(self) -> None:
        go, line = capacity.heavy_can(snap(7.0), box)
        self.assertTrue(go)
        self.assertTrue(line.startswith("go: runs on Windows (2 remote slot(s) free"), line)
        self.assertIn("only runs on the Mac: hold", line)

    def test_a_busy_mac_with_room_names_windows_too(self) -> None:
        go, line = capacity.heavy_can(snap(3.5), box)
        self.assertTrue(go)
        self.assertIn("runs on Windows", line)
        self.assertIn("only runs on the Mac: go", line)

    def test_no_free_windows_slot_leaves_the_mac_answer(self) -> None:
        for remote in (box(busy=2), box("unreachable"), box("operating"), box("unset")):
            go, line = capacity.heavy_can(snap(7.0), lambda r=remote: r)
            self.assertFalse(go)
            self.assertTrue(line.startswith("hold: load leaves") and "no free Windows slot" in line, line)

    def test_the_cli_exits_go_on_windows_and_wait_takes_the_box_too(self) -> None:
        with (
            mock.patch.object(capacity, "snapshot", return_value=snap(7.0)),
            mock.patch.object(capacity, "remote_snapshot", return_value=box()),
        ):
            out = io.StringIO()
            self.assertEqual(capacity.main(["--can", "heavy"], out), capacity.EXIT_GO)
            self.assertIn("go: runs on Windows", out.getvalue())
            go, line = capacity.wait_for("heavy", 60, snap=lambda: snap(7.0), say=lambda _: None)
            self.assertTrue(go, line)
        with mock.patch.object(capacity, "remote_snapshot", return_value=box(busy=2)):
            slept: list[float] = []
            go, _ = capacity.wait_for(
                "heavy", 60, snap=lambda: snap(7.0), clock=capacity.Clock(slept.append, lambda: 0.0 + len(slept) * 30)
            )
            self.assertFalse(go)


class HostMac(unittest.TestCase):
    def test_host_mac_holds_while_windows_is_free_and_the_mac_slot_is_busy(self) -> None:
        go, line = capacity.heavy_can(snap(7.0), no_box, "mac")
        self.assertFalse(go)
        self.assertIn("HOST=mac", line)
        self.assertFalse(capacity.heavy_can(snap(0.0, busy=1), no_box, "mac")[0])

    def test_host_mac_goes_when_the_mac_slot_is_free(self) -> None:
        self.assertTrue(capacity.heavy_can(snap(3.5), no_box, "mac")[0])

    def test_no_host_keeps_the_windows_go(self) -> None:
        self.assertTrue(capacity.heavy_can(snap(7.0), box, None)[0])

    def test_the_cli_and_wait_follow_host_mac(self) -> None:
        with (
            mock.patch.object(capacity, "snapshot", return_value=snap(7.0)),
            mock.patch.object(capacity, "remote_snapshot", return_value=box()),
        ):
            out = io.StringIO()
            self.assertEqual(capacity.main(["--can", "heavy", "--host", "mac"], out), capacity.EXIT_HOLD)
            self.assertNotIn("windows", out.getvalue())
            slept: list[float] = []
            clock = capacity.Clock(slept.append, lambda: 0.0 + len(slept) * 30)
            go, _ = capacity.wait_for("mac-heavy", 60, snap=lambda: snap(7.0), clock=clock)
            self.assertFalse(go)

    def test_a_bad_host_errors(self) -> None:
        for argv in (["--can", "heavy", "--host", "linux"], ["--can", "edit", "--host", "mac"], ["--host", "mac"]):
            with self.assertRaises(SystemExit) as caught, mock.patch.object(sys, "stderr", io.StringIO()):
                capacity.main(argv, io.StringIO())
            self.assertEqual(caught.exception.code, 2)


if __name__ == "__main__":
    unittest.main()
