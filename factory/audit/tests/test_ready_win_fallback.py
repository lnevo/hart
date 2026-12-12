from __future__ import annotations

import contextlib
import io
import json
import os
import sys
import tempfile
import unittest
from pathlib import Path
from typing import Any
from unittest import mock

sys.path[:0] = [
    str(p / "tools/hartlib/src") for p in Path(__file__).resolve().parents if (p / "tools/hartlib/src").is_dir()
][:1] or sys.exit(f"no tools/hartlib/src above {__file__}")
import hartlib.root  # noqa: E402

hartlib.root.use("factory/agent")
import events  # noqa: E402
import ready_tools  # noqa: E402

hartlib.root.use("factory/audit/tests")
from ready_case import R, ReadyCase  # noqa: E402

UNREACHABLE = "win_run.sh: could not reach the box; run the command on the Mac.\n"
PASSED = "--- unit-guards (3s)\nALL PASSED\n"


class Fallback(ReadyCase):
    def setUp(self) -> None:
        super().setUp()
        self.said: list[str] = []
        self.win: list[list[str]] = []
        self.mac: list[list[str]] = []
        self.win_text, self.win_code = PASSED, 0
        self.mac_text, self.mac_code = PASSED, 0
        self.mac_busy = ""

    def windows(self, repo: Path, argv: list[str], log: Path) -> int:
        self.win.append(list(argv))
        log.write_text(self.win_text)
        return self.win_code

    def remote(self, repo: Path, log: Path, cmd: tuple[str, ...] = ()) -> int:  # why: ReadyCase.tools passes it
        return self.windows(repo, ready_tools.win_run_argv(tuple(cmd) not in ((), (ready_tools.HEAVY_CMD,))), log)

    def mac_run(self, repo: Path, argv: list[str], log: Path) -> int:
        self.mac.append(list(argv))
        log.write_text(self.mac_text)
        return self.mac_code

    def run_ship(self, **over: Any) -> Any:
        self.change()
        made: dict[str, Any] = dict(
            say=self.said.append,
            heavy_place=lambda repo: "",
            remote_checks=self.windows,
            mac_slot=lambda: self.mac_busy,
            mac_run=self.mac_run,
        )
        made.update(over)
        return self.ship(**made)

    def unreachable_lines(self) -> list[str]:
        return [s for s in self.said if "Windows unreachable" in s and "running" in s]

    def opened(self) -> bool:
        return any(c[:2] == ["pr", "create"] for c in self.gh.calls)

    def remote_exits(self) -> list[tuple[str, int]]:
        folder = Path(os.environ["HART_EVENTS_DIR"])
        found = [json.loads(line) for f in sorted(folder.glob("*.jsonl")) for line in f.read_text().splitlines()]
        return [(e["text"], e["exit"]) for e in found if e["kind"] == "remote" and e.get("branch")]


