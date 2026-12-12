from __future__ import annotations

import os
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

hartlib.root.use("factory/audit")
import ratchet_base as RB  # noqa: E402


class Rises(unittest.TestCase):
    def test_a_key_that_rose_with_the_total_fails(self) -> None:
        self.assertEqual(RB.rises({"a": 2, "b": 1}, {"a": 1, "b": 1}), {"a": (1, 2)})

    def test_a_count_moved_between_files_passes(self) -> None:
        self.assertEqual(RB.rises({"a": 0, "b": 3}, {"a": 2, "b": 1}), {})
        self.assertEqual(RB.rises({"new": 5}, {"old": 5}), {})

    def test_a_new_key_counts_from_zero(self) -> None:
        self.assertEqual(RB.rises({"a": 1, "new": 1}, {"a": 1}), {"new": (0, 1)})

    def test_a_fall_passes(self) -> None:
        self.assertEqual(RB.rises({"a": 1}, {"a": 3}), {})


class Scratch(unittest.TestCase):
    def setUp(self) -> None:
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name)
        self.git("init", "-q")
        env = {k: v for k, v in os.environ.items() if k != RB.ENV}
        patch = mock.patch.dict(os.environ, env, clear=True)
        patch.start()
        self.addCleanup(patch.stop)

    def git(self, *args: str) -> str:
        return subprocess.run(
            ["git", "-c", "user.name=t", "-c", "user.email=t@t", *args],
            cwd=self.root,
            check=True,
            capture_output=True,
            text=True,
        ).stdout.strip()

    def commit(self) -> str:
        self.git("add", "-A")
        self.git("commit", "-q", "--allow-empty", "-m", "c")
        return self.git("rev-parse", "HEAD")

    def test_check_base_wins_over_the_merge_base(self) -> None:
        first = self.commit()
        second = self.commit()
        self.git("update-ref", "refs/remotes/origin/main", second)
        self.assertEqual(RB.resolve(self.root), second)
        os.environ[RB.ENV] = "HEAD^1"
        self.assertEqual(RB.resolve(self.root), first)

    def test_no_base_is_an_error(self) -> None:
        self.commit()
        with self.assertRaisesRegex(RB.BaseError, "no base commit"):
            RB.resolve(self.root)

    def test_texts_reads_the_base_and_marks_missing_files(self) -> None:
        (self.root / "a.py").write_text("x\ny")
        (self.root / "e.py").write_text("")
        base = self.commit()
        (self.root / "a.py").write_text("changed\n")
        got = RB.texts(self.root, base, ["a.py", "gone.py", "e.py", "a.py"])
        self.assertEqual(got, {"a.py": "x\ny", "gone.py": None, "e.py": ""})
        self.assertEqual(RB.line_count(got["a.py"] or ""), 2)

    def test_sources_pairs_renames_and_changed_lists_paths(self) -> None:
        (self.root / "old.py").write_text("".join(f"line {i}\n" for i in range(50)))
        (self.root / "keep.py").write_text("k\n")
        base = self.commit()
        self.git("mv", "old.py", "new.py")
        (self.root / "keep.py").write_text("k2\n")
        self.assertEqual(RB.sources(self.root, base), {"new.py": "old.py"})
        self.assertEqual(sorted(RB.changed(self.root, base, "*.py")), ["keep.py", "new.py", "old.py"])


class GitThatCannotRunIsABaseError(unittest.TestCase):
    def test_a_hang_or_missing_git_says_could_not_run(self) -> None:
        for err in (subprocess.TimeoutExpired("git", 120), FileNotFoundError("git")):
            with mock.patch.object(RB.git_cmd.subprocess, "run", side_effect=err):
                with self.assertRaisesRegex(RB.BaseError, "git diff could not run") as caught:
                    RB.changed(Path("/r"), "abc")
                self.assertIs(caught.exception.__cause__, err)
                with mock.patch.dict(os.environ, {RB.ENV: "abc"}):
                    with self.assertRaisesRegex(RB.BaseError, "git rev-parse could not run"):
                        RB.resolve(Path("/r"))


if __name__ == "__main__":
    unittest.main()
