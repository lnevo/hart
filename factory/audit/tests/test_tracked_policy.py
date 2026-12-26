"""check_tracked_policy reports ignored, symlinked and forbidden tracked files, and a git failure as FAIL."""

from __future__ import annotations

import contextlib
import importlib.util
import io
import os
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

sys.path[:0] = [
    str(p / "tools/hartlib/src") for p in Path(__file__).resolve().parents if (p / "tools/hartlib/src").is_dir()
][:1] or sys.exit(f"no tools/hartlib/src above {__file__}")
import hartlib.root  # noqa: E402

ROOT = hartlib.root.REPO_ROOT
spec = importlib.util.spec_from_file_location("check_tracked_policy", ROOT / "factory/audit/check_tracked_policy.py")
assert spec is not None and spec.loader is not None
POLICY = importlib.util.module_from_spec(spec)
spec.loader.exec_module(POLICY)


def _git(repo: Path, *args: str) -> None:
    subprocess.run(["git", "-C", str(repo), *args], check=True, capture_output=True)


class PolicyTest(unittest.TestCase):
    def setUp(self) -> None:
        self.tmp = tempfile.TemporaryDirectory()
        self.repo = Path(self.tmp.name)
        _git(self.repo, "init", "-q")

    def tearDown(self) -> None:
        self.tmp.cleanup()

    def add(self, *rels: str) -> None:
        _git(self.repo, "add", "-f", "--", *rels)

    def test_clean_repo_passes(self) -> None:
        (self.repo / "README.md").write_text("x\n")
        (self.repo / ".env.example").write_text("A=1\n")
        self.add("README.md", ".env.example")
        self.assertEqual(POLICY.problems(self.repo), [])

    def test_each_kind_of_problem_is_reported(self) -> None:
        (self.repo / ".gitignore").write_text("*.tmp\n")
        (self.repo / "a.tmp").write_text("x\n")
        (self.repo / ".env").write_text("SECRET=1\n")
        (self.repo / "media").mkdir()
        (self.repo / "media/p.jpg").write_text("x\n")
        os.symlink("README.md", self.repo / "link.md")
        self.add(".gitignore", "a.tmp", ".env", "media/p.jpg", "link.md")
        self.assertEqual(
            POLICY.problems(self.repo),
            [
                "tracked but ignored: a.tmp",
                "tracked symlink: link.md",
                "forbidden file: .env",
                "belongs outside git: media/p.jpg",
            ],
        )

    def test_git_failure_is_one_fail_line(self) -> None:
        with tempfile.TemporaryDirectory() as plain:
            out = io.StringIO()
            with contextlib.redirect_stdout(out):
                self.assertEqual(POLICY.main(Path(plain)), 1)
        self.assertRegex(out.getvalue(), r"^FAIL git ls-files -ci --exclude-standard failed in .*not a git repository")


class PreCommitHookTest(unittest.TestCase):
    def run_hook(self, folders: tuple[str, ...]) -> subprocess.CompletedProcess[str]:
        with tempfile.TemporaryDirectory() as tmp:
            top = Path(tmp)
            for code, folder in enumerate(folders, start=3):
                (top / folder).mkdir(parents=True)
                (top / folder / "check_tracked_policy.py").write_text(
                    f"import sys\nprint({folder!r})\nsys.exit({code})\n", encoding="utf-8"
                )
            return subprocess.run(
                ["bash", str(ROOT / ".githooks/pre-commit")], cwd=top, capture_output=True, text=True, timeout=30
            )

    def test_the_factory_check_runs_first_and_its_exit_is_the_hooks(self) -> None:
        done = self.run_hook(("factory/audit", "tools/audit"))
        self.assertEqual((done.returncode, done.stdout.strip()), (3, "factory/audit"))

    def test_the_old_tools_audit_check_is_no_longer_run(self) -> None:
        done = self.run_hook(("tools/audit",))
        self.assertEqual((done.returncode, done.stdout.strip()), (1, ""))
        self.assertIn("the commit is refused", done.stderr)

    def test_with_no_check_the_commit_is_refused(self) -> None:
        done = self.run_hook(())
        self.assertEqual(done.returncode, 1)
        self.assertIn("the commit is refused", done.stderr)


if __name__ == "__main__":
    unittest.main()
