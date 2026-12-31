from __future__ import annotations

import json
import os
import subprocess
import tempfile
import unittest
from pathlib import Path

from guards_case import ROOT, call

EDIT_GUARD = ROOT / ".claude/hooks/edit_guard.py"
IDENTITY = ("-c", "user.email=t@example.invalid", "-c", "user.name=t")
STAMP = "hart-main-fetch"


def git(cwd: str, *args: str, code: int = 0) -> None:
    done = subprocess.run(["git", *IDENTITY, *args], cwd=cwd, capture_output=True, text=True)
    assert done.returncode == code, done.stderr


class StaleCopy(unittest.TestCase):
    def setUp(self) -> None:
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        base = os.path.realpath(tmp.name)
        self.other, self.origin, self.main = f"{base}/other", f"{base}/origin.git", f"{base}/repo"
        os.makedirs(f"{self.other}/factory")
        git(base, "init", "-q", "-b", "main", self.other)
        self.write(self.other, "factory/ship.py", "# marker\n")
        for name in ("a.txt", "b.txt", "[a].txt"):
            self.write(self.other, name, "one\ntwo\nthree\n")
        self.commit(self.other, "init")
        git(base, "clone", "-q", "--bare", self.other, self.origin)
        git(self.other, "remote", "add", "origin", self.origin)
        git(base, "clone", "-q", self.origin, self.main)
        self.wt = f"{self.main}/.claude/worktrees/x"
        git(self.main, "worktree", "add", "-q", "-b", "agent/claude/x", self.wt)

    def write(self, top: str, rel: str, text: str) -> None:
        Path(top, rel).write_text(text, encoding="utf-8")

    def commit(self, top: str, message: str) -> None:
        git(top, "add", ".")
        git(top, "commit", "-q", "-m", message)

    def land(self, rel: str, text: str = "main's\ntwo\nthree\n") -> None:
        self.write(self.other, rel, text)
        self.commit(self.other, f"change {rel}")
        git(self.other, "push", "-q", "origin", "main")
        Path(self.main, ".git", STAMP).unlink(missing_ok=True)

    def edit(self, rel: str, top: str = "", **env: str) -> subprocess.CompletedProcess[str]:
        payload = {"tool_name": "Edit", "tool_input": {"file_path": f"{top or self.wt}/{rel}"}, "cwd": self.wt}
        # why: Xcode's own git finds fetch's helper programs by its own path, which guards_case's git link hides
        env = {"CLAUDE_PROJECT_DIR": self.main, "CLAUDE_CODE_REMOTE": "", "PATH": os.environ["PATH"]} | env
        return call(EDIT_GUARD, payload, **env)

    def refused(self, rel: str) -> str:
        done = self.edit(rel)
        self.assertEqual(done.returncode, 2, done.stderr)
        self.assertIn("BLOCKED [edit-stale-copy]", done.stderr)
        self.assertIn(f"main has a newer copy of {rel}", done.stderr)
        return done.stderr

    def passes(self, rel: str, top: str = "", **env: str) -> None:
        done = self.edit(rel, top, **env)
        self.assertEqual((done.returncode, done.stderr), (0, ""))

    def test_refused_until_main_is_merged_and_only_for_the_file_main_changed(self) -> None:
        self.land("a.txt")
        self.assertIn("Do instead: run `make sync-main` in this worktree, then edit", self.refused("a.txt"))
        self.refused("a.txt")
        self.passes("b.txt")
        self.passes("[a].txt")
        git(self.wt, "merge", "-q", "origin/main")
        self.passes("a.txt")

    def test_the_lanes_own_commits_are_not_mains(self) -> None:
        self.write(self.wt, "b.txt", "lane\n")
        self.commit(self.wt, "lane")
        self.land("a.txt")
        self.passes("b.txt")

    def test_uncommitted_changes_are_committed_or_stashed_first(self) -> None:
        self.write(self.wt, "a.txt", "mine\n")
        self.land("a.txt")
        said = self.refused("a.txt")
        self.assertIn("uncommitted changes", said)
        self.assertIn("Do instead: commit this file by name", said)

    def test_a_conflict_is_edited_while_the_merge_is_open(self) -> None:
        self.write(self.wt, "a.txt", "lane's\ntwo\nthree\n")
        self.commit(self.wt, "lane")
        self.land("a.txt")
        self.refused("a.txt")
        git(self.wt, "merge", "-q", "origin/main", code=1)
        self.passes("a.txt")

    def test_a_new_file_the_main_checkout_and_a_detached_head_pass(self) -> None:
        self.write(self.wt, "new.txt", "mine\n")
        self.land("new.txt")
        self.passes("new.txt")
        self.land("a.txt")
        self.passes("a.txt", self.main, CLAUDE_CODE_REMOTE="true")
        self.assertIn("BLOCKED [edit-main-checkout]", self.edit("a.txt", self.main).stderr)
        git(self.wt, "switch", "-q", "--detach")
        self.passes("a.txt")

    def test_a_link_is_judged_by_the_file_it_reaches(self) -> None:
        os.symlink("a.txt", f"{self.wt}/link.txt")
        self.land("a.txt")
        self.assertIn("main has a newer copy of a.txt", self.edit("link.txt").stderr)

    def test_a_failed_fetch_refuses_nothing_and_keeps_what_is_known(self) -> None:
        self.land("a.txt")
        git(self.main, "remote", "set-url", "origin", "/nonexistent/origin.git")
        self.passes("a.txt")
        git(self.main, "remote", "set-url", "origin", self.origin)
        self.passes("a.txt")  # why: one fetch per stamp, failed or not
        git(self.main, "fetch", "-q")
        git(self.main, "remote", "set-url", "origin", "/nonexistent/origin.git")
        Path(self.main, ".git", STAMP).unlink()
        self.refused("a.txt")

    def test_git_that_fails_blocks(self) -> None:
        done = self.edit("a.txt", PATH="/nonexistent")
        self.assertEqual(done.returncode, 2)
        self.assertIn("BLOCKED [guard-error]", done.stderr)

    def test_the_warning_names_other_unmerged_work_once(self) -> None:
        place = {"branch": "agent/claude/y", "pr": 7, "what": "Y", "worktree": None, "files": ["b.txt"]}
        listed = {"version": 1, "written": "2026-12-30T12:00:00", "places": [place]}
        self.write(self.main, ".git/hart-inflight.json", json.dumps(listed))
        said = json.loads(self.edit("b.txt").stdout)["systemMessage"]
        self.assertIn("b.txt is also changed by PR #7 (agent/claude/y): Y", said)
        self.assertIn("whichever ships first lands first, and your make ready merges the other in", said)
        self.assertEqual(self.edit("b.txt").stdout, "")


if __name__ == "__main__":
    unittest.main()
