"""check_retired_paths.py: archive/history/wiki/projects/platform-modularity.md W7."""

from __future__ import annotations

import contextlib
import importlib.util
import io
import subprocess
import sys
import tempfile
import unittest
from datetime import date
from pathlib import Path
from unittest import mock

sys.path[:0] = [
    str(p / "tools/hartlib/src") for p in Path(__file__).resolve().parents if (p / "tools/hartlib/src").is_dir()
][:1] or sys.exit(f"no tools/hartlib/src above {__file__}")
import hartlib.root  # noqa: E402

ROOT = hartlib.root.REPO_ROOT
spec = importlib.util.spec_from_file_location("check_retired_paths", ROOT / "factory/audit/check_retired_paths.py")
assert spec is not None and spec.loader is not None
RP = importlib.util.module_from_spec(spec)
spec.loader.exec_module(RP)

LIST = "old,new,retired\nold/dir/run.sh,new/dir/run.sh,test\nold/go.sh,new/go.sh,test\n"


def _git(repo: Path, *args: str) -> None:
    subprocess.run(["git", "-C", str(repo), *args], check=True, capture_output=True)


class RetiredPathsTest(unittest.TestCase):
    def setUp(self) -> None:
        self.tmp = tempfile.TemporaryDirectory()
        self.repo = Path(self.tmp.name)
        _git(self.repo, "init", "-q")
        self.write(RP.LIST, LIST)

    def tearDown(self) -> None:
        self.tmp.cleanup()

    def write(self, rel: str, text: str) -> None:
        path = self.repo / rel
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(text)
        _git(self.repo, "add", "-f", "--", rel)

    def run_main(self) -> tuple[int, str]:
        out = io.StringIO()
        with contextlib.redirect_stdout(out):
            code = RP.main(self.repo)
        return code, out.getvalue()

    def test_clean_repo_passes(self) -> None:
        self.write("README.md", "Run new/dir/run.sh, then new/go.sh.\n")
        self.assertEqual(self.run_main(), (0, "OK: no tracked file names a retired path\n"))

    def test_a_file_naming_an_old_path_fails_with_the_new_one(self) -> None:
        self.write("docs/a.md", "intro\nrun ./old/dir/run.sh now\n")
        self.write("b.sh", 'exec "$ROOT/old/go.sh" "$@"\n')
        self.assertEqual(
            RP.problems(self.repo),
            ["b.sh:1: names old/go.sh (now new/go.sh)", "docs/a.md:2: names old/dir/run.sh (now new/dir/run.sh)"],
        )
        code, out = self.run_main()
        self.assertEqual(code, 1)
        self.assertIn("FAIL docs/a.md:2: names old/dir/run.sh", out)

    def test_a_longer_name_that_contains_an_old_path_passes(self) -> None:
        self.write("a.md", "my-old/go.sh, xold/go.sh, old/go.sh5 and old/go.sh.bak are other files\n")
        self.assertEqual(RP.problems(self.repo), [])

    def test_an_old_path_at_the_end_of_a_sentence_fails(self) -> None:
        self.write("a.md", "See old/go.sh.\n")
        self.assertEqual(RP.problems(self.repo), ["a.md:1: names old/go.sh (now new/go.sh)"])

    def test_history_folders_keep_the_old_names(self) -> None:
        for rel in ("wiki/decisions/ADR-1.md", "wiki/projects/p.md", "archive/x.md", ".git-blame-ignore-revs"):
            self.write(rel, "old/go.sh moved\n")
        self.assertEqual(RP.problems(self.repo), [])

    def test_an_untracked_file_is_not_read(self) -> None:
        (self.repo / "notes.md").write_text("old/go.sh\n")
        self.assertEqual(RP.problems(self.repo), [])

    def test_a_retired_path_tracked_again_fails(self) -> None:
        self.write("old/go.sh", "echo\n")
        self.assertEqual(RP.problems(self.repo), ["old/go.sh is tracked again; it is on the retired list"])

    def test_a_bad_list_is_one_fail_line(self) -> None:
        for text, why in (
            ("path,new\nold/go.sh,new/go.sh\n", "header must start old,new"),
            ("old,new\nold/go.sh,\n", "line 2: old and new must both be set"),
            ("old,new\nold/go.sh,a\nold/go.sh,b\n", "line 3: .* old given once"),
        ):
            with self.subTest(text=text):
                self.write(RP.LIST, text)
                code, out = self.run_main()
                self.assertEqual(code, 1)
                self.assertRegex(out, rf"^FAIL .*{why}")

    def test_an_empty_list_passes_whatever_is_tracked(self) -> None:
        self.write(RP.LIST, "old,new,retired\n")
        self.write("old/go.sh", "run old/dir/run.sh\n")
        self.assertEqual(self.run_main(), (0, "OK: no tracked file names a retired path\n"))

    def test_a_row_is_read_for_60_days_and_one_with_no_date_for_good(self) -> None:
        self.write(RP.LIST, "old,new,retired\na/x.py,b/x.py,W7 2026-12-10\nc/y.py,d/y.py,W7\n")
        self.write("doc.md", "a/x.py\nc/y.py\n")
        both = ["doc.md:1: names a/x.py (now b/x.py)", "doc.md:2: names c/y.py (now d/y.py)"]
        self.assertEqual(RP.problems(self.repo, date(2027, 2, 8)), both)
        self.assertEqual(RP.problems(self.repo, date(2027, 2, 9)), both[1:])
        self.write(RP.LIST, "old,new,retired\na/x.py,b/x.py,W7 2026-12-10\n")
        self.assertEqual(RP.problems(self.repo, date(2027, 2, 9)), [])

    def test_a_missing_list_fails(self) -> None:
        (self.repo / RP.LIST).unlink()
        code, out = self.run_main()
        self.assertEqual(code, 1)
        self.assertRegex(out, r"^FAIL factory/audit/retired_paths.csv cannot be read")

    def test_git_failure_is_one_fail_line(self) -> None:
        with tempfile.TemporaryDirectory() as plain:
            (Path(plain) / "factory/audit").mkdir(parents=True)
            (Path(plain) / RP.LIST).write_text(LIST)
            out = io.StringIO()
            with contextlib.redirect_stdout(out):
                self.assertEqual(RP.main(Path(plain)), 1)
        self.assertRegex(out.getvalue(), r"^FAIL git ls-files failed in .*not a git repository")

    def test_only_git_grep_may_exit_1(self) -> None:
        for command, code, want in (
            ("grep", 1, (0, "OK: no tracked file names a retired path\n")),
            ("grep", 2, (1, f"FAIL git grep failed in {self.repo}: exit 2\n")),
            ("ls-files", 1, (1, f"FAIL git ls-files failed in {self.repo}: exit 1\n")),
        ):
            fake = self.repo / "bin/git"
            fake.parent.mkdir(exist_ok=True)
            fake.write_text(f'#!/bin/sh\n[ "$3" != {command} ] || exit {code}\n')
            fake.chmod(0o755)
            with (
                self.subTest(command, code=code),
                mock.patch.dict("os.environ", {"PATH": f"{fake.parent}:/usr/bin:/bin"}),
            ):
                self.assertEqual(self.run_main(), want)


class RepoListTest(unittest.TestCase):
    def test_the_repo_list_loads_and_each_new_path_is_tracked(self) -> None:
        retired = RP.load(ROOT)
        missing = [new for new in retired.values() if not (ROOT / new).exists()]
        self.assertEqual(missing, [])


if __name__ == "__main__":
    unittest.main()
