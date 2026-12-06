from __future__ import annotations

import importlib.util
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

ROOT = hartlib.root.REPO_ROOT
spec = importlib.util.spec_from_file_location("hart_progress_stop_test", ROOT / ".claude/hooks/progress_stop.py")
assert spec is not None and spec.loader is not None
STOP = importlib.util.module_from_spec(spec)
sys.modules[spec.name] = STOP
spec.loader.exec_module(STOP)


def sh(*args: str, cwd: str | Path) -> None:
    subprocess.run(args, cwd=cwd, check=True, capture_output=True, text=True)


class Reason(unittest.TestCase):
    def setUp(self) -> None:
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        base = Path(os.path.realpath(tmp.name))
        self.main, self.tree = base / "repo", base / "repo/.claude/worktrees/agent-s1"
        self.main.mkdir()
        sh("git", "init", "-q", "-b", "main", cwd=self.main)
        sh(
            "git",
            "-c",
            "user.email=t@example.invalid",
            "-c",
            "user.name=t",
            "commit",
            "-q",
            "--allow-empty",
            "-m",
            "init",
            cwd=self.main,
        )
        sh("git", "worktree", "add", "-q", "--detach", str(self.tree), cwd=self.main)
        (self.main / ".claude/agents").mkdir(parents=True)
        (self.main / ".claude/agents/tool-fixer.md").write_text("x\n")
        self.transcript = base / "t.jsonl"
        start = time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime(time.time() - 60))
        rows = [
            {"type": "assistant", "timestamp": start, "message": {"id": f"m{n}"}} for n in range(STOP.MIN_TURNS + 1)
        ]
        self.transcript.write_text("".join(json.dumps(r) + "\n" for r in rows))

    def reason(self) -> str:
        return STOP.reason(
            {"agent_type": "tool-fixer", "cwd": str(self.tree), "agent_transcript_path": str(self.transcript)}
        )

    def test_no_progress_file_asks_for_one_in_the_worktree(self) -> None:
        why = self.reason()
        self.assertIn(f"{self.tree / STOP.PROGRESS}/tool-fixer-<topic>.md", why)
        self.assertIn("the worktree sweep keeps it", why)

    def test_a_progress_file_in_the_worktree_lets_the_stop_go(self) -> None:
        (self.tree / STOP.PROGRESS).mkdir(parents=True)
        (self.tree / STOP.PROGRESS / "tool-fixer-lane.md").write_text("done\n")
        self.assertEqual(self.reason(), "")

    def test_a_progress_file_in_the_main_checkout_lets_the_stop_go(self) -> None:
        (self.main / STOP.PROGRESS).mkdir(parents=True)
        (self.main / STOP.PROGRESS / "tool-fixer-lane.md").write_text("done\n")
        self.assertEqual(self.reason(), "")

    def test_a_file_older_than_the_transcript_does_not_count(self) -> None:
        old = self.tree / STOP.PROGRESS / "tool-fixer-lane.md"
        old.parent.mkdir(parents=True)
        old.write_text("old\n")
        stamp = time.time() - 3600
        os.utime(old, (stamp, stamp))
        self.assertNotEqual(self.reason(), "")


if __name__ == "__main__":
    unittest.main()
