"""factory/agent/inflight.py, rule R6 (archive/history/wiki/projects/process-reset.md, lane P-L41)."""

from __future__ import annotations

import sys
import unittest
from pathlib import Path
from types import SimpleNamespace
from unittest import mock

sys.path[:0] = [
    str(p / "tools/hartlib/src") for p in Path(__file__).resolve().parents if (p / "tools/hartlib/src").is_dir()
][:1] or sys.exit(f"no tools/hartlib/src above {__file__}")
import hartlib.root  # noqa: E402

ROOT = hartlib.root.REPO_ROOT
hartlib.root.use("factory/agent")
import inflight  # noqa: E402


def tree(path: str, branch: str | None) -> SimpleNamespace:
    return SimpleNamespace(path=path, branch=branch, head="", locked=False)


PRS = [
    {"number": 3, "title": "Mine on GitHub", "headRefName": "agent/claude/a", "files": [{"path": "old.py"}]},
    {"number": 4, "title": "Elsewhere", "headRefName": "agent/claude/b", "files": [{"path": "tools/x/y.py"}]},
]


class Places(unittest.TestCase):
    def test_a_worktree_takes_its_prs_title_and_a_pr_without_one_is_listed_alone(self) -> None:
        changes = {"/w/a": {"a.py"}, "/w/c": set(), "/w/d": None}
        with mock.patch.object(inflight.orient_overlap, "tree_changes", side_effect=lambda t, _: changes[t.path]):
            found, notes = inflight.places(
                [tree("/w/a", "agent/claude/a"), tree("/w/c", "c"), tree("/w/d", "d")], PRS, None
            )
        self.assertEqual([], notes)
        self.assertEqual(
            [
                inflight.Place("agent/claude/a", 3, "Mine on GitHub", "/w/a", ["a.py"]),
                inflight.Place("agent/claude/b", 4, "Elsewhere", None, ["tools/x/y.py"]),
            ],
            found,
        )

    def test_a_worktree_that_cannot_be_read_is_a_note(self) -> None:
        err = inflight.orient_overlap.OverlapError("git status failed")
        with mock.patch.object(inflight.orient_overlap, "tree_changes", side_effect=err):
            found, notes = inflight.places([tree("/w/a", "a")], [], None)
        self.assertEqual(([], ["worktree /w/a not read: git status failed"]), (found, notes))

    def test_a_detached_worktree_holding_a_prs_files_is_that_pr_not_two_places(self) -> None:
        with mock.patch.object(inflight.orient_overlap, "tree_changes", return_value={"old.py"}):
            found, _ = inflight.places([tree("/w/a", None)], PRS, None)
        self.assertEqual(
            [
                inflight.Place("agent/claude/a", 3, "Mine on GitHub", "/w/a", ["old.py"]),
                inflight.Place("agent/claude/b", 4, "Elsewhere", None, ["tools/x/y.py"]),
            ],
            found,
        )


class Lines(unittest.TestCase):
    DATA = {
        "version": 1,
        "written": "2026-12-06T14:00:00",
        "places": [
            {"branch": "agent/claude/b", "pr": 4, "what": "Elsewhere", "worktree": None, "files": ["tools/x/y.py"]},
            {"branch": "agent/claude/me", "pr": None, "what": "me", "worktree": "/w/me", "files": ["tools/x/z.py"]},
        ],
        "notes": ["open PRs not read: offline"],
    }

    def test_a_failed_pr_read_is_never_a_bare_all_clear(self) -> None:
        alone = {**self.DATA, "places": [self.DATA["places"][1]]}  # type: ignore[index]
        self.assertEqual(
            "  NOTE: open PRs not read: offline", inflight.show_lines(alone, "/w/me", "agent/claude/me")[-1]
        )
        out = inflight.path_lines(alone, ["Makefile"], "/w/me", "agent/claude/me", cwd=str(ROOT))
        self.assertEqual(["Makefile: no live work changes it", "NOTE: open PRs not read: offline"], [out[0], out[-1]])


if __name__ == "__main__":
    unittest.main()
