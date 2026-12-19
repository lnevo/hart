"""The UserPromptSubmit hook .claude/hooks/owner_questions.py (decision 4 of wiki/projects/housekeeping-rest.md)."""

from __future__ import annotations

import json
import os
import subprocess
import sys
import tempfile
import unittest
from datetime import timedelta
from pathlib import Path

sys.path[:0] = [
    str(p / "tools/hartlib/src") for p in Path(__file__).resolve().parents if (p / "tools/hartlib/src").is_dir()
][:1] or sys.exit(f"no tools/hartlib/src above {__file__}")
import hartlib.root  # noqa: E402

hartlib.root.use("factory/agent")
import events  # noqa: E402

ROOT = hartlib.root.REPO_ROOT
HOOK = ROOT / ".claude/hooks/owner_questions.py"


class Hook(unittest.TestCase):
    def setUp(self) -> None:
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.folder = Path(tmp.name)
        (self.folder / "repo/wiki/projects").mkdir(parents=True)
        self.env = {
            **os.environ,
            "CLAUDE_PROJECT_DIR": str(ROOT),
            "HART_EVENTS_DIR": str(self.folder / "events"),
            "HART_DECISIONS_FILE": str(self.folder / "decisions/answers.jsonl"),
            "HART_REPO": str(self.folder / "repo"),
        }

    def run_hook(self, session: str, env: dict[str, str] | None = None) -> subprocess.CompletedProcess[str]:
        return subprocess.run(
            [sys.executable, str(HOOK)],
            input=json.dumps({"session_id": session, "prompt": "x"}),
            capture_output=True,
            text=True,
            env=env or self.env,
            timeout=60,
        )

    def ask(self, did: str) -> None:
        at = events.now() - timedelta(hours=1)
        events.append("ask", "Keep it?", at=at, folder=self.folder / "events", id=did, options=["Yes", "No"])

    def test_each_waiting_question_prints_once_per_session(self) -> None:
        self.ask("D1209-aaaa")
        first = self.run_hook("s-1")
        self.assertEqual(first.returncode, 0, first.stderr)
        self.assertIn("AskUserQuestion", first.stdout)
        self.assertIn("D1209-aaaa (no project): Keep it?", first.stdout)
        self.assertEqual(self.run_hook("s-1").stdout, "")
        self.ask("D1209-bbbb")
        again = self.run_hook("s-1")
        self.assertIn("D1209-bbbb", again.stdout)
        self.assertNotIn("D1209-aaaa", again.stdout)
        self.assertIn("D1209-aaaa", self.run_hook("s-2").stdout)

    def test_an_answer_recorded_elsewhere_prints_closed_elsewhere_once(self) -> None:
        self.ask("D1209-cccc")
        self.assertIn("D1209-cccc", self.run_hook("s-1").stdout)
        events.append("answer", "D1209-cccc answered", at=events.now(), folder=self.folder / "events", id="D1209-cccc")
        told = self.run_hook("s-1")
        self.assertEqual(told.returncode, 0, told.stderr)
        self.assertIn("closed elsewhere: D1209-cccc = (the pick is not in this machine's answers file)", told.stdout)
        self.assertEqual(self.run_hook("s-1").stdout, "")

    def test_a_missing_tool_never_blocks_the_prompt(self) -> None:
        done = self.run_hook("s-1", {**self.env, "CLAUDE_PROJECT_DIR": str(self.folder)})
        self.assertEqual((done.returncode, done.stdout), (0, ""))
        self.assertIn("owner_questions: no decisions list", done.stderr)
        self.assertIn("owner_questions: no owner_notify list", done.stderr)


if __name__ == "__main__":
    unittest.main()
