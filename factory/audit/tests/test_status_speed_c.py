"""Portal speed part C: wiki/decisions/ADR-040-site-deploys-recorded-current-one-at-a-time.md"""

from __future__ import annotations

import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

sys.path[:0] = [
    str(p / "tools/hartlib/src") for p in Path(__file__).resolve().parents if (p / "tools/hartlib/src").is_dir()
][:1] or sys.exit(f"no tools/hartlib/src above {__file__}")
import hartlib.root  # noqa: E402

hartlib.root.use("factory/status", "factory/agent")
import git_batch  # noqa: E402

GIT = ["git", "-c", "user.name=t", "-c", "user.email=t@example.invalid"]


def git(repo: Path, *args: str) -> str:
    return subprocess.run([*GIT, "-C", str(repo), *args], check=True, capture_output=True, text=True).stdout.strip()


class Batch(unittest.TestCase):
    def test_reads_match_git_show_and_ls_tree(self) -> None:
        root = Path(self.enterContext(tempfile.TemporaryDirectory()))
        repo = root / "repo"
        (repo / "wiki/projects").mkdir(parents=True)
        git(repo, "init", "-q", "-b", "main")
        (repo / "wiki/projects/a.md").write_bytes(b"# A\r\nline\r\n")
        (repo / "wiki/projects/b.md").write_text("# B\n", encoding="utf-8")
        git(repo, "add", "-A")
        git(repo, "commit", "-q", "-m", "base")
        r = git_batch.Reader(repo, "main", root / "cache")
        self.addCleanup(r.close)
        self.assertEqual(r.read("wiki/projects/a.md"), git(repo, "show", "main:wiki/projects/a.md") + "\n")
        self.assertEqual(r.read("wiki/projects/a.md"), "# A\nline\n")
        self.assertEqual(
            r.names("wiki/projects/"), git(repo, "ls-tree", "--name-only", "main", "wiki/projects/").split()
        )
        self.assertTrue(r.exists("wiki/projects") and r.exists("wiki/projects/b.md"))
        self.assertFalse(r.exists("wiki/nothing"))
        self.assertEqual(r.names("wiki/nothing/"), [])
        with self.assertRaises(subprocess.CalledProcessError):
            r.read("wiki/nothing.md")


if __name__ == "__main__":
    unittest.main()
