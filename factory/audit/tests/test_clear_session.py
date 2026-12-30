from __future__ import annotations

import json
import os
import shutil
import subprocess
import sys
import tempfile
import unittest
from datetime import datetime
from pathlib import Path
from typing import Any
from unittest import mock


sys.path[:0] = [
    str(p / "tools/hartlib/src") for p in Path(__file__).resolve().parents if (p / "tools/hartlib/src").is_dir()
][:1] or sys.exit(f"no tools/hartlib/src above {__file__}")
import hartlib.root  # noqa: E402

hartlib.root.use("factory/agent")
import clear_self  # noqa: E402
import clear_session  # noqa: E402
import tab_title  # noqa: E402

PID = os.getpid()  # why: tab_title drops a record whose pid is not alive; this test process is
SESSION = "11111111-2222-3333-4444-555555555555"
NEW = "99999999-8888-7777-6666-555555555555"
TTY = "/dev/ttys042"
MCP = "/usr/bin/python3 /Users/x/.claude/plugins/cache/some-mcp/server.py"
SHELL = "/bin/bash -c source /Users/x/.claude/shell-snapshots/snapshot-bash-1.sh && sleep 600"
EMPTY_SCREEN = "> earlier message\nreply text\n╭──────╮\n│ >    │\n╰──────╯\n  ? for shortcuts\n"
HANDOVER = """# Handover
## Goal
Ship the clear-session proof of concept.
## Decisions
- Proof of concept, off by default
## Open PRs
- #2600 clear-session
## Next step
Owner runs the DRY check.
"""


def done(out: str) -> subprocess.CompletedProcess[str]:
    return subprocess.CompletedProcess(["x"], 0, stdout=out, stderr="")


class Fake:
    # why: stands in for ps and osascript; nothing here reaches a real terminal
    def __init__(self, base: Path) -> None:
        self.children: list[tuple[int, str]] = [(70001, MCP)]
        self.screen = EMPTY_SCREEN
        self.typed: list[str] = []
        self.on_type: Any = None

    def __call__(self, args: list[str], **kw: Any) -> subprocess.CompletedProcess[str]:
        if args[:2] == ["ps", "-A"]:
            rows = [f"{PID} 1 python3 test", *(f"{c} {PID} {cmd}" for c, cmd in self.children)]
            return done("\n".join(rows) + "\n")
        if args[:3] == ["ps", "-o", "tty="]:
            return done(TTY.removeprefix("/dev/") + "\n")
        if args[0] == "osascript":
            assert args[2] == TTY, args
            if args[3] == "type":
                self.typed.append(args[4])
                if self.on_type and args[4] == "/clear":
                    self.on_type()
                return done("typed\n")
            return done(self.screen)
        if args[1].endswith("iterm_cells.py"):
            # why: the style reader fails, as without iTerm2's Python API
            return subprocess.CompletedProcess(args, 1, stdout="", stderr="no iterm2 module")
        raise AssertionError(f"unexpected command {args}")


class Base(unittest.TestCase):
    def setUp(self) -> None:
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.base = Path(tmp.name)
        dirs = {
            "HART_CLEAR_DIR": "clear",
            "HART_TITLES_DIR": "titles",
            "HART_SESSIONS_DIR": "sessions",
            "HART_LAND_LOGS": "land",
            "HART_CLAUDE_PROJECTS": "projects",
        }
        env = {k: str(self.base / v) for k, v in dirs.items()}
        env.update(CLAUDE_PID=str(PID), CLAUDE_CODE_SESSION_ID=SESSION)
        env["HART_SESSION_EVENTS"] = str(self.base / "session-events.log")
        patch = mock.patch.dict(os.environ, env)
        patch.start()  # why: never read or write this machine's real records
        self.addCleanup(patch.stop)
        for v in dirs.values():
            (self.base / v).mkdir()
        self.fake = Fake(self.base)
        self.out: list[str] = []
        self.clock = [0.0]
        self.world = clear_session.World(
            run=self.fake, env=os.environ, out=self.out.append, monotonic=lambda: self.clock[0], sleep=self.tick
        )
        self.title("hart-test lead", "hart-7a")
        self.registry("idle")

    def tick(self, seconds: float) -> None:
        self.clock[0] += seconds

    def title(self, title: str, name: str, pid: int = PID) -> None:
        rec = {"title": title, "session": SESSION, "pid": pid, "name": name, "at": "2026-12-14T09:00:00-05:00"}
        (self.base / "titles" / f"{pid}.json").write_text(json.dumps(rec), encoding="utf-8")

    def registry(self, status: str, session: str = SESSION) -> None:
        entry = {"pid": PID, "sessionId": session, "name": "hart-7a", "status": status}
        (self.base / "sessions" / f"{PID}.json").write_text(json.dumps(entry), encoding="utf-8")

    def handover(self) -> Path:
        path = self.base / "handover.md"
        path.write_text(HANDOVER, encoding="utf-8")
        return path

    def make_ready(self) -> None:
        clear_session.ready(self.handover(), True, self.world)

    def refused(self, fn: Any, *args: Any) -> str:
        with self.assertRaises(clear_session.Refused) as ctx:
            fn(*args)
        return str(ctx.exception)

    def marker(self) -> dict[str, Any]:
        return json.loads((self.base / "clear" / f"{PID}.json").read_text(encoding="utf-8"))

    def log_cleared(self) -> None:
        at = datetime.now().astimezone().isoformat(timespec="seconds")
        with (self.base / "session-events.log").open("a", encoding="utf-8") as out:
            out.write(f"{at}\t{NEW[:8]}\thart-7a\tcleared\n")

    def try_lock(self, pid: int = PID) -> bool:
        try:
            with clear_session.lock(pid, os.environ):
                return True
        except clear_session.Refused:
            return False


