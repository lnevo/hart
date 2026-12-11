"""factory/ci/trim_coverage.py: the coverage records a test trim is held to (wiki/projects/repo-trim.md, T1)."""

from __future__ import annotations

import io
import json
import os
import subprocess
import sys
import tempfile
import unittest
from contextlib import redirect_stderr, redirect_stdout
from pathlib import Path
from unittest import mock

sys.path[:0] = [
    str(p / "tools/hartlib/src") for p in Path(__file__).resolve().parents if (p / "tools/hartlib/src").is_dir()
][:1] or sys.exit(f"no tools/hartlib/src above {__file__}")
import hartlib.root

hartlib.root.use("factory/ci")
import trim_coverage as tc

OWNER = {"core/a.py": "core", "layout/b.py": "layout"}


def owner(path: str) -> str:
    return OWNER.get(path, "no_domain")


def record(sha: str, files: dict[str, list[int]], branch: bool = True, suites: list[str] | None = None) -> dict:
    return {"sha": sha, "suites": suites or [], "skipped": [], "branch": branch, "files": files}


def git(root: Path, *args: str) -> str:
    env = {**os.environ, "GIT_AUTHOR_NAME": "t", "GIT_AUTHOR_EMAIL": "t@t", "GIT_COMMITTER_NAME": "t"}
    env["GIT_COMMITTER_EMAIL"] = "t@t"
    return subprocess.run(["git", *args], cwd=root, env=env, capture_output=True, text=True, check=True).stdout.strip()


class Repo:
    def __init__(self, tmp: Path) -> None:
        self.root, self.records = tmp / "repo", tmp / "trim"
        self.root.mkdir()
        git(self.root, "init", "-q")
        (self.root / "tests").mkdir()
        (self.root / "tests/test_a.py").write_text("def test_one(): pass\ndef test_two(): pass\n", encoding="utf-8")
        git(self.root, "add", ".")
        git(self.root, "commit", "-qm", "base")
        self.base = git(self.root, "rev-parse", "HEAD")
        (self.root / "tests/test_a.py").write_text("def test_one(): pass\n", encoding="utf-8")
        git(self.root, "commit", "-qam", "trim")
        self.head = git(self.root, "rev-parse", "HEAD")

    def write(self, sha: str, data: dict) -> None:
        path = tc.record_path(sha, self.records)
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(json.dumps(data), encoding="utf-8")

    def held(self, changed: list[str]) -> tc.Verdict:
        return tc.held(self.root, self.base, changed, self.records, owner)


class Held(unittest.TestCase):
    def setUp(self) -> None:
        self.tmp = tempfile.TemporaryDirectory()
        self.repo = Repo(Path(self.tmp.name))
        self.files = {"core/a.py": [4, 3, 2, 2], "layout/b.py": [10, 5, 0, 0]}
        self.repo.write(self.repo.base, record(self.repo.base, self.files))

    def tearDown(self) -> None:
        self.tmp.cleanup()

    def test_a_trim_with_equal_coverage_holds(self) -> None:
        self.repo.write(self.repo.head, record(self.repo.head, self.files))
        got = self.repo.held(["core/a.py"])
        self.assertEqual(got.state, "held")
        self.assertIn("line and branch coverage of core", got.lines[0])

    def test_a_trim_that_loses_a_line_fails_naming_the_domain(self) -> None:
        self.repo.write(self.repo.head, record(self.repo.head, {**self.files, "core/a.py": [4, 2, 2, 2]}))
        got = self.repo.held(["core/a.py"])
        self.assertEqual(got, tc.Verdict("fell", ["core: line coverage fell from 75.00% (3/4) to 50.00% (2/4)"]))

    def test_a_lost_branch_fails_when_both_records_have_branches(self) -> None:
        self.repo.write(self.repo.head, record(self.repo.head, {**self.files, "core/a.py": [4, 3, 2, 1]}))
        self.assertEqual(self.repo.held(["core/a.py"]).state, "fell")
        self.repo.write(self.repo.head, record(self.repo.head, {**self.files, "core/a.py": [4, 3, 2, 1]}, False))
        got = self.repo.held(["core/a.py"])
        self.assertEqual(got.state, "held")
        self.assertIn("no branch data", got.lines[0])

    def test_only_the_touched_domains_are_compared(self) -> None:
        self.repo.write(self.repo.head, record(self.repo.head, {**self.files, "layout/b.py": [10, 1, 0, 0]}))
        self.assertEqual(self.repo.held(["core/a.py"]).state, "held")
        self.assertEqual(self.repo.held(["core/a.py", "layout/b.py"]).state, "fell")

    def test_deleted_code_with_its_tests_keeps_the_percentage(self) -> None:
        self.repo.write(
            self.repo.head, record(self.repo.head, {"core/a.py": [2, 2, 2, 2], "layout/b.py": [10, 5, 0, 0]})
        )
        self.assertEqual(self.repo.held(["core/a.py"]).state, "held")

    def test_a_missing_record_is_unknown_and_names_the_command(self) -> None:
        got = self.repo.held(["core/a.py"])
        self.assertEqual(got.state, "unknown")
        self.assertIn(f"trim_coverage.py {self.repo.base[:12]} {self.repo.head[:12]}", got.lines[0])

    def test_an_unreadable_record_is_unknown(self) -> None:
        path = tc.record_path(self.repo.head, self.repo.records)
        path.parent.mkdir(parents=True)
        path.write_text("{", encoding="utf-8")
        got = self.repo.held(["core/a.py"])
        self.assertEqual(got.state, "unknown")
        self.assertIn("cannot read the coverage record", got.lines[0])

    def test_records_of_different_suites_are_unknown(self) -> None:
        self.repo.write(self.repo.head, record(self.repo.head, self.files, suites=["tests"]))
        got = self.repo.held(["core/a.py"])
        self.assertEqual(got.state, "unknown")
        self.assertIn("ran different suites", got.lines[0])

    def test_uncommitted_python_changes_are_unknown(self) -> None:
        self.repo.write(self.repo.head, record(self.repo.head, self.files))
        (self.repo.root / "tests/test_a.py").write_text("", encoding="utf-8")
        got = self.repo.held(["core/a.py"])
        self.assertEqual(got.state, "unknown")
        self.assertIn("differ from HEAD", got.lines[0])

    def test_the_record_folder_follows_the_environment(self) -> None:
        with mock.patch.dict(os.environ, {tc.TRIM_ENV: "/somewhere"}):
            self.assertEqual(tc.record_path("abc"), Path("/somewhere/abc/coverage.json"))
        with mock.patch.dict(os.environ, {tc.TRIM_ENV: ""}):
            self.assertEqual(tc.record_path("abc"), Path.home() / ".cache/hart/trim/abc/coverage.json")


