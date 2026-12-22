"""Closed-unmerged agent branches on origin with no worktree (factory/agent/closed_branches.py); wiki/AGENTS_GIT.md."""

from __future__ import annotations

import importlib.util
import os
import subprocess
import sys
import tempfile
import unittest
from datetime import datetime, timedelta
from pathlib import Path
from types import ModuleType
from unittest import mock

sys.path[:0] = [
    str(p / "tools/hartlib/src") for p in Path(__file__).resolve().parents if (p / "tools/hartlib/src").is_dir()
][:1] or sys.exit(f"no tools/hartlib/src above {__file__}")
import hartlib.root  # noqa: E402

ROOT = hartlib.root.REPO_ROOT
CLOSED_AT = "2026-01-01T12:00:00Z"


def _load(name: str, path: Path) -> ModuleType:
    spec = importlib.util.spec_from_file_location(name, path)
    if spec is None or spec.loader is None:
        raise ImportError(f"cannot load {path}")
    mod = importlib.util.module_from_spec(spec)
    sys.modules[name] = mod  # why: dataclasses look the module up by name
    spec.loader.exec_module(mod)
    return mod


CB = _load("hart_closed_branches_test", ROOT / "factory/agent/closed_branches.py")


def git(*args: str, cwd: str) -> str:
    return subprocess.run(["git", "-C", cwd, *args], check=True, capture_output=True, text=True).stdout.strip()


class Origin(unittest.TestCase):
    def setUp(self) -> None:
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.base = os.path.realpath(tmp.name)
        self.origin, self.main = f"{self.base}/origin.git", f"{self.base}/repo"
        git("init", "-q", "--bare", "-b", "main", self.origin, cwd=self.base)
        git("clone", "-q", self.origin, self.main, cwd=self.base)
        self.ident(self.main)
        git("checkout", "-q", "-b", "main", cwd=self.main)
        git("commit", "-q", "--allow-empty", "-m", "init", cwd=self.main)
        git("push", "-q", "origin", "main", cwd=self.main)
        self.closed: dict[str, list[dict]] | None = {}
        self.open: frozenset[str] | None = frozenset()
        self.number = 0

    @staticmethod
    def ident(repo: str) -> None:
        git("config", "user.email", "t@example.invalid", cwd=repo)
        git("config", "user.name", "t", cwd=repo)

    def commit(self, repo: str, msg: str) -> str:
        git("commit", "-q", "--allow-empty", "-m", msg, cwd=repo)
        return git("rev-parse", "HEAD", cwd=repo)

    def branch(self, name: str, pr_ref: str = "head", extra: int = 0, repo: str | None = None) -> str:
        # why: pr_ref "ahead" sets refs/pull/<N>/head one commit past the pushed head, "none" sets no PR ref
        repo = repo or self.main
        git("checkout", "-q", "-b", f"agent/{name}", "main", cwd=repo)
        head = self.commit(repo, name)
        self.number += 1
        if pr_ref == "ahead":
            later = self.commit(repo, f"{name} later")
            git("push", "-q", "origin", f"{later}:refs/pull/{self.number}/head", cwd=repo)
            git("reset", "-q", "--hard", head, cwd=repo)
        elif pr_ref == "head":
            git("push", "-q", "origin", f"{head}:refs/pull/{self.number}/head", cwd=repo)
        for i in range(extra):
            head = self.commit(repo, f"{name} extra {i}")
        git("push", "-q", "origin", f"agent/{name}", cwd=repo)
        git("checkout", "-q", "main", cwd=repo)
        pr = {"headRefName": f"agent/{name}", "number": self.number, "closedAt": CLOSED_AT, "state": "CLOSED"}
        assert self.closed is not None
        self.closed.setdefault(f"agent/{name}", []).append(pr)
        return head

    def report(self) -> list[str]:
        with (
            mock.patch.object(CB, "closed_by_branch", lambda main: self.closed),
            mock.patch.object(CB, "open_branches", lambda main: self.open),
        ):
            found = CB.scan(self.main)
        held = CB.held_branches(self.main)
        assert held is not None
        return [found] if isinstance(found, str) else CB.lines(found, held)

    def test_a_branch_at_its_closed_pr_head_is_safe_to_delete(self) -> None:
        self.branch("claude/a")
        self.assertEqual(self.report(), ["safe to delete: agent/claude/a (PR #1 closed 2026-01-01)"])

    def test_a_branch_behind_its_pr_ref_is_safe(self) -> None:
        self.branch("claude/b", pr_ref="ahead")
        self.assertEqual(self.report(), ["safe to delete: agent/claude/b (PR #1 closed 2026-01-01)"])

    def test_commits_past_the_pr_ref_are_kept(self) -> None:
        self.branch("claude/c", extra=1)
        self.assertEqual(self.report(), ["commits on no PR ref: keep: agent/claude/c (PR #1 closed 2026-01-01)"])

    def test_no_pr_ref_at_all_is_kept(self) -> None:
        self.branch("claude/d", pr_ref="none")
        self.assertEqual(self.report(), ["commits on no PR ref: keep: agent/claude/d (PR #1 closed 2026-01-01)"])

    def test_commits_not_fetched_here_are_kept_and_said_so(self) -> None:
        other = f"{self.base}/other"
        git("clone", "-q", self.origin, other, cwd=self.base)
        self.ident(other)
        self.branch("cloud/e", extra=1, repo=other)
        self.assertEqual(self.report(), [f"{CB.UNFETCHED}: agent/cloud/e (PR #1 closed 2026-01-01)"])

    def test_a_branch_a_worktree_holds_is_left_to_the_sweep(self) -> None:
        self.branch("claude/f")
        git("worktree", "add", "-q", f"{self.base}/wt", "agent/claude/f", cwd=self.main)
        self.assertEqual(self.report(), ["no closed-unmerged agent branch on origin without a worktree"])

    def test_an_open_pr_or_no_closed_pr_leaves_it_out(self) -> None:
        self.branch("claude/g")
        self.branch("claude/h")
        self.open = frozenset({"agent/claude/g"})
        assert self.closed is not None
        del self.closed["agent/claude/h"]
        self.assertEqual(self.report(), ["no closed-unmerged agent branch on origin without a worktree"])

    def test_the_newest_closed_pr_is_named(self) -> None:
        self.branch("claude/i")
        assert self.closed is not None
        self.closed["agent/claude/i"].append(
            {"headRefName": "agent/claude/i", "number": 9, "closedAt": "2026-02-01T00:00:00Z", "state": "CLOSED"}
        )
        self.assertEqual(self.report(), ["safe to delete: agent/claude/i (PR #9 closed 2026-02-01)"])

    def test_what_could_not_be_read_is_said(self) -> None:
        self.closed = None
        self.assertEqual(self.report(), ["GitHub did not list the closed PRs"])
        self.closed, self.open = {}, None
        self.assertEqual(self.report(), ["GitHub did not list the open PRs"])
        git("remote", "set-url", "origin", self.origin + "-gone", cwd=self.main)
        self.assertEqual(self.report(), ["origin could not be read"])


