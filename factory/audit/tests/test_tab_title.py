from __future__ import annotations

import subprocess
import sys
import tempfile
import unittest
from pathlib import Path
from unittest import mock

sys.path[:0] = [
    str(p / "tools/hartlib/src") for p in Path(__file__).resolve().parents if (p / "tools/hartlib/src").is_dir()
][:1] or sys.exit(f"no tools/hartlib/src above {__file__}")
import hartlib.root  # noqa: E402

hartlib.root.use("factory/agent")
import tab_title  # noqa: E402


def ps(out: str) -> subprocess.CompletedProcess[str]:
    return subprocess.CompletedProcess(["ps"], 0, stdout=out, stderr="")


class TabTitle(unittest.TestCase):
    def test_no_claude_pid_writes_nothing(self) -> None:
        with mock.patch.object(tab_title.subprocess, "run") as run:
            self.assertFalse(tab_title.set_title("x lead", {}))
        run.assert_not_called()

    def test_no_tty_writes_nothing(self) -> None:
        for out in ("", "??\n"):
            with mock.patch.object(tab_title.subprocess, "run", return_value=ps(out)):
                self.assertEqual("", tab_title.session_tty({"CLAUDE_PID": "42"}))
                self.assertFalse(tab_title.set_title("x lead", {"CLAUDE_PID": "42"}))

    def test_writes_osc1_to_the_session_tty(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            tty = Path(tmp) / "ttys004"
            with mock.patch.object(tab_title, "session_tty", return_value=str(tty)):
                self.assertTrue(tab_title.set_title("rt lead", {"CLAUDE_PID": "42"}))
            self.assertEqual("\033]1;rt lead\007", tty.read_text(encoding="utf-8"))

    def test_control_characters_cannot_end_the_sequence(self) -> None:
        self.assertEqual("\033]1;a  b\007", tab_title.sequence("a\007\033b"))


if __name__ == "__main__":
    unittest.main()
