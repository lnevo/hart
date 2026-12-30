""".claude/hooks/worktree_sweep.py: session start never waits for the sweep, one sweep runs at a time, and a part that
fails is one line. A fake factory/ship.py stands in for the sweep."""

from __future__ import annotations

import io
import json
import os
import subprocess
import sys
import tempfile
import time
import unittest
from unittest import mock
from pathlib import Path

sys.path[:0] = [
    str(p / "tools/hartlib/src") for p in Path(__file__).resolve().parents if (p / "tools/hartlib/src").is_dir()
][:1] or sys.exit(f"no tools/hartlib/src above {__file__}")
import hartlib.root  # noqa: E402

hartlib.root.use("factory/audit/tests")
from repo_template import load_module  # noqa: E402

ROOT = hartlib.root.REPO_ROOT
HOOK = load_module("worktree_sweep_hook_test", ROOT / ".claude/hooks/worktree_sweep.py")


def run_start(case: unittest.TestCase, cwd: str, source: str, **said: list[str]) -> list[str]:
    event = {"hook_event_name": "SessionStart", "source": source, "cwd": cwd, "session_id": "s1"}
    names = ("main_checkout_line", "session_line", "clock_line", "memory_line")
    # why: a session start trims the block log, and must not trim the real one
    env = {"CLAUDE_PROJECT_DIR": cwd, "HART_BLOCK_LOG": "/nonexistent/blocks.jsonl"}
    out = io.StringIO()
    with (
        mock.patch.dict(os.environ, env),
        mock.patch.object(HOOK, "start_sweep", return_value=[]),
        mock.patch.object(HOOK, "start_orient", return_value=None),
        mock.patch.multiple(HOOK, **{n: mock.Mock(return_value=said.get(n, [])) for n in names}),
        mock.patch.object(sys, "stdin", io.StringIO(json.dumps(event))),
        mock.patch.object(sys, "stdout", out),
    ):
        case.assertEqual(HOOK.main(), 0)
        HOOK.session_line.assert_called_once_with(cwd, event)
    return json.loads(out.getvalue())["hookSpecificOutput"]["additionalContext"].splitlines()


class SweepLines(unittest.TestCase):
    def project(self, body: str) -> str:
        """A project folder whose sweep script runs ``body``."""
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        script = Path(tmp.name) / "factory/ship.py"
        script.parent.mkdir(parents=True)
        script.write_text(f"import sys, time\n{body}\n", encoding="utf-8")
        return tmp.name

    def test_a_failure_is_one_line_with_its_last_error(self) -> None:
        project = self.project('print("removed a"); sys.stderr.write("Traceback\\nOSError: disk full\\n"); sys.exit(1)')
        self.assertEqual(
            HOOK.sweep_lines(project, project),
            HOOK.Lines(["removed a"], ["Worktree sweep failed: OSError: disk full; run make housekeeping"]),
        )

    def test_the_sweep_is_factory_ship_sweep_run_in_the_sessions_folder(self) -> None:
        project = self.project('import os; print("removed " + " ".join(sys.argv[1:]) + " in " + os.getcwd())')
        with tempfile.TemporaryDirectory() as there:
            (lines,) = HOOK.sweep_lines(project, there).details
            self.assertEqual(lines, f"removed sweep --budget {HOOK.BUDGET} in {os.path.realpath(there)}")
            self.assertEqual(HOOK.WORKTREES_SCRIPT, "factory/ship.py")
            gone = os.path.join(there, "gone")  # a session folder that no longer exists: the project's folder runs it
            (lines,) = HOOK.sweep_lines(project, gone).details
            self.assertTrue(lines.endswith(f" in {os.path.realpath(project)}"))


