from __future__ import annotations

import contextlib
import io
import json
import os
import subprocess
import sys
import tempfile
import unittest
from datetime import datetime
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


def dead_pid() -> int:
    proc = subprocess.Popen(["true"])
    proc.wait()
    return proc.pid


class TabTitle(unittest.TestCase):
    def setUp(self) -> None:
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        patch = mock.patch.dict(tab_title.os.environ, {"HART_TITLES_DIR": tmp.name, "CLAUDE_PID": ""})
        patch.start()  # why: never write this session's real title record
        self.addCleanup(patch.stop)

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

    def run_main(self, title: str) -> tuple[int, str]:
        out = io.StringIO()
        with mock.patch.object(tab_title, "session_tty", return_value=""), contextlib.redirect_stdout(out):
            code = tab_title.main([title])
        return code, out.getvalue()

    def test_done_title_prints_background_task_reminder_without_a_tty(self) -> None:
        code, out = self.run_main("done - clear me")
        self.assertEqual(0, code)
        self.assertEqual(1, len(out.splitlines()))
        self.assertIn("background tasks", out)
        self.assertIn("stop or hand off by name", out)

    def test_other_titles_print_nothing(self) -> None:
        for title in ("rt lead", "done", "done - clear me later"):
            self.assertEqual((0, ""), self.run_main(title))


class TitleRecords(unittest.TestCase):
    def setUp(self) -> None:
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.folder = Path(tmp.name) / "titles"
        self.registry = Path(tmp.name) / "sessions"
        self.registry.mkdir()
        self.me, self.other = os.getpid(), os.getppid()
        (self.registry / f"{self.me}.json").write_text(json.dumps({"pid": self.me, "name": "hart-12"}))

    def env(self, pid: int) -> dict[str, str]:
        return {
            "CLAUDE_PID": str(pid),
            "CLAUDE_CODE_SESSION_ID": f"sid-{pid}-abcdef",
            "HART_TITLES_DIR": str(self.folder),
        }

    def claim(self, title: str, pid: int) -> tab_title.Record:
        rec = tab_title.claim(title, self.env(pid), self.registry)
        assert rec is not None
        return rec

    def test_make_tab_records_title_session_pid_name_and_time(self) -> None:
        self.claim("naming lead", self.me)
        data = json.loads((self.folder / f"{self.me}.json").read_text())
        self.assertEqual(
            (data["title"], data["session"], data["pid"], data["name"]),
            ("naming lead", f"sid-{self.me}-abcdef", self.me, "hart-12"),
        )
        datetime.fromisoformat(data["at"])

    def test_a_title_another_running_session_holds_is_refused_with_a_numbered_variant(self) -> None:
        self.claim("standby", self.other)
        with self.assertRaises(tab_title.TitleTaken) as err:
            self.claim("Standby", self.me)
        ref = f"sid-{self.other}-abcdef"[:8]
        self.assertIn(f"another running session, unnamed [{ref}] (pid {self.other})", str(err.exception))
        self.assertIn('make tab TITLE="Standby 2"', str(err.exception))
        self.assertFalse((self.folder / f"{self.me}.json").exists())

    def test_the_same_session_may_set_its_own_title_again(self) -> None:
        self.claim("standby", self.me)
        self.assertEqual("standby", self.claim("standby", self.me).title)

    def test_a_dead_sessions_record_is_removed_and_its_title_free(self) -> None:
        gone = dead_pid()
        self.claim("standby", gone)
        self.assertEqual("standby", self.claim("standby", self.me).title)
        self.assertFalse((self.folder / f"{gone}.json").exists())

    def test_done_and_new_session_may_be_held_by_several(self) -> None:
        for title in (tab_title.DONE_TITLE, tab_title.NEW_TITLE):
            self.claim(title, self.other)
            self.assertEqual(title, self.claim(title, self.me).title)

    def test_no_claude_pid_records_nothing(self) -> None:
        self.assertIsNone(tab_title.claim("x", {"HART_TITLES_DIR": str(self.folder)}, self.registry))
        self.assertFalse(self.folder.exists())

    def test_forget_removes_this_sessions_record(self) -> None:
        self.claim("standby", self.me)
        tab_title.forget(self.env(self.me))
        self.assertEqual([], tab_title.live_records(self.folder, self.registry))

    def test_label_shows_the_title_and_the_ref_only_when_asked(self) -> None:
        self.claim("naming lead", self.me)
        live = tab_title.live_records(self.folder, self.registry)
        self.assertEqual("naming lead", tab_title.label("hart-12", records=live))
        ref = f"sid-{self.me}-abcdef"[:8]
        self.assertEqual(f"naming lead [{ref}]", tab_title.label("hart-12", True, live))
        self.assertEqual("hart-99", tab_title.label("hart-99", True, live), "no title: today's name")

    def test_main_refuses_a_held_title_and_writes_no_tab(self) -> None:
        self.claim("standby", self.other)
        err = io.StringIO()
        with (
            mock.patch.dict(tab_title.os.environ, self.env(self.me)),
            mock.patch.object(tab_title, "set_title") as titled,
            contextlib.redirect_stderr(err),
        ):
            self.assertEqual(1, tab_title.main(["standby"]))
        titled.assert_not_called()
        self.assertIn('make tab TITLE="standby 2"', err.getvalue())

    def test_main_help_says_an_old_session_needs_a_restart(self) -> None:
        out = io.StringIO()
        with contextlib.redirect_stdout(out), self.assertRaises(SystemExit):
            tab_title.main(["--help"])
        self.assertIn("/exit and a restart", " ".join(out.getvalue().split()))


if __name__ == "__main__":
    unittest.main()