class Ready(Base):
    def test_ready_writes_marker_naming_session(self) -> None:
        self.make_ready()
        self.assertEqual(
            (self.marker()["session"], self.marker()["pid"], self.marker()["tasks"]), (SESSION, PID, "closed")
        )

    def test_ready_refuses_background_shell(self) -> None:
        self.fake.children.append((70002, SHELL))
        self.assertIn("a shell (PID 70002)", self.refused(clear_session.ready, self.handover(), True, self.world))


class Clear(Base):
    def test_ambiguous_name_refused(self) -> None:
        self.title("hart-test lead", "hart-9z", pid=os.getppid())
        self.assertIn("names 2 sessions", self.refused(clear_session.check_target, "hart-test lead", self.world))

    def test_busy_session_refused(self) -> None:
        self.make_ready()
        self.registry("busy")
        self.assertIn("not idle", self.refused(clear_session.clear, "hart-test lead", True, self.world))

    def test_marker_of_earlier_session_refused(self) -> None:
        self.make_ready()
        self.registry("idle", session=NEW)
        self.assertIn("another session", self.refused(clear_session.clear, "hart-7a", True, self.world))

    def test_handover_changed_after_ready_refused(self) -> None:
        self.make_ready()
        (self.base / "clear" / f"{PID}-handover.md").write_text("edited", encoding="utf-8")
        self.assertIn("changed after", self.refused(clear_session.clear, "hart-7a", True, self.world))

    def test_background_shell_refused(self) -> None:
        self.make_ready()
        self.fake.children.append((70003, SHELL))
        self.assertIn("a shell (PID 70003)", self.refused(clear_session.clear, "hart-7a", True, self.world))

    def test_typed_input_refused(self) -> None:
        self.make_ready()
        self.fake.screen = EMPTY_SCREEN.replace("│ >    │", "│ > half a question │")
        self.assertIn("not empty", self.refused(clear_session.clear, "hart-7a", True, self.world))

    def test_clear_types_once_and_reads_the_cleared_line(self) -> None:
        self.make_ready()
        payload = {"source": "clear", "session_id": NEW}

        def typed() -> None:
            self.log_cleared()
            self.assertTrue(clear_session.recap(payload, self.world))

        self.fake.on_type = typed
        self.assertEqual(clear_session.clear("hart-7a", False, self.world), 0)
        self.assertEqual(self.fake.typed, ["/clear", "/rename hart-test lead", clear_session.CONTINUE])
        self.assertIn("renamed 'hart-test lead' and told: Continue from your recap", self.out[-1])
        self.assertEqual(self.marker()["by"], NEW)
        self.assertIn("used", self.refused(clear_session.clear, "hart-7a", True, self.world))

    def test_an_older_clear_self_waiter_types_nothing_once_a_newer_marker_is_there(self) -> None:
        self.make_ready()
        mine = clear_self.Mine(self.marker()["at"], self.marker()["sha256"])

        def newer(*args: Any) -> tuple[str, dict[str, Any], str]:
            path = self.base / "clear" / f"{PID}.json"
            path.write_text(json.dumps({**self.marker(), "at": "later"}), encoding="utf-8")
            return TTY, self.marker(), "hart-7a"

        with mock.patch.object(clear_session, "check_pid", side_effect=newer):
            self.assertEqual(clear_self.wait_and_clear(PID, SESSION, self.world, mine), 0)
        self.assertEqual(self.fake.typed, [])
        self.assertNotIn("why", self.marker())

    def lookups(self, *hits: list[tab_title.Record]) -> Any:
        return mock.patch.object(tab_title, "live_records", side_effect=hits)

    def two_ready(self) -> tuple[tab_title.Record, tab_title.Record]:
        self.make_ready()
        other, folder = 70099, self.base / "clear"
        (folder / f"{other}.json").write_text(json.dumps({**self.marker(), "pid": other}), encoding="utf-8")
        shutil.copy(folder / f"{PID}-handover.md", folder / f"{other}-handover.md")
        shutil.copy(self.base / "sessions" / f"{PID}.json", self.base / "sessions" / f"{other}.json")
        return tab_title.Record("moved", SESSION, PID, "one", ""), tab_title.Record("moved", SESSION, other, "two", "")

    def test_a_name_that_moves_between_the_lookups_refused(self) -> None:
        a, b = self.two_ready()
        for dry in (False, True):
            with self.subTest(dry=dry), self.lookups([a], [b]):
                why = self.refused(clear_session.clear, "moved", dry, self.world, 2)
                self.assertIn("'moved' moved to another session while the checks ran; run it again", why)
        self.assertEqual(self.fake.typed, [])
        self.assertTrue(self.try_lock() and self.try_lock(b.pid))


if __name__ == "__main__":
    unittest.main()
