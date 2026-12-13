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

    def read_only_stop(self, agent: str, written: Path, stop_hook_active: bool = False) -> str:
        call = {"type": "tool_use", "name": "Bash", "input": {"command": f"cat > {written}"}}
        row = {"type": "assistant", "message": {"id": "w", "content": [call]}}
        rows = self.transcript.read_text() + json.dumps(row) + "\n"
        self.transcript.write_text(rows)
        payload = {"agent_type": agent, "cwd": str(self.main), "agent_transcript_path": str(self.transcript)}
        return STOP.reason({**payload, "stop_hook_active": stop_hook_active})

    def test_a_read_only_agent_stop_archives_the_file_it_wrote(self) -> None:
        (self.main / ".claude/agents/finding-verifier.md").write_text("---\ndisallowedTools: Edit, Write\n---\n")
        progress = self.main / STOP.PROGRESS
        progress.mkdir(parents=True)
        mine, other = progress / "finding-verifier-review-9.md", progress / "finding-verifier-review-8.md"
        mine.write_text("verdict\n")
        other.write_text("a parallel run\n")
        brief = {"type": "user", "message": {"content": f"a sibling writes {other}"}}
        self.transcript.write_text(self.transcript.read_text() + json.dumps(brief) + "\n")
        self.assertEqual(self.read_only_stop("finding-verifier", mine), "")
        self.assertFalse(mine.exists())
        self.assertTrue(other.exists())
        self.assertEqual(len(list((progress / "archive").glob("*/finding-verifier-review-9.md"))), 1)

    def test_a_read_only_agent_with_no_file_is_not_asked_for_one(self) -> None:
        (self.main / ".claude/agents/site-reviewer.md").write_text("---\ndisallowedTools: Edit, Write, Agent\n---\n")
        self.assertEqual(self.read_only_stop("site-reviewer", self.main / "elsewhere.md"), "")
        explore = self.main / STOP.PROGRESS / "Explore-scan.md"
        explore.parent.mkdir(parents=True)
        explore.write_text("x\n")
        self.assertEqual(self.read_only_stop("Explore", explore, stop_hook_active=True), "")
        self.assertFalse(explore.exists())

    def test_the_repo_agents_that_cannot_write_are_asked_for_no_progress_file(self) -> None:
        # why: LE-15, a read-only agent's file told it to keep a progress file it had no tool to write
        hartlib.root.use("factory/agent")
        import progress_prune

        agents = sorted((ROOT / ".claude/agents").glob("*.md"))
        read_only = progress_prune.read_only_agents(ROOT)
        self.assertTrue({"advisor", "archive-researcher", "finding-verifier"} <= read_only)
        for path in agents:
            name, text = path.stem, path.read_text(encoding="utf-8")
            with self.subTest(agent=name):
                if name in read_only:
                    self.assertNotIn("Keep `.claude/progress/", text)
                    self.assertIn("Keep no progress file", text)
                    self.assertNotIn("progress file below", text)
                    (self.main / ".claude/agents" / path.name).write_text(text)
                    self.assertEqual(self.read_only_stop(name, self.main / "elsewhere.md"), "")
                else:
                    self.assertIn(f"Keep `.claude/progress/{name}-<topic>.md`", text)


if __name__ == "__main__":
    unittest.main()
