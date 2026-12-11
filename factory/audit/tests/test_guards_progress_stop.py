from __future__ import annotations

import json
import os
import shutil
import subprocess
import sys
import tempfile
import time
import unittest
from pathlib import Path

sys.path[:0] = [
    str(p / "tools/hartlib/src") for p in Path(__file__).resolve().parents if (p / "tools/hartlib/src").is_dir()
][:1] or sys.exit(f"no tools/hartlib/src above {__file__}")
import hartlib.root  # noqa: E402

hartlib.root.use("factory/audit/tests")

import guards_case  # noqa: E402,F401  # why: points the hooks' block log at a temporary file

ROOT = hartlib.root.REPO_ROOT
GUARD = ROOT / ".claude/hooks/subagent_guard.py"


def turns(n: int, at: str = "2020-01-01T00:00:00.000Z") -> str:
    lines = [{"type": "user", "timestamp": at, "message": {"role": "user"}}]
    for i in range(n):
        lines += [{"type": "assistant", "timestamp": at, "message": {"id": f"m{i}", "role": "assistant"}}] * 2
    return "\n".join(json.dumps(line) for line in lines) + "\n"


class ProgressStop(unittest.TestCase):
    def setUp(self) -> None:
        self.tmp = Path(os.path.realpath(tempfile.mkdtemp()))
        self.addCleanup(shutil.rmtree, self.tmp, True)
        self.main = self.tmp / "main"
        subprocess.run(["git", "init", "-q", str(self.main)], check=True)
        (self.main / ".claude/agents").mkdir(parents=True)
        (self.main / ".claude/agents/tool-fixer.md").write_text("---\nname: tool-fixer\n---\n")
        self.transcript = self.tmp / "agent.jsonl"
        self.transcript.write_text(turns(12))

    def stop(self, **over: object) -> tuple[int, str]:
        payload = {
            "hook_event_name": "SubagentStop",
            "agent_type": "tool-fixer",
            "stop_hook_active": False,
            "cwd": str(self.main),
            "agent_transcript_path": str(self.transcript),
            **over,
        }
        done = subprocess.run(
            [sys.executable, str(GUARD)], input=json.dumps(payload), capture_output=True, text=True, timeout=60
        )
        return done.returncode, done.stdout

    def test_a_long_run_with_no_progress_file_is_asked_to_write_it(self) -> None:
        code, out = self.stop()
        self.assertEqual(0, code)
        answer = json.loads(out)
        self.assertEqual("block", answer["decision"])
        self.assertIn(f"{self.main}/.claude/progress/tool-fixer-<topic>.md", answer["reason"])

    def test_a_progress_file_written_during_the_run_lets_it_stop(self) -> None:
        (self.main / ".claude/progress").mkdir(parents=True)
        (self.main / ".claude/progress/tool-fixer-p-l1.md").write_text("done\n")
        self.assertEqual((0, ""), self.stop())

    def test_a_file_older_than_the_run_does_not_count(self) -> None:
        (self.main / ".claude/progress").mkdir(parents=True)
        old = self.main / ".claude/progress/tool-fixer-old.md"
        old.write_text("old\n")
        os.utime(old, (time.time() - 7200, time.time() - 7200))
        now = time.strftime("%Y-%m-%dT%H:%M:%S.000Z", time.gmtime(time.time() - 60))
        self.transcript.write_text(turns(12, now))
        self.assertEqual("block", json.loads(self.stop()[1])["decision"])

    def test_the_stop_goes_through_when_nothing_should_hold_it(self) -> None:
        self.assertEqual((0, ""), self.stop(stop_hook_active=True))
        self.assertEqual((0, ""), self.stop(agent_type=""))
        self.assertEqual((0, ""), self.stop(agent_type="Explore"))
        self.transcript.write_text(turns(5))
        self.assertEqual((0, ""), self.stop())

    def test_a_read_only_agent_goes_and_its_file_is_archived(self) -> None:
        (self.main / ".claude/agents/advisor.md").write_text("---\nname: advisor\ndisallowedTools: Edit, Write\n---\n")
        self.assertEqual((0, ""), self.stop(agent_type="advisor"))
        note = self.main / ".claude/progress/advisor-choice.md"
        note.parent.mkdir(parents=True)
        note.write_text("answer\n")
        call = {"type": "tool_use", "name": "Bash", "input": {"command": f"cat > {note}"}}
        written = json.dumps({"type": "assistant", "message": {"id": "w", "content": [call]}})
        self.transcript.write_text(self.transcript.read_text() + written + "\n")
        self.assertEqual((0, ""), self.stop(agent_type="advisor"))
        self.assertFalse(note.exists())
        self.assertEqual(1, len(list(self.main.glob(".claude/progress/archive/*/advisor-choice.md"))))

    def test_any_error_lets_the_agent_stop(self) -> None:
        self.assertEqual((0, ""), self.stop(agent_transcript_path=str(self.tmp / "missing.jsonl")))
        self.transcript.write_text("not json\n")
        self.assertEqual((0, ""), self.stop())
        self.assertEqual((0, ""), self.stop(cwd=str(self.tmp / "nowhere")))
        done = subprocess.run(
            [sys.executable, str(GUARD)],
            input='{"hook_event_name": "SubagentStop", "cwd": 5}',
            capture_output=True,
            text=True,
            timeout=60,
        )
        self.assertEqual((0, ""), (done.returncode, done.stdout))


if __name__ == "__main__":
    unittest.main()
