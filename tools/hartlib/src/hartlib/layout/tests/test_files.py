"""hartlib.core.files: the kept read, the atomic write and the tracked-file list."""

import os
import subprocess
import sys
import tempfile
import time
import unittest
from pathlib import Path
from unittest import mock

sys.path[:0] = [
    str(p / "tools/hartlib/src") for p in Path(__file__).resolve().parents if (p / "tools/hartlib/src").is_dir()
][:1] or sys.exit(f"no tools/hartlib/src above {__file__}")

from hartlib.layout import tables  # noqa: E402
from hartlib.core import files  # noqa: E402


class ReadBytesTest(unittest.TestCase):
    def test_a_file_is_opened_again_only_after_a_write(self):
        with tempfile.TemporaryDirectory() as tmp, mock.patch.object(files, "SETTLED_NS", 0):
            path = Path(tmp) / "f"
            path.write_bytes(b"aa")
            was = path.stat()
            time.sleep(0.05)
            first = files.read_bytes(path)
            self.assertIs(files.read_bytes(path), first)
            path.write_bytes(b"bb")
            os.utime(path, ns=(was.st_atime_ns, was.st_mtime_ns))
            self.assertEqual(files.read_bytes(path), b"bb")

    def test_a_file_just_written_is_not_kept(self):
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / "f"
            path.write_bytes(b"aa")
            self.assertIsNot(files.read_bytes(path), files.read_bytes(path))


class WriteAtomicTest(unittest.TestCase):
    def setUp(self):
        self.dir = Path(tempfile.mkdtemp())
        self.addCleanup(lambda: subprocess.run(["rm", "-rf", str(self.dir)], check=False))

    def leftovers(self):
        return sorted(p.name for p in self.dir.iterdir() if p.name.startswith("."))

    def test_text_and_bytes(self):
        target = self.dir / "a.txt"
        files.write_atomic(target, "é\n")
        self.assertEqual(target.read_bytes(), "é\n".encode())
        files.write_atomic(target, b"raw")
        self.assertEqual(target.read_bytes(), b"raw")
        self.assertEqual(self.leftovers(), [])

    def test_new_file_is_0644_and_old_mode_is_kept(self):
        new = self.dir / "new"
        files.write_atomic(new, "x")
        self.assertEqual(new.stat().st_mode & 0o777, 0o644)
        old = self.dir / "old"
        old.write_text("x")
        old.chmod(0o755)
        files.write_atomic(old, "y")
        self.assertEqual(old.stat().st_mode & 0o777, 0o755)

    def test_symlink_stays_a_link(self):
        real = self.dir / "real"
        real.write_text("old")
        link = self.dir / "link"
        link.symlink_to(real)
        files.write_atomic(link, "new")
        self.assertTrue(link.is_symlink())
        self.assertEqual(real.read_text(), "new")

    def test_hard_link_sees_the_new_bytes(self):
        a = self.dir / "a"
        a.write_text("old")
        b = self.dir / "b"
        os.link(a, b)
        files.write_atomic(a, "new")
        self.assertEqual(b.read_text(), "new")

    def test_without_follow_links_the_path_itself_is_replaced(self):
        real = self.dir / "real"
        real.write_text("old")
        link = self.dir / "link"
        link.symlink_to(real)
        files.write_atomic(link, "new", follow_links=False)
        self.assertFalse(link.is_symlink())
        self.assertEqual((link.read_text(), real.read_text()), ("new", "old"))
        other = self.dir / "other"
        os.link(real, other)
        files.write_atomic(real, "fresh", follow_links=False)
        self.assertEqual((real.read_text(), other.read_text()), ("fresh", "old"))

    def test_failed_write_keeps_the_old_file_and_no_temp(self):
        target = self.dir / "t"
        target.write_text("old")
        with mock.patch("hartlib.core.files.os.replace", side_effect=OSError("disk")), self.assertRaises(OSError):
            files.write_atomic(target, "new")
        self.assertEqual(target.read_text(), "old")
        self.assertEqual(self.leftovers(), [])

    def test_tables_uses_it(self):
        self.assertIs(tables._atomic_write, files.write_atomic)


class TrackedFilesTest(unittest.TestCase):
    def setUp(self):
        self.repo = Path(tempfile.mkdtemp())
        self.addCleanup(lambda: subprocess.run(["rm", "-rf", str(self.repo)], check=False))
        git = ["git", "-C", str(self.repo)]
        subprocess.run([*git, "init", "-q"], check=True)
        (self.repo / "a.py").write_text("")
        (self.repo / "d").mkdir()
        (self.repo / "d" / "b with space.txt").write_text("")
        (self.repo / "untracked.py").write_text("")
        subprocess.run([*git, "add", "a.py", "d"], check=True)
        # a submodule entry (mode 160000) without cloning one
        subprocess.run(
            [*git, "update-index", "--add", "--cacheinfo", "160000,1111111111111111111111111111111111111111,sub"],
            check=True,
        )

    def test_lists_tracked_only(self):
        self.assertEqual(files.tracked_files(self.repo), ["a.py", "d/b with space.txt", "sub"])

    def test_pathspecs(self):
        self.assertEqual(files.tracked_files(self.repo, ":(glob)**/*.py"), ["a.py"])

    def test_submodules_left_out(self):
        self.assertEqual(files.tracked_files(self.repo, submodules=False), ["a.py", "d/b with space.txt"])

    def test_not_a_checkout_is_a_git_error(self):
        with self.assertRaises(files.GitError) as caught:
            files.tracked_files(tempfile.gettempdir() + "/no-such-checkout")
        self.assertIn("git ls-files failed", str(caught.exception))

    def test_no_git_is_a_git_error(self):
        with mock.patch("hartlib.core.files.subprocess.run", side_effect=FileNotFoundError("git")):
            with self.assertRaises(files.GitError):
                files.tracked_files(self.repo)


class GitStdoutTest(unittest.TestCase):
    def run_git(self, script, **kwargs):
        with tempfile.TemporaryDirectory() as folder:
            fake = Path(folder) / "git"
            fake.write_text(f"#!/bin/sh\n{script}\n")
            fake.chmod(0o755)
            with mock.patch.dict(os.environ, {"PATH": f"{folder}:/usr/bin:/bin"}):
                return files.git_stdout("/top", "grep", "x", **kwargs)

    def test_each_error_of_git_is_a_git_error(self):
        for script, why in (
            ("exit 1", "git grep failed in /top: exit 1"),
            ("printf out; exit 1", "git grep failed in /top: exit 1"),
            ("echo fatal: broken >&2; exit 128", "git grep failed in /top: fatal: broken"),
            ("printf '\\377' >&2; exit 128", "git grep failed in /top: \ufffd"),
            ("kill -9 $$", "git grep failed in /top: exit -9"),
        ):
            with self.subTest(script), self.assertRaises(files.GitError) as caught:
                self.run_git(script)
            self.assertEqual(str(caught.exception), why)

    def test_a_timeout_is_a_git_error(self):
        with self.assertRaisesRegex(files.GitError, "^git grep could not run in /top: .*timed out"):
            self.run_git("exec sleep 5", timeout=0.2)

    def test_a_code_the_caller_names_is_no_error_and_no_other(self):
        self.assertEqual(self.run_git("printf '\\377'; exit 1", codes=(0, 1)), b"\xff")
        for script in ("exit 2", "exit 128", "kill -9 $$"):
            with self.subTest(script), self.assertRaisesRegex(files.GitError, "^search failed in /top"):
                self.run_git(script, label="search", codes=(0, 1))


if __name__ == "__main__":
    unittest.main()
