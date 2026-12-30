""".claude/hooks/worktree_sweep.py: the order of the session-start lines, and a part that fails or hangs is one line."""

from __future__ import annotations

import io
import json
import os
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
    out = io.StringIO()
    with (
        mock.patch.dict(os.environ, {"CLAUDE_PROJECT_DIR": cwd}),
        mock.patch.object(HOOK, "start_orient", return_value=None),
        mock.patch.multiple(HOOK, **{n: mock.Mock(return_value=said.get(n, [])) for n in names}),
        mock.patch.object(sys, "stdin", io.StringIO(json.dumps(event))),
        mock.patch.object(sys, "stdout", out),
    ):
        case.assertEqual(HOOK.main(), 0)
        HOOK.session_line.assert_called_once_with(cwd, event)
    return json.loads(out.getvalue())["hookSpecificOutput"]["additionalContext"].splitlines()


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