class Cached(unittest.TestCase):
    NOW = datetime(2026, 12, 22, 14, 0)
    FOUND = [CB.Found("agent/claude/a", 1, "2026-12-20", True), CB.Found("agent/claude/b", 2, "2026-12-21", False)]

    def setUp(self) -> None:
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.path = Path(tmp.name, "closed-branches.json")
        self.enterContext(mock.patch.object(CB, "held_branches", lambda main: {"main"}))

    def test_a_fresh_cache_is_read_with_no_network_call(self) -> None:
        CB.save(self.path, self.FOUND, self.NOW - timedelta(hours=1))
        out = CB.cached("/x", self.path, self.NOW, read=mock.Mock(side_effect=AssertionError("network read")))
        self.assertEqual(
            out,
            [
                "Closed-PR branches on origin, no worktree: 1 safe to delete, 1 kept (as of 2026-12-22 13:00): "
                "python3 factory/agent/closed_branches.py"
            ],
        )

    def test_a_stale_or_missing_cache_is_read_again_and_saved(self) -> None:
        CB.save(self.path, [], self.NOW - CB.MAX_AGE - timedelta(minutes=1))
        read = mock.Mock(return_value=self.FOUND[:1])
        out = CB.cached("/x", self.path, self.NOW, read=read)
        read.assert_called_once_with("/x")
        self.assertIn("1 safe to delete, 0 kept (as of 2026-12-22 14:00)", out[0])
        self.assertEqual(CB.load(self.path), (self.NOW, self.FOUND[:1]))

    def test_a_held_branch_or_none_found_prints_nothing(self) -> None:
        with mock.patch.object(CB, "held_branches", lambda main: {"agent/claude/a", "agent/claude/b"}):
            self.assertEqual(CB.cached("/x", self.path, self.NOW, read=lambda main: self.FOUND), [])
        self.assertEqual(CB.cached("/x", self.path, self.NOW + CB.MAX_AGE * 2, read=lambda main: []), [])

    def test_a_cache_that_cannot_be_written_still_gives_the_line(self) -> None:
        blocked = self.path.parent / "file"
        blocked.write_text("", encoding="utf-8")
        path = blocked / "closed-branches.json"
        self.assertFalse(CB.save(path, self.FOUND, self.NOW))
        out = CB.cached("/x", path, self.NOW, read=lambda main: self.FOUND)
        self.assertIn("1 safe to delete, 1 kept", out[0])

    def test_saves_leave_no_temporary_file(self) -> None:
        for _ in range(2):
            self.assertTrue(CB.save(self.path, self.FOUND, self.NOW))
        self.assertEqual(sorted(p.name for p in self.path.parent.iterdir()), ["closed-branches.json"])

    def test_a_failed_read_is_one_line_and_saves_nothing(self) -> None:
        out = CB.cached("/x", self.path, self.NOW, read=lambda main: "origin could not be read")
        self.assertEqual(out, ["Closed-PR branches on origin: not read (origin could not be read)"])
        self.assertFalse(self.path.exists())


if __name__ == "__main__":
    unittest.main()
