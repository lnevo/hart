"""check_tracked_policy reports ignored, symlinked and forbidden tracked files, and a git failure as FAIL."""

from __future__ import annotations

import contextlib
import importlib.util
import io
import os
import shutil
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path
from unittest import mock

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

    def test_exit_1_of_any_listing_is_one_fail_line(self) -> None:
        for listing in ("-ci --exclude-standard", "-s", "--"):
            fake = self.repo / "bin/git"
            fake.parent.mkdir(exist_ok=True)
            fake.write_text(f'#!/bin/sh\ncase "$*" in *"ls-files -z {listing}"*) exit 1;; esac\n')
            fake.chmod(0o755)
            out = io.StringIO()
            with (
                self.subTest(listing),
                mock.patch.dict(os.environ, {"PATH": f"{fake.parent}:/usr/bin:/bin"}),
                contextlib.redirect_stdout(out),
            ):
                self.assertEqual(POLICY.main(self.repo), 1)
            self.assertRegex(out.getvalue(), r"^FAIL git ls-files .*failed in .*: exit 1\n$")


class PreCommitHookTest(unittest.TestCase):
    def test_the_hook_runs_the_real_check_on_a_commit(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            top = Path(tmp)
            _git(top, "init", "-q")
            for rel in ("factory/audit/check_tracked_policy.py", "tools/hartlib/src/hartlib"):
                (top / rel).parent.mkdir(parents=True, exist_ok=True)
                copy = shutil.copytree if (ROOT / rel).is_dir() else shutil.copy
                copy(ROOT / rel, top / rel)
            _git(top, "config", "core.hooksPath", str(ROOT / ".githooks"))
            commit = ["git", "-C", tmp, "-c", "user.name=t", "-c", "user.email=t@example.com", "commit", "-qm", "x"]
            for name, code, said in ((".env", 1, "FAIL forbidden file: .env"), ("a.md", 0, "OK: nothing tracked")):
                (top / name).write_text("x\n")
                _git(top, "add", name)
                done = subprocess.run(commit, capture_output=True, text=True, timeout=60)
                self.assertEqual(done.returncode, code, done.stderr)
                self.assertIn(said, done.stdout + done.stderr)
                _git(top, "rm", "-q", "--cached", name)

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