class HeavyJobs(Fallback):
    def setUp(self) -> None:
        super().setUp()
        self.gate = "github: nothing private"

    def test_reachable_windows_runs_there_and_never_on_the_mac(self) -> None:
        shipped = self.run_ship()
        self.assertEqual(len(self.win), 1)
        self.assertTrue(self.win[0][0].endswith("tools/hosts/win_run.sh"), self.win)
        self.assertEqual(self.win[0][-1], ready_tools.HEAVY_CMD)
        self.assertEqual(([], []), (self.mac, self.unreachable_lines()))
        self.assertIn(R.ci_skip_line(True), self.said)
        self.assertFalse(shipped.log.name.endswith("-mac.log"))

    def test_unreachable_windows_runs_on_the_mac_with_one_line(self) -> None:
        self.win_text, self.win_code = UNREACHABLE, 3
        shipped = self.run_ship()
        self.assertEqual(self.mac, [[ready_tools.HEAVY_CMD]])
        lines = self.unreachable_lines()
        self.assertEqual(len(lines), 1, self.said)
        self.assertIn("the unit and panels jobs: Windows unreachable: could not reach the box;", lines[0])
        self.assertTrue(shipped.log.name.endswith("-mac.log"))
        self.assertIn(R.ci_skip_line(True), self.said)
        self.assertTrue(self.opened())

    def test_a_test_failure_on_windows_is_not_run_again_on_the_mac(self) -> None:
        self.win_text, self.win_code = "--- unit-portal FAILED (2s)\n", 1
        with self.assertRaisesRegex(R.ReadyError, "on Windows did not end ALL PASSED.*unit-portal"):
            self.run_ship()
        self.assertEqual(self.mac, [])
        self.assertFalse(self.opened())

    def test_exit_three_with_a_failed_job_is_a_failure_not_a_fallback(self) -> None:
        self.win_text, self.win_code = UNREACHABLE + "--- unit-a FAILED (1s)\n", 3
        with self.assertRaises(R.ReadyError):
            self.run_ship()
        self.assertEqual(self.mac, [])

    def test_unreachable_with_no_mac_heavy_slot_names_the_job_as_skipped(self) -> None:
        self.win_text, self.win_code = UNREACHABLE, 3
        self.mac_busy = "hold: all 1 heavy slot(s) taken"
        shipped = self.run_ship()
        self.assertEqual(self.mac, [])
        self.assertIsNone(shipped.log)
        line = next(s for s in self.said if s.startswith("CI checks make ready skipped"))
        self.assertIn("not run on Windows: Windows unreachable: could not reach the box; no Mac heavy slot", line)
        self.assertIn("unit-*", line)
        self.assertEqual(self.unreachable_lines(), [])

    def test_unreachable_with_no_slot_probe_is_a_skip_too(self) -> None:
        self.win_text, self.win_code = UNREACHABLE, 3
        shipped = self.run_ship(mac_slot=None)
        self.assertEqual((self.mac, shipped.log), ([], None))
        self.assertTrue(any("no Mac heavy slot probe" in s for s in self.said), self.said)

    def test_a_failure_on_the_mac_stops_make_ready(self) -> None:
        self.win_text, self.win_code = UNREACHABLE, 3
        self.mac_text, self.mac_code = "--- unit-b FAILED (1s)\n", 1
        with self.assertRaisesRegex(R.ReadyError, "on the Mac did not end ALL PASSED.*unit-b.*-mac.log"):
            self.run_ship()
        self.assertFalse(self.opened())

    def test_each_windows_run_logs_the_remote_event_with_its_exit(self) -> None:
        self.run_ship()
        self.assertEqual(self.remote_exits(), [("make remote exit 0", 0)])

    def test_a_test_failure_logs_the_remote_event_with_exit_one(self) -> None:
        self.win_text, self.win_code = "--- unit-portal FAILED (2s)\n", 1
        with self.assertRaises(R.ReadyError):
            self.run_ship()
        self.assertEqual(self.remote_exits(), [("make remote exit 1", 1)])

    def test_an_unreachable_box_logs_exit_three_and_the_mac_run_logs_none(self) -> None:
        self.win_text, self.win_code = UNREACHABLE, 3
        self.run_ship()
        self.assertEqual(self.remote_exits(), [("make remote exit 3", 3)])

    def test_a_failing_event_write_does_not_stop_make_ready(self) -> None:
        err = io.StringIO()
        with mock.patch.object(events, "append", side_effect=OSError("disk full")), contextlib.redirect_stderr(err):
            self.run_ship()
        self.assertTrue(self.opened())
        self.assertIn("make ready: remote event not written: disk full", err.getvalue())


