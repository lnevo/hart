# why: make clear-engineer with fakes only; no test reaches GitHub, claude, ssh or the operating flag
import contextlib
import io
import json
import subprocess
import tempfile
import unittest
from datetime import UTC, datetime, timedelta
from pathlib import Path
from typing import Any
from unittest import mock

import test_status_engineer as crew

import clear_engineer

BORDER = "\x1b[38;2;136;136;136m" + "─" * 40 + "\x1b[39m"
IDLE = f"done\n{BORDER}\n❯ \x1b[2mrun the next one\x1b[0m\n{BORDER}\n  Opus  ctx 81%\n"
CLEARED = f"Claude Code v2\n{BORDER}\n❯ \n{BORDER}\n  Opus\n"


class Fake:
    def __init__(self) -> None:
        self.flag, self.ssh, self.claude = 1, 0, 0
        self.answer = ""
        self.panes = [IDLE, CLEARED]
        self.ran: list[Any] = []

    def __call__(self, cmd: list[str], **kw: Any) -> subprocess.CompletedProcess[str]:
        code, out = 0, ""
        if cmd[0] == "gh":
            out = self.answer
        elif cmd[-1] == "status":
            code = self.flag
        elif cmd[0] == "claude":
            code = self.claude
            self.ran.append(cmd)
        else:
            code, out = self.ssh, self.panes[sum(isinstance(r, str) for r in self.ran)]
            self.ran.append(kw["input"])
        return subprocess.CompletedProcess(cmd, code, out, "")


class ClearEngineer(unittest.TestCase):
    def setUp(self) -> None:
        self.fake = Fake()
        now = datetime.now(UTC)
        self.pushed = now - timedelta(minutes=5)
        self.context = f"Context: 81% at {now - timedelta(minutes=6):%Y-%m-%d %H:%M} UTC"
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        ids = Path(tmp.name) / "engineers.json"
        ids.write_text(json.dumps({"Cloud Engineer 2": "session_abc", "Cloud Engineer 3": "--help"}), encoding="utf-8")
        for patch in (
            mock.patch.object(clear_engineer, "IDS", ids),
            mock.patch.object(clear_engineer.engineer.gh_gate, "run", lambda cmd, real, **kw: real(cmd, **kw)),
        ):
            patch.start()
            self.addCleanup(patch.stop)

    def clear(self, name: str = "Cloud Engineer 2", jobs: str = "none", idle: str = "yes", **comment: Any):
        notes = f"{self.context}, {name}\nGoal: x\nOpen jobs: {jobs}\n"
        body = json.loads(crew.github(*([comment] if comment else []), notes=notes, at=self.pushed.isoformat()))
        repo = body["data"]["repository"]
        repo[f"n{clear_engineer.engineer.NAMES.index(name)}"] = repo["n1"]
        self.fake.answer = json.dumps(body)
        said = io.StringIO()
        with contextlib.redirect_stdout(said), contextlib.redirect_stderr(said):
            code = clear_engineer.main(["--name", name, "--idle", idle], self.fake)
        return code, said.getvalue()

    def refused(self, want: str, typed: int = 0, **kw: Any) -> None:
        code, said = self.clear(**kw)
        self.assertEqual((code, len(self.fake.ran)), (1, typed), said)
        self.assertIn(want, said)

    def test_a_cloud_engineer_is_cleared_and_not_called_proven(self) -> None:
        code, said = self.clear()
        self.assertEqual((code, self.fake.ran), (0, [["claude", "-p", "/clear", "--cloud", "session_abc"]]), said)
        self.assertIn("NOT PROVEN", said)

    def test_an_open_job_or_no_word_that_it_is_idle_refuses(self) -> None:
        self.refused("Open jobs", jobs="JOB 92")
        self.refused("Open jobs", jobs="none. A draft waits")
        self.refused("IDLE=yes", idle="")

    def test_a_brief_or_result_newer_than_the_notes_refuses(self) -> None:
        new = {"author": {"login": "lnevo"}, "updatedAt": datetime.now(UTC).isoformat()}
        self.refused("newer", **new, body="## JOB 9 BRIEF: Cloud Engineer 2\n")
        for body in ("## JOB 9 BRIEF: Cloud Engineer 3", "Context: 5% at x, Cloud Engineer 2"):
            self.assertEqual(self.clear(**new, body=body)[0], 0)

    def test_old_or_missing_notes_refuse(self) -> None:
        self.context = "Context: about 35%"
        self.refused("line 1")
        with mock.patch.object(clear_engineer.engineer, "ask", return_value=None):
            self.refused("could not be read")

    def test_an_unknown_id_or_a_refusal_by_claude_stops_there(self) -> None:
        self.refused("no session id", name="Cloud Engineer 1")
        self.refused("not a session id", name="Cloud Engineer 3")
        self.fake.claude = 1
        self.refused("tell the Superintendent", typed=1)

    def test_the_windows_engineer_is_typed_into_once_its_pane_is_idle(self) -> None:
        code, said = self.clear("Windows Engineer")
        self.assertEqual(code, 0, said)
        look, typed = self.fake.ran
        self.assertNotIn("send-keys", look)
        self.assertIn(f"-ge {int(self.pushed.timestamp())} ]", look)
        self.assertEqual(
            [s.split("$pane ")[1] for s in typed.splitlines() if "send-keys" in s][1], "-l /clear; sleep 1"
        )

    def test_a_busy_pane_a_question_or_typed_text_is_left_alone(self) -> None:
        for pane in (
            IDLE.replace("done", "Working (esc to interrupt)"),
            IDLE.replace("\x1b[2mrun the next one", "1. Yes\n  2. No"),
            IDLE.replace("\x1b[2m", ""),
            "",
        ):
            with self.subTest(pane=pane):
                self.fake.ran, self.fake.panes = [], [pane]
                self.refused("it is busy", typed=1, name="Windows Engineer")
                self.assertNotIn("send-keys", self.fake.ran[0])

    def test_a_pane_that_does_not_show_a_cleared_session_is_said(self) -> None:
        self.fake.panes = [IDLE, IDLE]
        self.refused("does not show a cleared session", typed=2, name="Windows Engineer")

    def test_a_set_or_unreadable_flag_keeps_off_the_box(self) -> None:
        for self.fake.flag in (0, 2, 127):
            self.refused("R74", name="Windows Engineer")

    def test_an_old_handover_or_a_box_not_reached_refuses(self) -> None:
        for self.fake.ssh, want in ((4, "handover"), (255, "not reached")):
            self.fake.ran = []
            self.refused(want, typed=1, name="Windows Engineer")


if __name__ == "__main__":
    unittest.main()