class Measure(unittest.TestCase):
    def test_extract_copies_the_commit_not_the_working_tree(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            repo = Repo(Path(tmp))
            into = Path(tmp) / "copy"
            into.mkdir()
            with mock.patch.object(tc, "LINKS", ()):
                tc._extract(repo.root, repo.base, into)
            self.assertIn("test_two", (into / "tests/test_a.py").read_text(encoding="utf-8"))

    def test_report_paths_become_repo_relative(self) -> None:
        tree = Path("/tmp/hart-trim-x")
        summary = {"num_statements": 4, "covered_lines": 3}
        report = {"files": {str(tree / "core/a.py"): {"summary": summary}, "layout/b.py": {"summary": summary}}}
        self.assertEqual(tc._files(report, tree), {"core/a.py": [4, 3, 0, 0], "layout/b.py": [4, 3, 0, 0]})

    def test_a_failed_suite_writes_no_record(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            repo = Repo(Path(tmp))
            runner = repo.root / "factory/ci/random_order.py"
            runner.parent.mkdir(parents=True)
            runner.write_text("import sys\nprint('1 failed')\nsys.exit(1)\n", encoding="utf-8")
            git(repo.root, "add", ".")
            git(repo.root, "commit", "-qm", "runner")
            sha = git(repo.root, "rev-parse", "HEAD")
            real = subprocess.run

            def fake(argv: list[str], **kw: object) -> subprocess.CompletedProcess:
                if argv[1:] == ["-c", "import coverage"]:
                    return subprocess.CompletedProcess(argv, 0, b"", b"")
                return real(argv, **kw)  # type: ignore[call-overload]

            with (
                mock.patch.object(tc, "LINKS", ()),
                mock.patch.object(tc.subprocess, "run", fake),
                self.assertRaises(tc.TrimError) as err,
            ):
                tc.measure(repo.root, sha, (), repo.records)
            self.assertIn("the unit suites failed", str(err.exception))
            self.assertFalse(tc.record_path(sha, repo.records).exists())

    def test_no_coverage_module_is_one_clear_error(self) -> None:
        def fake(argv: list[str], **kw: object) -> subprocess.CompletedProcess:
            return subprocess.CompletedProcess(argv, 1 if argv[1:] == ["-c", "import coverage"] else 0, b"", b"")

        with mock.patch.object(tc.subprocess, "run", fake), self.assertRaises(tc.TrimError) as err:
            tc.measure(Path("."), "a" * 40)
        self.assertIn("no coverage module", str(err.exception))


class Table(unittest.TestCase):
    def test_the_table_has_a_row_per_domain(self) -> None:
        was = tc.Record("b", (), (), True, {"core/a.py": (4, 3, 2, 2)})
        now = tc.Record("h", (), (), True, {"core/a.py": (4, 3, 2, 1)})
        text = tc.table(was, now, owner)
        self.assertIn("| core | 75.00% (3/4) | 75.00% (3/4) | 100.00% (2/2) | 50.00% (1/2) |", text)

    def test_main_needs_a_rev_or_a_table(self) -> None:
        with redirect_stderr(io.StringIO()), self.assertRaises(SystemExit):
            tc.main([])

    def test_main_keeps_an_existing_record(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            repo = Repo(Path(tmp))
            repo.write(repo.head, record(repo.head, {}))
            out = io.StringIO()
            with mock.patch.dict(os.environ, {tc.TRIM_ENV: str(repo.records)}), redirect_stdout(out):
                self.assertEqual(tc.main([repo.head], repo.root), 0)
            self.assertIn("kept", out.getvalue())


if __name__ == "__main__":
    unittest.main()
