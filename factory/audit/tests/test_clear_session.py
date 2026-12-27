from __future__ import annotations

import contextlib
import errno
import fcntl
import importlib.util
import json
import os
import shutil
import signal
import subprocess
import sys
import tempfile
import unittest
from datetime import datetime, timedelta
from pathlib import Path
from typing import Any
from unittest import mock

sys.path[:0] = [
    str(p / "tools/hartlib/src") for p in Path(__file__).resolve().parents if (p / "tools/hartlib/src").is_dir()
][:1] or sys.exit(f"no tools/hartlib/src above {__file__}")
import hartlib.root  # noqa: E402

hartlib.root.use("factory/agent")
import clear_session  # noqa: E402
import session_registry  # noqa: E402
import tab_title  # noqa: E402

SWEEP = hartlib.root.REPO_ROOT / ".claude/hooks/worktree_sweep.py"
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
- D1214-a2b3: proof of concept, off by default
## Open PRs
- #2600 clear-session
## Next step
Owner runs the DRY check.
"""


def done(out: str = "", code: int = 0) -> subprocess.CompletedProcess[str]:
    return subprocess.CompletedProcess(["x"], code, stdout=out, stderr="")


class Fake:
    # why: stands in for ps and osascript; nothing here reaches a real terminal
    def __init__(self, base: Path) -> None:
        self.children: list[tuple[int, str]] = [(70001, MCP)]
        self.screen = EMPTY_SCREEN
        self.typed: list[str] = []
        self.on_type: Any = None
        self.on_any_type: Any = None
        self.osascript_code = 0
        self.cells: Any = None  # why: None means the style reader fails, as without iTerm2's Python API

    def __call__(self, args: list[str], **kw: Any) -> subprocess.CompletedProcess[str]:
        if args[:2] == ["ps", "-A"]:
            rows = [f"{PID} 1 python3 test", *(f"{c} {PID} {cmd}" for c, cmd in self.children)]
            return done("\n".join(rows) + "\n")
        if args[:3] == ["ps", "-o", "tty="]:
            return done(TTY.removeprefix("/dev/") + "\n")
        if args[0] == "osascript":
            assert args[2] == TTY, args
            if self.osascript_code:
                return subprocess.CompletedProcess(args, 1, stdout="", stderr="not authorised")
            if args[3] == "type":
                self.typed.append(args[4])
                if self.on_type and args[4] == "/clear":
                    self.on_type()
                if self.on_any_type:
                    self.on_any_type()
                return done("typed\n")
            return done(self.screen)
        if args[1].endswith("iterm_cells.py"):
            if self.cells is None:
                return subprocess.CompletedProcess(args, 1, stdout="", stderr="no iterm2 module")
            return done(json.dumps(self.cells))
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

    def handover(self, text: str = HANDOVER, age: timedelta = timedelta(0)) -> Path:
        path = self.base / "handover.md"
        path.write_text(text, encoding="utf-8")
        when = (datetime.now() - age).timestamp()
        os.utime(path, (when, when))
        return path

    def make_ready(self) -> None:
        clear_session.ready(self.handover(), True, self.world)

    def refused(self, fn: Any, *args: Any) -> str:
        with self.assertRaises(clear_session.Refused) as ctx:
            fn(*args)
        return str(ctx.exception)

    def marker(self) -> dict[str, Any]:
        return json.loads((self.base / "clear" / f"{PID}.json").read_text(encoding="utf-8"))

    def log_cleared(self, name: str = "hart-7a", age: timedelta = timedelta(0)) -> None:
        at = (datetime.now().astimezone() - age).isoformat(timespec="seconds")
        with (self.base / "session-events.log").open("a", encoding="utf-8") as out:
            out.write(f"{at}\t{NEW[:8]}\t{name}\tcleared\n")

    def set_marker(self, **changes: Any) -> None:
        (self.base / "clear" / f"{PID}.json").write_text(json.dumps({**self.marker(), **changes}), encoding="utf-8")

    def dead_lock(self, text: str = "999999") -> Path:
        path = self.base / "clear" / f"{PID}.lock"
        path.write_text(text, encoding="utf-8")
        return path

    def hold_lock(self) -> None:
        held = self.dead_lock().open("a", encoding="utf-8")
        self.addCleanup(held.close)
        fcntl.flock(held, fcntl.LOCK_EX | fcntl.LOCK_NB)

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

    def test_ready_refuses_without_tasks_closed(self) -> None:
        self.assertIn("TASKS=closed", self.refused(clear_session.ready, self.handover(), False, self.world))

    def test_ready_refuses_stale_handover(self) -> None:
        path = self.handover(age=timedelta(minutes=11))
        self.assertIn("older than", self.refused(clear_session.ready, path, True, self.world))

    def test_ready_refuses_missing_handover(self) -> None:
        self.assertIn("not readable", self.refused(clear_session.ready, self.base / "none.md", True, self.world))

    def test_ready_refuses_handover_out_of_form(self) -> None:
        text = HANDOVER.replace("- D1214-a2b3: proof", "- we agreed on a proof").replace("## Next step", "## Later")
        why = self.refused(clear_session.ready, self.handover(text), True, self.world)
        self.assertIn("decision without an id", why)
        self.assertIn("'## Next step'", why)

    def test_ready_takes_none_in_any_common_form(self) -> None:
        text = HANDOVER.replace("- D1214-a2b3: proof of concept, off by default", "None.").replace(
            "- #2600 clear-session", "* none (all landed)"
        )
        self.assertEqual(clear_session.handover_problems(text), [])
        self.assertTrue(clear_session.handover_problems(HANDOVER.replace("- #2600", "- nonexistent PR")))

    def test_ready_refuses_handover_too_long_to_show(self) -> None:
        long = HANDOVER.replace("Owner runs the DRY check.", "x" * clear_session.MAX_HANDOVER)
        self.assertIn("over 1400", self.refused(clear_session.ready, self.handover(long), True, self.world))

    def test_ready_refuses_background_shell(self) -> None:
        self.fake.children.append((70002, SHELL))
        self.assertIn("a shell (PID 70002)", self.refused(clear_session.ready, self.handover(), True, self.world))

    def test_ready_refuses_outside_a_session(self) -> None:
        with mock.patch.dict(os.environ, {"CLAUDE_PID": ""}):
            self.assertIn(
                "inside the Claude Code", self.refused(clear_session.ready, self.handover(), True, self.world)
            )


class NamedFiles(Base):
    def naming(self, path: object) -> Path:
        return self.handover(HANDOVER + f"Read {path} first.\n")

    def put(self, name: str, size: int) -> Path:
        path = self.base / name
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text("x" * size)
        return path

    def check(self, text: str) -> list[str]:
        return clear_session.named_file_problems(text, (hartlib.root.REPO_ROOT,))

    def test_a_small_file_a_long_wiki_page_and_no_file_pass(self) -> None:
        small = self.put("note.md", 10)
        page = self.put("wiki/projects/long.md", clear_session.MAX_NAMED_FILE + 1)
        for text in (f"Read {small}.", f"Read {page}.", "Goal: land #2600 from agent/claude/x, see https://a.b/c/d.md"):
            with self.subTest(text=text):
                self.assertEqual(self.check(text), [])
        self.assertEqual(self.check("Read AGENTS.md and factory/agent/clear_self.py."), [])

    def test_a_file_over_the_cap_is_named_with_its_size_and_the_cap(self) -> None:
        big = self.put("state.md", clear_session.MAX_NAMED_FILE + 1)
        [bad] = self.check(f"Read `{big}`.")
        self.assertIn(f"{big} is 100,001 bytes, over 100,000", bad)

    def test_a_missing_file_is_refused(self) -> None:
        name = "factory/agent/no-such-note.md"
        self.assertEqual(self.check(f"Read {name}."), [f"{name} is named and is not there"])

    def test_the_ready_check_refuses_and_a_check_that_breaks_goes_on(self) -> None:
        with self.assertRaisesRegex(clear_session.Refused, "is not there"):
            clear_session.ready(self.naming("/no/such/file.md"), True, self.world)
        with mock.patch.object(clear_session, "named_file_problems", side_effect=OSError("stat failed")):
            self.assertIn("ready to clear", clear_session.ready(self.naming("/no/such/file.md"), True, self.world))
        self.assertTrue(any("were not checked (stat failed)" in line for line in self.out))


class Clear(Base):
    def test_unknown_name_refused(self) -> None:
        self.make_ready()
        self.assertIn("no running session", self.refused(clear_session.clear, "nobody", True, self.world))

    def test_registry_name_without_title_record_found(self) -> None:
        (self.base / "titles" / f"{PID}.json").unlink()
        self.registry("idle")  # why: hart-7a is in the registry only, as for a session that never ran make tab
        rec = clear_session.find_target("hart-7a", [])
        self.assertEqual((rec.pid, rec.title), (PID, ""))
        self.make_ready()
        self.assertEqual(clear_session.check_target("HART-7A", self.world)[0].pid, PID)

    def test_registry_name_of_dead_pid_refused(self) -> None:
        (self.base / "titles" / f"{PID}.json").unlink()
        dead = 2**22 + 12345
        entry = {"pid": dead, "sessionId": "s-dead", "name": "gone", "status": "idle"}
        (self.base / "sessions" / f"{dead}.json").write_text(json.dumps(entry), encoding="utf-8")
        self.assertIn("no running session", self.refused(clear_session.find_target, "gone", []))

    def test_ambiguous_name_refused(self) -> None:
        self.title("hart-test lead", "hart-9z", pid=os.getppid())
        self.assertIn("names 2 sessions", self.refused(clear_session.check_target, "hart-test lead", self.world))

    def test_busy_session_refused(self) -> None:
        self.make_ready()
        self.registry("busy")
        self.assertIn("not idle", self.refused(clear_session.clear, "hart-test lead", True, self.world))

    def test_missing_registry_refused(self) -> None:
        (self.base / "sessions" / f"{PID}.json").unlink()
        self.assertIn("no readable entry", self.refused(clear_session.clear, "hart-7a", True, self.world))

    def test_missing_marker_refused(self) -> None:
        self.assertIn("no ready marker", self.refused(clear_session.clear, "hart-7a", True, self.world))

    def test_stale_marker_refused(self) -> None:
        self.make_ready()
        self.set_marker(at=(datetime.now().astimezone() - timedelta(minutes=11)).isoformat())
        self.assertIn("older than", self.refused(clear_session.clear, "hart-7a", True, self.world))

    def test_marker_of_earlier_session_refused(self) -> None:
        self.make_ready()
        self.registry("idle", session=NEW)
        self.assertIn("another session", self.refused(clear_session.clear, "hart-7a", True, self.world))

    def test_marker_used_by_the_recap_clear_is_success(self) -> None:
        self.make_ready()
        self.assertTrue(clear_session.recap({"source": "clear", "session_id": NEW}, self.world))
        self.registry("idle", session=NEW)  # why: the owner's /clear used the marker just before this run
        self.assertEqual(clear_session.clear("hart-7a", False, self.world), 0)
        self.assertIn(f"already cleared with the recap (new session {NEW[:8]})", self.out[-1])
        self.assertEqual(self.fake.typed, [])

    def test_marker_used_by_the_recap_clear_before_the_registry_moves_is_success(self) -> None:
        self.make_ready()
        clear_session.recap({"source": "clear", "session_id": NEW}, self.world)
        transcript = self.base / "projects" / "p" / f"{NEW}.jsonl"
        transcript.parent.mkdir()
        rec = {"type": "derived-from", "sessionId": NEW, "sessions": [{"id": SESSION, "via": "clear"}]}
        transcript.write_text(json.dumps(rec) + "\n", encoding="utf-8")
        self.assertEqual(clear_session.clear("hart-7a", True, self.world), 0)
        self.assertIn("already cleared with the recap", self.out[-1])

    def test_marker_used_by_another_session_refused(self) -> None:
        self.make_ready()
        self.set_marker(used="2026-12-14T09:30:00-05:00", by="77777777-6666-5555-4444-333333333333")
        self.assertIn("used", self.refused(clear_session.clear, "hart-7a", True, self.world))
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

    def test_unknown_child_process_refused(self) -> None:
        self.make_ready()
        self.fake.children.append((70004, "node server.js"))
        self.assertIn("process 70004", self.refused(clear_session.clear, "hart-7a", True, self.world))

    def test_typed_input_refused(self) -> None:
        self.make_ready()
        self.fake.screen = EMPTY_SCREEN.replace("│ >    │", "│ > half a question │")
        self.assertIn("not empty", self.refused(clear_session.clear, "hart-7a", True, self.world))

    def test_no_prompt_on_screen_refused(self) -> None:
        self.make_ready()
        self.fake.screen = "Do you want to proceed?\n 1. Yes\n 2. No\n"
        self.assertIn("not empty", self.refused(clear_session.clear, "hart-7a", True, self.world))

    def test_no_automation_permission_refused(self) -> None:
        self.make_ready()
        self.fake.osascript_code = 1
        self.assertIn("Automation", self.refused(clear_session.clear, "hart-7a", True, self.world))

    def test_dry_run_types_nothing(self) -> None:
        self.make_ready()
        self.assertEqual(clear_session.clear("hart-test lead", True, self.world), 0)
        self.assertEqual(self.fake.typed, [])
        self.assertIn("DRY: every check passed", self.out[-1])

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

    def test_no_continue_prompt_over_typed_input(self) -> None:
        self.make_ready()
        payload = {"source": "clear", "session_id": NEW}

        def typed() -> None:
            self.log_cleared()
            clear_session.recap(payload, self.world)
            self.fake.screen = EMPTY_SCREEN.replace("│ >    │", "│ > hi │")  # why: the owner typed in the meantime

        self.fake.on_type = typed
        self.assertEqual(clear_session.clear("hart-7a", False, self.world), 1)
        self.assertEqual(self.fake.typed, ["/clear"])
        self.assertIn("was not typed", self.out[-1])

    def test_no_title_types_no_rename(self) -> None:
        self.assertEqual(clear_session.resume(TTY, self.world, "  "), True)
        self.assertEqual(self.fake.typed, [clear_session.CONTINUE])

    def test_input_not_clearing_after_the_rename_stops_before_the_prompt(self) -> None:
        def busy() -> None:
            self.fake.screen = EMPTY_SCREEN.replace("│ >    │", "│ > /r │")

        self.fake.on_any_type = busy
        self.assertEqual(clear_session.resume(TTY, self.world, "hart-test lead"), False)
        self.assertEqual(self.fake.typed, ["/rename hart-test lead"])

    def test_no_cleared_line_times_out(self) -> None:
        self.make_ready()
        self.log_cleared(age=timedelta(minutes=5))  # why: an older /clear of the same session does not count
        self.log_cleared(name="hart-9z")  # why: nor another session's
        self.assertEqual(clear_session.clear("hart-7a", False, self.world, timeout=2), 1)
        self.assertIn("no 'cleared' line for hart-7a", self.out[-1])

    def test_unseen_clear_queued_behind_a_turn_keeps_the_recap(self) -> None:
        # why: a /clear typed into a busy turn runs when that turn ends; a tool call before then must not spend it
        self.make_ready()
        self.assertEqual(clear_session.clear("hart-7a", False, self.world, timeout=2), 1)
        self.assertIn("typing", self.marker())
        self.assertIn("/clear was typed before Bash ran", clear_session.spend("Bash", self.world))
        self.assertNotIn("why", self.marker())
        self.log_cleared()  # why: the turn ends and the queued /clear runs
        self.assertIn(
            "Recap from before /clear", clear_session.recap({"source": "clear", "session_id": NEW}, self.world)
        )
        self.assertTrue(self.marker()["used"])

    def test_failed_type_leaves_the_marker_spendable(self) -> None:
        self.make_ready()
        real = clear_session.iterm

        def fail_type(tty: str, action: str, w: Any, words: str = "") -> str:
            if action == "type":
                raise clear_session.Refused("AppleScript to iTerm2 failed: lost")
            return real(tty, action, w, words)

        with mock.patch.object(clear_session, "iterm", side_effect=fail_type):
            self.assertIn("lost", self.refused(clear_session.clear, "hart-7a", False, self.world))
        self.assertNotIn("typing", self.marker())
        self.assertIn("ready marker spent (Read ran after it)", clear_session.spend("Read", self.world))

    def test_cleared_without_recap_says_so(self) -> None:
        self.make_ready()
        self.fake.on_type = self.log_cleared
        self.assertEqual(clear_session.clear("hart-7a", False, self.world, timeout=2), 1)
        self.assertIn("without the recap (the hook did not mark", self.out[-1])

    def test_session_without_registry_name_refused(self) -> None:
        self.make_ready()
        entry = {"pid": PID, "sessionId": SESSION, "status": "idle"}
        (self.base / "sessions" / f"{PID}.json").write_text(json.dumps(entry), encoding="utf-8")
        self.assertIn("no name", self.refused(clear_session.clear, "hart-test lead", True, self.world))

    def test_lock_of_a_dead_run_is_taken(self) -> None:
        self.make_ready()
        for text in ("999999", str(PID), ""):  # why: only a kernel lock counts, never what the file says
            with self.subTest(text=text):
                path = self.dead_lock(text)
                self.assertEqual(clear_session.clear("hart-7a", True, self.world), 0)
                self.assertTrue(path.exists())

    def test_two_waiters_on_the_lock_of_a_dead_run_one_gets_it(self) -> None:
        self.dead_lock()
        second = clear_session.lock(PID, os.environ)
        got: list[str] = []
        judged: list[int] = []

        def enter_second() -> None:
            try:
                second.__enter__()
            except clear_session.Refused as err:
                got.append(str(err))
            else:
                self.addCleanup(second.__exit__, None, None, None)
                got.append("second")

        def dead(pid: int) -> bool:
            judged.append(pid)
            if len(judged) == 1:  # why: the second waiter comes in while the first still judges the old holder
                enter_second()
            return False

        with mock.patch.object(session_registry, "alive", side_effect=dead):
            with clear_session.lock(PID, os.environ):
                if not got:
                    enter_second()
                self.assertIn("another clear-session runs", "".join(got))
                self.assertFalse(self.try_lock())
            self.assertTrue(self.try_lock())

    def test_a_killed_run_frees_the_lock_and_its_child_does_not_hold_it(self) -> None:
        code = (
            "import os, subprocess, sys, time; sys.path[:0] = sys.argv[1:]; import clear_session\n"
            f"with clear_session.lock({PID}, os.environ):\n"
            "    child = subprocess.Popen(['sleep', '60'], close_fds=False, stdout=subprocess.DEVNULL)\n"
            "    print(child.pid, flush=True)\n"
            "    time.sleep(60)\n"
        )
        with subprocess.Popen([sys.executable, "-c", code, *sys.path], stdout=subprocess.PIPE, text=True) as run:
            try:
                assert run.stdout is not None
                child = int(run.stdout.readline())
                self.addCleanup(self.end, child)
                self.assertFalse(self.try_lock())
            finally:
                run.kill()
        self.assertTrue(self.try_lock())

    def end(self, pid: int) -> None:
        with contextlib.suppress(ProcessLookupError):
            os.kill(pid, signal.SIGKILL)

    def test_a_lock_the_system_cannot_give_refused(self) -> None:
        self.make_ready()
        with mock.patch.object(fcntl, "flock", side_effect=OSError(errno.ENOLCK, "no locks")):
            self.assertIn("could not be taken", self.refused(clear_session.clear, "hart-7a", False, self.world))
        self.assertEqual(self.fake.typed, [])

    def test_the_lock_file_names_its_holder(self) -> None:
        path = self.dead_lock("99999999999")
        with clear_session.lock(PID, os.environ):
            self.assertEqual(path.read_text(encoding="utf-8"), str(os.getpid()))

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

    def test_a_name_that_doubles_or_goes_between_the_lookups_refused(self) -> None:
        a, b = self.two_ready()
        for second, words in (([a, b], "names 2 sessions"), ([], "no running session")):
            with self.subTest(words=words), self.lookups([a], second):
                self.assertIn(words, self.refused(clear_session.clear, "moved", False, self.world, 2))
        self.assertEqual(self.fake.typed, [])

    def test_git_watcher_is_not_an_open_task(self) -> None:
        self.fake.children.append((70002, '/bin/sh -c exec 3<&0; "$@" & watcher=$!; wait sh /usr/bin/git -c x log'))
        self.make_ready()
        self.assertEqual(clear_session.clear("hart-7a", True, self.world), 0)

    def test_held_lock_refused(self) -> None:
        self.make_ready()
        self.hold_lock()
        self.assertIn("another clear-session", self.refused(clear_session.clear, "hart-7a", False, self.world))
        self.assertEqual(self.fake.typed, [])


class Recap(Base):
    def test_recap_only_on_clear(self) -> None:
        self.make_ready()
        self.assertEqual(clear_session.recap({"source": "startup", "session_id": NEW}, self.world), "")
        self.assertNotIn("used", self.marker())

    def test_stale_marker_gives_no_recap_and_says_why(self) -> None:
        self.make_ready()
        self.set_marker(at=(datetime.now().astimezone() - timedelta(minutes=30)).isoformat())
        self.assertEqual(clear_session.recap({"source": "clear", "session_id": NEW}, self.world), "")
        self.assertIn("older than", self.marker()["why"])
        self.set_marker(at=datetime.now().astimezone().isoformat(timespec="seconds"))
        self.assertIn(
            "is spent: the ready marker is older", self.refused(clear_session.clear, "hart-7a", True, self.world)
        )

    def test_clear_without_marker_writes_nothing(self) -> None:
        self.assertEqual(clear_session.recap({"source": "clear", "session_id": NEW}, self.world), "")
        self.assertEqual(list((self.base / "clear").iterdir()), [])

    def sweep(self) -> Any:
        spec = importlib.util.spec_from_file_location("sweep_for_clear_test", SWEEP)
        assert spec is not None and spec.loader is not None
        mod = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(mod)
        return mod

    def test_session_start_hook_gives_the_recap_on_clear_only(self) -> None:
        self.make_ready()
        sweep = self.sweep()
        self.assertEqual(sweep.clear_recap({"source": "startup", "session_id": NEW}), [])
        (text,) = sweep.clear_recap({"source": "clear", "session_id": NEW})
        self.assertIn("Recap from before /clear", text)
        self.assertIn("D1214-a2b3", text)
        self.assertEqual(sweep.clear_recap({"source": "clear", "session_id": NEW}), [])

    def test_recap_comes_even_when_the_name_line_fails(self) -> None:
        self.make_ready()
        project = self.base / "project"
        (project / "factory/agent").mkdir(parents=True)
        (project / "factory/agent/session_line.py").write_text("def line(sid, project):\n    raise OSError('boom')\n")
        lines = self.sweep().session_line(str(project), {"source": "clear", "session_id": NEW})
        self.assertIn("name not read (OSError: boom)", lines[0])
        self.assertIn("Recap from before /clear", lines[1])


class Screen(unittest.TestCase):
    def test_prompt_styles(self) -> None:
        self.assertTrue(clear_session.input_empty("────\n❯ \n────\n  status line\n"))
        self.assertFalse(clear_session.input_empty("────\n❯ \nsecond line of input\n────\n"))
        self.assertFalse(clear_session.input_empty("────\n❯ /clea\n────\n"))
        self.assertFalse(clear_session.input_empty("────\n❯ x\n────\n"))
        self.assertFalse(clear_session.input_empty(""))

    def test_placeholder_hint_counts_as_empty(self) -> None:
        hint = '────\n❯ Try "write a test for <filepath>"\n────\n  status line\n'
        self.assertTrue(clear_session.input_empty(hint))
        self.assertTrue(clear_session.input_empty('╭──╮\n│ > Try "fix lint errors" │\n╰──╯\n'))
        self.assertFalse(clear_session.input_empty('────\n❯ Try "fix lint errors" now\n────\n'))
        self.assertFalse(clear_session.input_empty('────\n❯ Try "a"\nmore text\n────\n'))
        # why: a hint cut off by the screen edge or wrapped is not the whole hint: refuse
        self.assertFalse(clear_session.input_empty('────\n❯ Try "write a test for\n────\n'))
        self.assertFalse(clear_session.input_empty('────\n❯ Try "write a test for\n<filepath>"\n────\n'))


def cells(*runs: tuple[str, bool]) -> list[list[list[object]]]:
    # why: a screen as iterm_cells.py prints it: a border, the prompt line, a border; runs are (text, faint)
    prompt = [["❯", False], [" ", False], *([ch, faint] for text, faint in runs for ch in text)]
    return [[[c, True] for c in "────"], prompt, [[c, True] for c in "────"]]


class Styled(Base):
    def empty(self, *runs: tuple[str, bool], plain: str = "") -> bool:
        self.fake.screen = plain
        self.fake.cells = cells(*runs)
        return clear_session.screen_input_empty(TTY, self.world)

    def test_faint_suggestion_is_empty(self) -> None:
        plain = "────\n❯ close #2715 once #2728 lands\n────\n"
        self.assertTrue(self.empty(("close #2715 once #2728 lands", True), plain=plain))

    def test_normal_text_is_typed(self) -> None:
        self.assertFalse(self.empty(("close #2715", False), plain="────\n❯ close #2715\n────\n"))

    def test_normal_try_text_is_typed_when_style_is_known(self) -> None:
        plain = '────\n❯ Try "fix lint errors"\n────\n'
        self.assertFalse(self.empty(('Try "fix lint errors"', False), plain=plain))

    def test_normal_and_faint_mixed_is_typed(self) -> None:
        plain = "────\n❯ /clear and more\n────\n"
        self.assertFalse(self.empty(("/clear", False), (" and more", True), plain=plain))
        self.assertFalse(self.empty(("hint ", True), ("x", False), plain=plain))

    def test_faint_hint_with_pipe_is_empty(self) -> None:
        self.assertTrue(self.empty(("grep foo | wc -l > x", True)))

    def test_no_style_data_accepts_the_try_hint(self) -> None:
        self.fake.screen = '────\n❯ Try "fix lint errors"\n────\n'
        self.assertIsNone(clear_session.styled_screen(TTY, self.world))
        self.assertTrue(clear_session.screen_input_empty(TTY, self.world))

    def test_no_style_data_refuses_other_text(self) -> None:
        self.fake.screen = "────\n❯ close #2715 once #2728 lands\n────\n"
        self.assertFalse(clear_session.screen_input_empty(TTY, self.world))

    def test_unreadable_style_data_falls_back(self) -> None:
        self.fake.cells = "not cells"
        self.fake.screen = "────\n❯ typed\n────\n"
        self.assertFalse(clear_session.screen_input_empty(TTY, self.world))


class ItermCells(unittest.TestCase):
    # why: iTerm2 raises IndexError in string_at and gives None in style_at past the written cells; the reader died there
    class Line:
        def __init__(self, text: str, faint_from: int) -> None:
            self.text, self.faint_from = text, faint_from

        def string_at(self, x: int) -> str:
            if x >= len(self.text):
                raise IndexError(x)
            return self.text[x]

        def style_at(self, x: int) -> Any:
            if x >= len(self.text):
                return None
            return mock.Mock(faint=x >= self.faint_from)

    def test_cells_past_the_written_text_are_blank(self) -> None:
        spec = importlib.util.spec_from_file_location(
            "iterm_cells", Path(clear_session.__file__).with_name("iterm_cells.py")
        )
        assert spec is not None and spec.loader is not None
        mod = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(mod)
        got = mod.cells(self.Line("❯ ask me", 2), 12)
        self.assertEqual(len(got), 12)
        self.assertEqual(got[0], ["❯", False])
        self.assertEqual(got[2], ["a", True])
        self.assertEqual(got[10], [" ", False])
        self.assertTrue(
            clear_session.input_empty(
                clear_session.blank_faint(got) and "────\n" + clear_session.blank_faint(got) + "\n────\n", hint=False
            )
        )


if __name__ == "__main__":
    unittest.main()
