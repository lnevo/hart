"""factory/repo/orient_overlap.py: files changed in two or more worktrees, merged branches skipped, and never an all clear
when a read failed.

A temporary repo with several worktrees stands in for hart, so nothing here touches the network or the real worktrees.
"""

from __future__ import annotations

import os
import subprocess
import sys
import unittest
from pathlib import Path
from unittest import mock

sys.path[:0] = [
    str(p / "tools/hartlib/src") for p in Path(__file__).resolve().parents if (p / "tools/hartlib/src").is_dir()
][:1] or sys.exit(f"no tools/hartlib/src above {__file__}")
import hartlib.root  # noqa: E402

hartlib.root.use("factory/audit/tests", "factory/repo", "factory/agent")
import orient_overlap as OV  # noqa: E402
import worktree_list as WT  # noqa: E402
from repo_template import shared  # noqa: E402


def sh(*args: str, cwd) -> str:
    return subprocess.run(args, cwd=cwd, check=True, capture_output=True, text=True).stdout.strip()


def commit(path: Path, files: dict[str, str], message: str = "c") -> None:
    for name, text in files.items():
        (path / name).parent.mkdir(parents=True, exist_ok=True)
        (path / name).write_text(text)
        sh("git", "add", name, cwd=path)
    sh("git", "commit", "-q", "-m", message, cwd=path)


class OverlapTest(unittest.TestCase):
    """main with origin/main, and these worktrees:
    a: commits x.py and plain.txt;  b: stages x.py, edits plain.txt unstaged;  c: untracked new.py, on a detached HEAD
    e: cut from origin/main with no commit, untracked new.py;  d: commits x.py, merged into main with --no-ff."""

    @staticmethod
    def build(base: Path) -> None:
        base = Path(os.path.realpath(base))
        main = base / "main"
        main.mkdir()
        sh("git", "init", "-q", "-b", "main", cwd=main)
        sh("git", "config", "user.email", "t@example.com", cwd=main)
        sh("git", "config", "user.name", "t", cwd=main)
        commit(
            main,
            {
                "x.py": "0\n",
                "plain.txt": "p\n",
                ".gitignore": "*.log\n",
            },
            "init",
        )
        d = OverlapTest.add_to(base, "d")
        commit(d, {"x.py": "d\n"})
        sh("git", "merge", "-q", "--no-ff", "-m", "merge d", "agent/d", cwd=main)
        sh("git", "update-ref", "refs/remotes/origin/main", "HEAD", cwd=main)
        a = OverlapTest.add_to(base, "a")
        commit(a, {"x.py": "a\n", "plain.txt": "a\n"})
        b = OverlapTest.add_to(base, "b")
        (b / "x.py").write_text("b\n")
        sh("git", "add", "x.py", cwd=b)
        (b / "plain.txt").write_text("b\n")
        (b / "skip.log").write_text("ignored\n")
        c = base / "c"
        sh("git", "worktree", "add", "-q", "--detach", str(c), "origin/main", cwd=main)
        (c / "new.py").write_text("c\n")
        e = OverlapTest.add_to(base, "e")
        (e / "new.py").write_text("e\n")
        (e / "skip.log").write_text("ignored\n")

    def setUp(self):
        base = shared(OverlapTest.build).fresh()
        self.main = base / "main"
        self.b = base / "b"
        self.cl = f"detached {base / 'c'}"

    @staticmethod
    def add_to(base: Path, name: str) -> Path:
        path = base / name
        sh("git", "worktree", "add", "-q", "-b", f"agent/{name}", str(path), "main", cwd=base / "main")
        return path

    def report(self) -> OV.OverlapReport:
        return OV.overlap_report(self.main, WT.worktrees(self.main), [])

    def test_committed_staged_and_untracked_changes_clash(self):
        rep = self.report()
        got = {o.path: o.places for o in rep.clashes}
        self.assertEqual(
            got, {"x.py": ("agent/a", "agent/b"), "new.py": ("agent/e", self.cl), "plain.txt": ("agent/a", "agent/b")}
        )
        self.assertEqual(rep.notes, [])

    def test_a_worktree_that_cannot_be_read_is_a_note(self):
        real = OV.tree_changes

        def failing(tree, line):
            if tree.path == str(self.b):
                raise OV.OverlapError("git status failed in b: boom")
            return real(tree, line)

        with mock.patch.object(OV, "tree_changes", side_effect=failing):
            rep = self.report()
        self.assertEqual(rep.notes, [f"worktree {self.b} not read: git status failed in b: boom"])
        self.assertNotIn("x.py", {o.path for o in rep.clashes})

    def test_status_never_takes_another_worktrees_index_lock(self):
        with mock.patch.object(OV.subprocess, "run", wraps=subprocess.run) as run:
            self.report()
        status = [call for call in run.call_args_list if "status" in call.args[0]]
        self.assertEqual(len(status), 4)  # a, b, c and e; d is merged, so never read
        self.assertTrue(all(call.kwargs["env"]["GIT_OPTIONAL_LOCKS"] == "0" for call in status))


class ShortLineTest(unittest.TestCase):
    def test_a_part_not_checked_is_never_a_bare_all_clear(self):
        self.assertEqual(OV.short_line(OV.OverlapReport()), [])
        self.assertTrue(OV.short_line(OV.OverlapReport([], ["x"])))


if __name__ == "__main__":
    unittest.main()
