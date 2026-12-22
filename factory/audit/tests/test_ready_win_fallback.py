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

hartlib.root.use("factory/agent", "factory/audit/tests")
import events  # noqa: E402
import ready_github  # noqa: E402
import ready_tools  # noqa: E402
from ready_case import BRANCH, R, ToolsCase  # noqa: E402

UNREACHABLE = "win_run.sh: could not reach the box; run the command on the Mac.\n"
PASSED = "--- unit-guards (3s)\nALL PASSED\n"
FAILED = "--- unit-a FAILED (3s)\nFAILED\n"


class FullRun(ToolsCase):
    def setUp(self) -> None:
        super().setUp()
        self.mac: list[list[str]] = []

    def mac_run(self, _repo: Path, argv: list[str], log: Path) -> int:
        self.mac.append(list(argv))
        log.write_text(PASSED)
        return 0

    def run_remote(self, code: int, text: str, busy: str | None = "") -> Path:
        def windows(_repo: Path, log: Path, _cmd: Any = ()) -> int:
            log.write_text(text)
            return code

        slot = None if busy is None else lambda: busy
        tools = self.tools(remote=windows, mac_slot=slot, mac_run=self.mac_run)
        return ready_github.remote_run(self.wt, tools, BRANCH, "a" * 40)

    def remote_exits(self) -> list[int]:
        logs = sorted(Path(os.environ["HART_EVENTS_DIR"]).glob("*.jsonl"))
        return [json.loads(line)["exit"] for f in logs for line in f.read_text().splitlines()]

    def test_unreachable_windows_runs_the_full_check_on_the_mac(self) -> None:
        self.assertTrue(self.run_remote(3, UNREACHABLE).name.endswith("-mac.log"))
        self.assertEqual([[ready_tools.HEAVY_CMD]], self.mac)

    def test_unreachable_with_no_mac_slot_stops(self) -> None:
        for busy, want in (("hold: all 1 heavy slot(s) taken", "Windows unreachable"), (None, "no Mac heavy slot")):
            with self.subTest(busy=busy), self.assertRaisesRegex(R.ReadyError, f"check.sh did not run: .*{want}"):
                self.run_remote(3, UNREACHABLE, busy)
        self.assertEqual([], self.mac)

    def test_a_result_from_windows_is_final_and_every_run_logs_its_exit(self) -> None:
        self.assertFalse(self.run_remote(0, PASSED).name.endswith("-mac.log"))
        with self.assertRaisesRegex(R.ReadyError, "the remote run did not end ALL PASSED"):
            self.run_remote(1, FAILED)
        self.assertEqual([], self.mac)
        self.run_remote(3, UNREACHABLE)
        self.assertEqual([0, 1, 3], self.remote_exits())

    def test_a_failing_event_write_does_not_stop_make_ready(self) -> None:
        with (
            mock.patch.object(events, "append", side_effect=OSError("disk full")),
            contextlib.redirect_stderr(io.StringIO()),
        ):
            self.run_remote(0, PASSED)


class BoxDown(unittest.TestCase):
    def test_only_exit_three_without_a_failed_job_is_box_down(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            log = Path(tmp) / "w.log"
            for code, text, want in (
                (3, "win_run.sh: the operating flag is set; run it on the Mac.\n", "the operating flag is set"),
                (3, "", "win_run.sh exit 3"),
                (1, UNREACHABLE, ""),
                (ready_tools.TIMED_OUT, UNREACHABLE, ""),
                (3, UNREACHABLE + FAILED, ""),
            ):
                with self.subTest(code=code, text=text):
                    log.write_text(text)
                    self.assertEqual(want, ready_tools.box_down(code, log))
            self.assertEqual("win_run.sh exit 3", ready_tools.box_down(3, log.with_name("none.log")))

    def test_the_full_run_goes_to_win_run_sh_not_make_remote(self) -> None:
        argv = ready_tools.win_run_argv()
        self.assertTrue(argv[0].endswith("tools/hosts/win_run.sh"), argv)
        self.assertEqual(argv[1:], ["--", "bash", "-c", "./factory/check.sh"])


if __name__ == "__main__":
    unittest.main()