class FullRun(Fallback):
    def test_unreachable_windows_runs_the_full_check_on_the_mac_with_one_line(self) -> None:
        self.win_text, self.win_code = UNREACHABLE, 3
        shipped = self.run_ship()
        self.assertEqual(self.mac, [[ready_tools.HEAVY_CMD]])
        lines = self.unreachable_lines()
        self.assertEqual(len(lines), 1, self.said)
        self.assertIn("the full check.sh: Windows unreachable: could not reach the box;", lines[0])
        self.assertTrue(shipped.log.name.endswith("-mac.log"))
        self.assertTrue(self.opened())

    def test_unreachable_with_no_mac_heavy_slot_stops_before_the_pr(self) -> None:
        self.win_text, self.win_code = UNREACHABLE, 3
        self.mac_busy = "hold: all 1 heavy slot(s) taken"
        with self.assertRaisesRegex(R.ReadyError, "the full check.sh did not run: Windows unreachable"):
            self.run_ship()
        self.assertEqual(self.mac, [])
        self.assertFalse(self.opened())

    def test_a_test_failure_on_windows_is_not_run_again_on_the_mac(self) -> None:
        self.win_text, self.win_code = "--- unit-a FAILED (3s)\nFAILED\n", 1
        with self.assertRaisesRegex(R.ReadyError, "the remote run did not end ALL PASSED"):
            self.run_ship()
        self.assertEqual(self.mac, [])

    def test_reachable_windows_is_unchanged(self) -> None:
        shipped = self.run_ship()
        self.assertEqual((len(self.win), self.mac, self.unreachable_lines()), (1, [], []))
        self.assertFalse(shipped.log.name.endswith("-mac.log"))

    def test_a_full_run_that_passes_logs_exit_zero(self) -> None:
        self.run_ship()
        self.assertEqual(self.remote_exits(), [("make remote exit 0", 0)])

    def test_a_full_run_failure_logs_exit_one(self) -> None:
        self.win_text, self.win_code = "--- unit-a FAILED (3s)\nFAILED\n", 1
        with self.assertRaises(R.ReadyError):
            self.run_ship()
        self.assertEqual(self.remote_exits(), [("make remote exit 1", 1)])

    def test_a_full_run_that_never_reached_windows_logs_exit_three(self) -> None:
        self.win_text, self.win_code = UNREACHABLE, 3
        self.mac_busy = "hold: all 1 heavy slot(s) taken"
        with self.assertRaises(R.ReadyError):
            self.run_ship()
        self.assertEqual(self.remote_exits(), [("make remote exit 3", 3)])


class BoxDown(unittest.TestCase):
    def setUp(self) -> None:
        self.log = Path(tempfile.mkdtemp()) / "w.log"

    def reason(self, code: int, text: str) -> str:
        self.log.write_text(text)
        return ready_tools.box_down(code, self.log)

    def test_exit_three_gives_win_run_sh_s_own_reason(self) -> None:
        text = (
            "win_run.sh: the operating flag is set (or unreadable, status 0), so the box is left; run it on the Mac.\n"
        )
        self.assertEqual(
            self.reason(3, text), "the operating flag is set (or unreadable, status 0), so the box is left"
        )

    def test_exit_three_with_no_win_run_line_still_counts(self) -> None:
        self.assertEqual(self.reason(3, ""), "win_run.sh exit 3")

    def test_other_exits_and_failed_jobs_are_not_box_down(self) -> None:
        self.assertEqual(self.reason(1, UNREACHABLE), "")
        self.assertEqual(self.reason(2, UNREACHABLE), "")
        self.assertEqual(self.reason(ready_tools.TIMED_OUT, UNREACHABLE), "")
        self.assertEqual(self.reason(3, UNREACHABLE + "--- x FAILED (1s)\n"), "")

    def test_a_missing_log_with_exit_three_counts(self) -> None:
        self.assertEqual(ready_tools.box_down(3, self.log.with_name("none.log")), "win_run.sh exit 3")

    def test_the_full_run_goes_to_win_run_sh_not_make_remote(self) -> None:
        argv = ready_tools.win_run_argv()
        self.assertTrue(argv[0].endswith("tools/hosts/win_run.sh"), argv)
        self.assertEqual(argv[1:], ["--", "bash", "-c", "./factory/check.sh"])


if __name__ == "__main__":
    unittest.main()
