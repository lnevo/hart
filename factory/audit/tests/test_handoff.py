from __future__ import annotations

import json
import os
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

hartlib.root.use("factory/agent")
import handoff  # noqa: E402

ROOT = hartlib.root.REPO_ROOT
HOOK = ROOT / ".claude/hooks/handoff_start.py"


class Record(unittest.TestCase):
    def setUp(self) -> None:
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.base = Path(tmp.name)

    def test_send_then_take_marks_read_once(self) -> None:
        handoff.send("hart-b", "hart-a", "Goal: x", self.base)
        self.assertEqual(handoff.status("hart-b", self.base), "hart-b: from hart-a, waiting")
        self.assertIn("Goal: x", handoff.take("hart-b", self.base))
        self.assertEqual(handoff.take("hart-b", self.base), "")
        self.assertIn("read", handoff.status("hart-b", self.base, live={"hart-b": 1}))
        self.assertIn("session live", handoff.status("hart-b", self.base, live={"hart-b": 1}))

    def test_new_send_clears_read_mark(self) -> None:
        handoff.send("b", "a", "one", self.base)
        handoff.take("b", self.base)
        handoff.send("b", "a", "two", self.base)
        self.assertIn("two", handoff.take("b", self.base))

    def test_unread_blocks_a_second_send(self) -> None:
        handoff.send("b", "a", "one", self.base)
        with self.assertRaises(handoff.HandoffError):
            handoff.send("b", "c", "two", self.base)
        self.assertIn("one", handoff.take("b", self.base))

    def test_expired_unread_can_be_replaced_and_is_not_taken(self) -> None:
        old = time.time() - handoff.MAX_AGE - 10
        handoff.send("b", "a", "old", self.base, now=old)
        self.assertEqual(handoff.take("b", self.base), "")
        self.assertIn("expired", handoff.status("b", self.base))
        handoff.send("b", "c", "new", self.base)
        self.assertIn("new", handoff.take("b", self.base))

    def test_stale_mark_does_not_read_a_new_record(self) -> None:
        t = time.time()
        handoff.send("b", "a", "one", self.base, now=t - 2)
        handoff.take("b", self.base)
        handoff.send("b", "a", "two", self.base, now=t - 1)
        handoff.paths("b", self.base)[1].write_text(str(t - 2), encoding="utf-8")
        self.assertFalse(handoff.is_read("b", self.base))
        self.assertIn("two", handoff.take("b", self.base))

    def test_refuses_self_empty_and_long(self) -> None:
        for to, text in (("desk", "x"), ("b", "  "), ("b", "x" * (handoff.MAX_CHARS + 1))):
            with self.assertRaises(handoff.HandoffError):
                handoff.send(to, "Desk", text, self.base)

    def test_nothing_waiting(self) -> None:
        self.assertEqual(handoff.take("nobody", self.base), "")
        self.assertEqual(handoff.status("nobody", self.base), "nobody: no hand-off")


class Hook(unittest.TestCase):
    def setUp(self) -> None:
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.base = Path(tmp.name)
        sessions = self.base / "home/.claude/sessions"
        sessions.mkdir(parents=True)
        (sessions / "4242.json").write_text(json.dumps({"name": "hart-b", "sessionId": "s"}), encoding="utf-8")

    def run_hook(self, pid: str = "4242") -> subprocess.CompletedProcess[str]:
        env = {
            **os.environ,
            "HOME": str(self.base / "home"),
            "HART_CACHE": str(self.base / "cache"),
            "CLAUDE_PID": pid,
            "CLAUDE_PROJECT_DIR": str(ROOT),
        }
        return subprocess.run(
            [sys.executable, str(HOOK)], input="{}", capture_output=True, text=True, env=env, check=False
        )

    def test_hook_injects_once_and_marks_read(self) -> None:
        handoff.send("hart-b", "hart-a", "Next step: land #5", self.base / "cache")
        first = self.run_hook()
        self.assertEqual(first.returncode, 0, first.stderr)
        self.assertIn("Next step: land #5", json.loads(first.stdout)["hookSpecificOutput"]["additionalContext"])
        self.assertTrue(handoff.is_read("hart-b", self.base / "cache"))
        self.assertEqual(self.run_hook().stdout, "")

    def test_failing_child_is_silent(self) -> None:
        env = {**os.environ, "CLAUDE_PROJECT_DIR": str(self.base / "nowhere"), "HOME": str(self.base / "home")}
        out = subprocess.run(
            [sys.executable, str(HOOK)], input="{}", capture_output=True, text=True, env=env, check=False
        )
        self.assertEqual((out.returncode, out.stdout, out.stderr), (0, "", ""))

    def test_hook_is_silent_without_name_or_handoff(self) -> None:
        for pid in ("4242", "999"):
            out = self.run_hook(pid)
            self.assertEqual((out.returncode, out.stdout), (0, ""))


if __name__ == "__main__":
    unittest.main()