class DetachedSweep(unittest.TestCase):
    """Session start does not wait for the sweep: it shows the last finished one and starts the next, one at a time."""

    def setUp(self) -> None:
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name).resolve()
        self.project, self.cwd = self.root / "project", self.root / "cwd"
        (self.project / "factory").mkdir(parents=True)
        self.cwd.mkdir()

    def ship(self, body: str) -> None:
        text = f"import os, sys, time\nfrom pathlib import Path\nroot = Path({str(self.root)!r})\n{body}\n"
        (self.project / "factory/ship.py").write_text(text, encoding="utf-8")

    def wait(self, ready) -> None:
        end = time.monotonic() + 20
        while not ready():
            self.assertLess(time.monotonic(), end, "the detached sweep did not get there")
            time.sleep(0.05)

    def locked(self) -> bool:
        with HOOK.one_sweep(self.project / HOOK.RUNNING) as held:
            return held is None

    def test_the_start_does_not_wait_and_the_next_one_shows_what_the_sweep_did(self) -> None:
        self.ship(
            "while not (root / 'go').exists(): time.sleep(0.05)\n"
            "print('removed a; saved'); print('kept ' + os.getcwd() + ': changes')"
        )
        self.assertEqual(HOOK.last_sweep(str(self.project)), [])
        self.assertEqual(HOOK.start_sweep(str(self.project), str(self.cwd)), [])
        self.assertEqual(HOOK.last_sweep(str(self.project)), [])
        (self.root / "go").touch()
        self.wait((self.project / HOOK.LAST).exists)
        (line,) = HOOK.last_sweep(str(self.project))
        self.assertRegex(
            line, r"^Last finished \d{4}-\d\d-\d\d \d\d:\d\d: Worktree sweep: removed 1, kept 1 \(1 need a"
        )
        self.assertIn(f"kept {self.cwd}: changes", (self.project / HOOK.LOG).read_text(encoding="utf-8"))

    def test_the_detached_run_sits_in_the_project_so_the_sweep_finds_it_in_use(self) -> None:
        self.ship("")
        with (
            # why: the hook's git call goes through Popen too
            mock.patch.object(HOOK, "main_folder", return_value=self.project),
            mock.patch.object(HOOK.subprocess, "Popen") as popen,
        ):
            self.assertEqual(HOOK.start_sweep(str(self.project), str(self.cwd)), [])
        (argv,), kw = popen.call_args
        self.assertEqual(argv[2:], ["sweep", str(self.project), str(self.cwd)])
        self.assertEqual((kw["cwd"], kw["start_new_session"]), (str(self.project), True))
        self.assertEqual({kw[k] for k in ("stdin", "stdout", "stderr")}, {subprocess.DEVNULL})

    def test_a_second_sweep_does_not_run_beside_the_first(self) -> None:
        self.ship("(root / 'ran').touch()")
        with HOOK.one_sweep(self.project / HOOK.RUNNING):
            self.assertEqual(HOOK.run_sweep(str(self.project), str(self.cwd)), 0)
        self.assertFalse((self.root / "ran").exists() or (self.project / HOOK.LAST).exists())
        HOOK.run_sweep(str(self.project), str(self.cwd))
        self.assertTrue((self.root / "ran").exists() and (self.project / HOOK.LAST).exists())

    def test_a_sweep_that_outlives_its_killed_run_still_shuts_the_next_one_out(self) -> None:
        self.ship("(root / 'pid').write_text(str(os.getpid()) + '.'); time.sleep(60)")
        argv = [sys.executable, HOOK.__file__, "sweep", str(self.project), str(self.cwd)]
        with subprocess.Popen(argv) as run:
            pid_file = self.root / "pid"
            self.wait(lambda: pid_file.exists() and pid_file.read_text().endswith("."))
            run.kill()
        self.assertTrue(self.locked())
        os.kill(int(pid_file.read_text()[:-1]), 9)
        self.wait(lambda: not self.locked())


def alive(pid: int) -> bool:
    try:
        os.kill(pid, 0)
    except ProcessLookupError:
        return False
    return True


class LanesAtSessionStart(unittest.TestCase):
    def test_a_timeout_also_stops_the_child_lanes_started(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            pid_file = Path(tmp) / "child.pid"
            script = Path(tmp) / HOOK.LANES_SCRIPT
            script.parent.mkdir(parents=True)
            script.write_text(
                "import subprocess, sys, time\n"
                "child = subprocess.Popen([sys.executable, '-c', 'import time; time.sleep(30)'])\n"
                f"open({str(pid_file)!r}, 'w').write(str(child.pid))\n"
                "time.sleep(30)\n",
                encoding="utf-8",
            )
            with mock.patch.object(HOOK, "LANES_TIMEOUT", 1.5):
                started = HOOK.start_lanes(tmp)
                assert started is not None
                got = list(HOOK.lanes_lines(*started))
            self.assertEqual(got, ["Lanes took over 1.5 s and were stopped; run make orient"])
            pid = int(pid_file.read_text(encoding="utf-8"))
            deadline = time.monotonic() + 5
            while time.monotonic() < deadline and alive(pid):
                time.sleep(0.05)
            self.assertFalse(alive(pid), "the grandchild outlived the timeout")


class SessionLineAtStart(unittest.TestCase):
    def test_the_owner_inbox_is_first_and_a_broken_one_never_stops_the_start(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            script = Path(tmp) / HOOK.OWED_SCRIPT
            script.parent.mkdir(parents=True)
            for body, want in (('return ["For " + session]', ["For s1"]), ("raise ValueError", [])):
                script.write_text(f"def bulletin_lines(session):\n    {body}\n")
                got = run_start(self, tmp, "startup", session_line=["This session"], clock_line=["Now"])
                self.assertEqual(got, [*want, "This session", "Now"])


if __name__ == "__main__":
    unittest.main()
