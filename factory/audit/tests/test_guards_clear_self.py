from __future__ import annotations

import json
import os
import subprocess
import sys
import tempfile
import unittest
from datetime import datetime, timedelta
from pathlib import Path

sys.path[:0] = [
    str(p / "tools/hartlib/src") for p in Path(__file__).resolve().parents if (p / "tools/hartlib/src").is_dir()
][:1] or sys.exit(f"no tools/hartlib/src above {__file__}")
import hartlib.root  # noqa: E402

hartlib.root.use("factory/audit/tests")

from guards_case import ROOT, run  # noqa: E402
from test_guards_rules import git_repo  # noqa: E402

SUBAGENT_GUARD = ROOT / ".claude/hooks/subagent_guard.py"
MAIN_GUARD = ROOT / ".claude/hooks/main_guard.py"
GAUGE = ROOT / ".claude/hooks/context_gauge.py"
CLEARS = (
    "make clear-self HANDOVER=/tmp/h.md TASKS=closed",
    "make clear-self HANDOVER=/tmp/h.md TASKS=closed DRY=1",
    "make clear-ready HANDOVER=/tmp/h.md TASKS=closed",
    "make clear-session NAME=hart-1 DRY=1",
    "cd /Users/someone/hart && make clear-self HANDOVER=h TASKS=closed",
    "python3 factory/agent/clear_self.py start --handover h --tasks closed",
    "nohup hart-python factory/agent/clear_self.py wait --pid 1 --session s &",
    "python3 /Users/someone/hart/factory/agent/clear_session.py clear --name hart-1",
    "hart-python factory/ship.py land --pr 2992",  # why: the repo's interpreter wrapper runs a blocked script too
)


class SubagentsCannotClearTheirParent(unittest.TestCase):
    def setUp(self) -> None:
        self.repo = git_repo(self)
        subprocess.run(["git", "-C", self.repo, "checkout", "-q", "-b", "agent/claude/x"], check=True)

    def test_a_subagent_cannot_clear_the_session_whose_pid_it_carries(self) -> None:
        for command in CLEARS:
            with self.subTest(command=command):
                done = run(SUBAGENT_GUARD, command, self.repo, agent="process-engineer", agent_id="a1")
                self.assertEqual(done.returncode, 2, done.stderr)
                self.assertIn("BLOCKED [host-program]", done.stderr)

    def test_the_main_session_may_clear_itself(self) -> None:
        for command in CLEARS[:5]:
            with self.subTest(command=command):
                done = run(MAIN_GUARD, command, self.repo)
                self.assertEqual(done.returncode, 0, done.stderr)

    def test_reading_and_testing_the_clear_code_still_pass_in_a_subagent(self) -> None:
        for command in (
            "grep -n clear-self factory/mk/work.mk",
            'make note TEXT="clear-self tested"',
            "python3 -m unittest factory/audit/tests/test_clear_self.py",
            "sed -n 1,40p factory/agent/clear_session.py",
        ):
            with self.subTest(command=command):
                done = run(SUBAGENT_GUARD, command, self.repo, agent="process-engineer", agent_id="a1")
                self.assertEqual(done.returncode, 0, done.stderr)


class AToolCallAfterClearSelfSpendsTheMarker(unittest.TestCase):
    def hook(self, clear: Path, tool: str = "Read") -> subprocess.CompletedProcess[str]:
        env = dict(os.environ, CLAUDE_PROJECT_DIR=str(ROOT), CLAUDE_PID="4242", HART_CLEAR_DIR=str(clear))
        payload = json.dumps({"hook_event_name": "PreToolUse", "tool_name": tool, "session_id": "s1"})
        return subprocess.run([sys.executable, str(GAUGE)], input=payload, capture_output=True, text=True, env=env)

    def test_the_hook_spends_a_ready_marker_once_and_says_why(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            marker = Path(tmp) / "4242.json"
            at = datetime.now().astimezone().isoformat(timespec="seconds")
            marker.write_text(json.dumps({"pid": 4242, "session": "s1", "tasks": "closed", "at": at}), encoding="utf-8")
            done = self.hook(Path(tmp))
            self.assertEqual(done.returncode, 0, done.stderr)
            text = json.loads(done.stdout)["hookSpecificOutput"]["additionalContext"]
            self.assertIn("ready marker spent (Read ran after it)", text)
            self.assertIn("the session ran Read after make clear-ready", json.loads(marker.read_text())["why"])
            self.assertEqual(self.hook(Path(tmp), "Bash").stdout, "")  # why: the first why stays

    def test_an_old_typed_marker_gives_no_line(self) -> None:
        # why: a /clear left unsent hours ago must not put a line on every later tool call
        with tempfile.TemporaryDirectory() as tmp:
            old = (datetime.now().astimezone() - timedelta(hours=3)).isoformat(timespec="seconds")
            data = {"pid": 4242, "session": "s1", "tasks": "closed", "at": old, "typing": old}
            (Path(tmp) / "4242.json").write_text(json.dumps(data), encoding="utf-8")
            done = self.hook(Path(tmp), "Bash")
            self.assertEqual((done.returncode, done.stdout), (0, ""), done.stderr)

    def test_no_marker_no_output(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            done = self.hook(Path(tmp))
            self.assertEqual((done.returncode, done.stdout, list(Path(tmp).iterdir())), (0, "", []))


if __name__ == "__main__":
    unittest.main()
