"""factory/ci/trim_coverage.py: the coverage records a test trim is held to (wiki/projects/repo-trim.md, T1)."""

from __future__ import annotations

import io
import json
import os
import shutil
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

OWNER = {"core/a.py": "core", "core/n.py": "core", "layout/b.py": "layout"}
SOURCES = {"core/a.py": "a = 1\nb = 2\nc = 3\nd = 4\n", "layout/b.py": "".join(f"x{i} = {i}\n" for i in range(10))}
TESTS_BEFORE = "def test_one(): pass\ndef test_two(): pass\n"
# why: runs one file from the checkout's root and one from a subfolder under coverage, as a unit suite's subprocess does
RECORDING_RUNNER = """import pathlib, subprocess, sys
data = pathlib.Path(sys.argv[sys.argv.index("--coverage") + 1])
data.mkdir(parents=True, exist_ok=True)
root = pathlib.Path(__file__).resolve().parents[2]
rc = data / "coveragerc"
rc.write_text(f"[run]\\ndata_file = {data / '.coverage'}\\nparallel = true\\nrelative_files = true\\nsource = {root}\\n")
for cwd, script in ((root, "core/a.py"), (root / "sub", "inner.py")):
    subprocess.run([sys.executable, "-m", "coverage", "run", f"--rcfile={rc}", script], cwd=cwd, check=True)
"""


def owner(path: str) -> str:
    return OWNER.get(path, "no_domain")


def cov(statements: int, lines: list[int], branch_total: int = 0, branches: list[list[int]] | None = None) -> dict:
    return {"statements": statements, "lines": lines, "branch_total": branch_total, "branches": branches or []}


def record(sha: str, files: dict[str, dict], branch: bool = True, suites: list[str] | None = None) -> dict:
    return {"sha": sha, "suites": suites or [], "skipped": [], "branch": branch, "files": files}


def git(root: Path, *args: str) -> str:
    env = {**os.environ, "GIT_AUTHOR_NAME": "t", "GIT_AUTHOR_EMAIL": "t@t", "GIT_COMMITTER_NAME": "t"}
    env["GIT_COMMITTER_EMAIL"] = "t@t"
    return subprocess.run(["git", *args], cwd=root, env=env, capture_output=True, text=True, check=True).stdout.strip()


class Repo:
    def __init__(self, tmp: Path, head_sources: dict[str, str] | None = None) -> None:
        self.root, self.records = tmp / "repo", tmp / "trim"
        self.root.mkdir()
        git(self.root, "init", "-q")
        for rel, text in {**SOURCES, "tests/test_a.py": TESTS_BEFORE}.items():
            (self.root / rel).parent.mkdir(parents=True, exist_ok=True)
            (self.root / rel).write_text(text, encoding="utf-8")
        git(self.root, "add", ".")
        git(self.root, "commit", "-qm", "base")
        self.base = git(self.root, "rev-parse", "HEAD")
        for rel, text in {**(head_sources or {}), "tests/test_a.py": "def test_one(): pass\n"}.items():
            (self.root / rel).write_text(text, encoding="utf-8")
        git(self.root, "commit", "-qam", "trim")
        self.head = git(self.root, "rev-parse", "HEAD")

    def write(self, sha: str, data: dict) -> None:
        path = tc.record_path(tc.content_key(self.root, sha), self.records)
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(json.dumps(data), encoding="utf-8")

    def held(self) -> tc.Verdict:
        return tc.held(self.root, self.base, self.records, owner)


class Held(unittest.TestCase):
    def setUp(self) -> None:
        self.tmp = tempfile.TemporaryDirectory()
        self.repo = Repo(Path(self.tmp.name))
        self.files = {"core/a.py": cov(4, [1, 2, 3], 2, [[2, 3], [2, -1]]), "layout/b.py": cov(10, [1, 2, 3, 4, 5])}
        self.repo.write(self.repo.base, record(self.repo.base, self.files))

    def tearDown(self) -> None:
        self.tmp.cleanup()

    def head(self, files: dict[str, dict], branch: bool = True, suites: list[str] | None = None) -> None:
        self.repo.write(self.repo.head, record(self.repo.head, files, branch, suites))

    def test_a_trim_with_equal_coverage_holds(self) -> None:
        self.head(self.files)
        got = self.repo.held()
        self.assertEqual(got.state, "held")
        self.assertIn("every line and branch a test ran", got.lines[0])

    def test_a_trim_that_loses_a_line_fails_naming_the_domain_file_and_line(self) -> None:
        self.head({**self.files, "core/a.py": cov(4, [1, 3], 2, [[2, 3], [2, -1]])})
        want = ["core: core/a.py: line(s) 2 ran at the base and run in no test now"]
        self.assertEqual(self.repo.held(), tc.Verdict("fell", want))

    def test_deleting_a_fully_run_redundant_test_holds(self) -> None:
        self.repo.write(self.repo.base, record(self.repo.base, {**self.files, "tests/test_a.py": cov(2, [1, 2])}))
        self.head(self.files)
        self.assertEqual(self.repo.held().state, "held")

    def test_new_covered_code_does_not_hide_a_lost_line(self) -> None:
        lost = cov(4, [1, 3], 2, [[2, 3], [2, -1]])
        self.head({**self.files, "core/a.py": lost, "core/n.py": cov(50, list(range(1, 51)))})
        self.assertEqual(self.repo.held().state, "fell")

    def test_a_lost_line_in_a_domain_the_change_never_touched_fails(self) -> None:
        self.head({**self.files, "layout/b.py": cov(10, [1, 2, 3, 4])})
        got = self.repo.held()
        self.assertEqual(got.state, "fell")
        self.assertIn("layout: layout/b.py: line(s) 5 ran", got.lines[0])

    def test_a_lost_branch_fails_when_both_records_have_branches(self) -> None:
        lost_arc = {**self.files, "core/a.py": cov(4, [1, 2, 3], 2, [[2, 3]])}
        self.head(lost_arc)
        got = self.repo.held()
        self.assertEqual(got.state, "fell")
        self.assertIn("2->-1", got.lines[0])
        self.head(lost_arc, branch=False)
        got = self.repo.held()
        self.assertEqual(got.state, "held")
        self.assertIn("no branch data", got.lines[0])

    def test_a_source_file_gone_at_head_is_not_a_loss(self) -> None:
        git(self.repo.root, "rm", "-q", "layout/b.py")
        git(self.repo.root, "commit", "-qm", "drop b")
        self.repo.head = git(self.repo.root, "rev-parse", "HEAD")
        self.head({"core/a.py": self.files["core/a.py"]})
        self.assertEqual(self.repo.held().state, "held")

    def test_a_file_left_out_of_the_head_record_but_still_there_loses_its_lines(self) -> None:
        self.head({"core/a.py": self.files["core/a.py"]})
        got = self.repo.held()
        self.assertEqual(got.state, "fell")
        self.assertIn("layout/b.py: line(s) 1-5 ran", got.lines[0])

    def test_a_missing_record_is_unknown_and_names_the_command(self) -> None:
        got = self.repo.held()
        self.assertEqual(got.state, "unknown")
        self.assertIn(f"trim_coverage.py {self.repo.base[:12]} {self.repo.head[:12]}", got.lines[0])

    def test_a_record_lost_to_a_failed_measure_names_the_side_and_its_log(self) -> None:
        self.head(self.files)
        log = tc.failed_log(self.repo.base, self.repo.records)
        tc.record_path(tc.content_key(self.repo.root, self.repo.base), self.repo.records).unlink()
        got = self.repo.held()
        self.assertIn("no coverage record of the base", got.lines[0])
        log.parent.mkdir(parents=True, exist_ok=True)
        log.write_text("--- tools/hosts (3s) FAILED (exit 1)\n", encoding="utf-8")
        got = self.repo.held()
        self.assertEqual(got.state, "unknown")
        self.assertIn(f"the base measure of {self.repo.base[:12]} failed", got.lines[0])
        self.assertIn(str(log), got.lines[0])
        self.assertIn("trim-records-base artifact", got.lines[0])

    def test_the_table_of_a_failed_measure_names_the_side_that_failed(self) -> None:
        tc.failed_log(self.repo.head, self.repo.records).parent.mkdir(parents=True)
        tc.failed_log(self.repo.head, self.repo.records).write_text("x\n", encoding="utf-8")
        err = io.StringIO()
        with mock.patch.dict(os.environ, {tc.TRIM_ENV: str(self.repo.records)}), redirect_stderr(err):
            self.assertEqual(tc.main(["--table", self.repo.base, self.repo.head], self.repo.root), 1)
        self.assertIn(f"the head measure of {self.repo.head[:12]} failed", err.getvalue())

    def test_an_unreadable_record_is_unknown(self) -> None:
        path = tc.record_path(self.repo.head, self.repo.records)
        path.parent.mkdir(parents=True)
        path.write_text("{", encoding="utf-8")
        got = self.repo.held()
        self.assertEqual(got.state, "unknown")
        self.assertIn("cannot read the coverage record", got.lines[0])

    def test_records_of_different_suites_are_unknown(self) -> None:
        self.head(self.files, suites=["tests"])
        got = self.repo.held()
        self.assertEqual(got.state, "unknown")
        self.assertIn("ran different suites", got.lines[0])

    def test_uncommitted_python_changes_are_unknown(self) -> None:
        self.head(self.files)
        (self.repo.root / "tests/test_a.py").write_text("", encoding="utf-8")
        got = self.repo.held()
        self.assertEqual(got.state, "unknown")
        self.assertIn("differ from HEAD", got.lines[0])

    def commit(self, rel: str, text: str) -> str:
        (self.repo.root / rel).parent.mkdir(parents=True, exist_ok=True)
        (self.repo.root / rel).write_text(text, encoding="utf-8")
        git(self.repo.root, "add", rel)
        git(self.repo.root, "commit", "-qm", f"edit {rel}")
        return git(self.repo.root, "rev-parse", "HEAD")

    def test_a_record_is_reused_after_a_merge_of_main_that_changed_no_python_or_config(self) -> None:
        self.head(self.files)
        measured = self.repo.head
        git(self.repo.root, "checkout", "-q", "-b", "main-moved", self.repo.base)
        self.commit("docs/note.md", "main moved\n")
        git(self.repo.root, "checkout", "-q", "-")
        git(self.repo.root, "merge", "-q", "--no-edit", "main-moved")
        merged = git(self.repo.root, "rev-parse", "HEAD")
        self.assertNotEqual(merged, measured)
        self.assertEqual(tc.content_key(self.repo.root, merged), tc.content_key(self.repo.root, measured))
        got = self.repo.held()
        self.assertEqual(got.state, "held")

    def test_a_record_is_not_reused_when_a_python_or_test_config_file_changed(self) -> None:
        self.head(self.files)
        for rel in ("core/a.py", "tests/conftest.py", "pytest.ini", "pyproject.toml", "requirements-test.txt"):
            was = tc.content_key(self.repo.root, git(self.repo.root, "rev-parse", "HEAD"))
            now = tc.content_key(self.repo.root, self.commit(rel, f"# {rel}\n"))
            self.assertNotEqual(was, now, rel)
            got = self.repo.held()
            self.assertEqual(got.state, "unknown", rel)
            self.assertIn("no coverage record", got.lines[0])

    def test_a_data_file_leaves_the_key_alone(self) -> None:
        was = tc.content_key(self.repo.root, self.repo.head)
        self.assertEqual(tc.content_key(self.repo.root, self.commit("data/x.toml", "x = 1\n")), was)
        self.assertTrue(was.startswith(tc.KEY_PREFIX))

    def test_a_record_under_its_commit_from_before_content_keys_is_still_read(self) -> None:
        path = tc.record_path(self.repo.head, self.repo.records)
        path.parent.mkdir(parents=True)
        path.write_text(json.dumps(record(self.repo.head, self.files)), encoding="utf-8")
        self.assertEqual(tc.find_record(self.repo.root, self.repo.head, self.repo.records), path)
        self.assertEqual(self.repo.held().state, "held")

    def test_the_record_folder_follows_the_environment(self) -> None:
        with mock.patch.dict(os.environ, {tc.TRIM_ENV: "/somewhere"}):
            self.assertEqual(tc.record_path("abc"), Path("/somewhere/abc/coverage.json"))
        with mock.patch.dict(os.environ, {tc.TRIM_ENV: ""}):
            self.assertEqual(tc.record_path("abc"), Path.home() / ".cache/hart/trim/abc/coverage.json")


class EditedSource(unittest.TestCase):
    def test_lines_of_an_edited_file_are_matched_across_the_edit(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            repo = Repo(Path(tmp), {"core/a.py": "new = 0\n" + SOURCES["core/a.py"]})
            repo.write(repo.base, record(repo.base, {"core/a.py": cov(4, [2, 3], 2, [[2, 3], [3, -1]])}))
            # why: an exit arc ends at minus the code object's first line, which the inserted line moves too
            repo.write(repo.head, record(repo.head, {"core/a.py": cov(5, [3, 4], 2, [[3, 4], [4, -2]])}))
            self.assertEqual(repo.held().state, "held")
            repo.write(repo.head, record(repo.head, {"core/a.py": cov(5, [2, 3], 2, [[3, 4], [4, -2]])}))
            got = repo.held()
            self.assertEqual(got.state, "fell")
            self.assertIn("core/a.py: line(s) 3 ran", got.lines[0])

    def test_line_map_skips_changed_lines(self) -> None:
        self.assertEqual(tc.line_map("a\nb\nc\n", "a\nX\nc\n"), {1: 1, 3: 3})


class Measure(unittest.TestCase):
    def test_the_checkout_is_a_clean_git_checkout_of_the_commit_and_goes_away(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            repo = Repo(Path(tmp))
            into = Path(tmp) / "copy"
            with mock.patch.object(tc, "LINKS", ()):
                tc._checkout(repo.root, repo.base, into)
            self.assertIn("test_two", (into / "tests/test_a.py").read_text(encoding="utf-8"))
            self.assertEqual(git(into, "rev-parse", "HEAD"), repo.base)
            self.assertEqual(git(into, "status", "--porcelain", "-uall"), "")
            tc._drop(repo.root, into)
            self.assertFalse(into.exists())
            self.assertNotIn(str(into), git(repo.root, "worktree", "list"))

    def test_a_submodule_is_cloned_at_the_commits_pin_without_the_network(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            sub = Path(tmp) / "sub"
            sub.mkdir()
            git(sub, "init", "-q")
            (sub / "plugin.txt").write_text("one\n", encoding="utf-8")
            git(sub, "add", ".")
            git(sub, "commit", "-qm", "one")
            pin = git(sub, "rev-parse", "HEAD")
            repo = Repo(Path(tmp))
            git(repo.root, "-c", "protocol.file.allow=always", "submodule", "add", "-q", str(sub), "ext/sub")
            git(repo.root, "commit", "-qm", "sub")
            (sub / "plugin.txt").write_text("two\n", encoding="utf-8")
            git(sub, "commit", "-qam", "two")
            git(repo.root / "ext/sub", "pull", "-q")
            into = Path(tmp) / "copy"
            with mock.patch.object(tc, "LINKS", ()), mock.patch.object(tc, "SUBMODULES", ("ext/sub",)):
                tc._checkout(repo.root, git(repo.root, "rev-parse", "HEAD"), into)
            self.assertEqual(git(into / "ext/sub", "rev-parse", "HEAD"), pin)
            self.assertEqual((into / "ext/sub/plugin.txt").read_text(encoding="utf-8"), "one\n")
            self.assertEqual(git(into, "status", "--porcelain", "-uall"), "")
            tc._drop(repo.root, into)

    def test_an_ops_venv_without_coverage_gets_the_pin_in_a_folder_of_its_own(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            (root / "requirements.txt").write_text("numpy==1\ncoverage==7.18.0\n", encoding="utf-8")
            calls: list[list[str]] = []

            def fake(has: int) -> object:
                def run(argv: list[str], **kw: object) -> subprocess.CompletedProcess:
                    calls.append(argv)
                    return subprocess.CompletedProcess(
                        argv, has if argv[1:] == ["-c", "import coverage"] else 0, "", ""
                    )

                return run

            with mock.patch.object(tc.subprocess, "run", fake(0)):
                self.assertIsNone(tc._ops_coverage(root, root / "trim"))
            self.assertEqual(calls, [])
            (root / tc.OPS_PY).parent.mkdir(parents=True)
            (root / tc.OPS_PY).write_text("", encoding="utf-8")
            with mock.patch.object(tc.subprocess, "run", fake(0)):
                self.assertIsNone(tc._ops_coverage(root, root / "trim"))
            with mock.patch.object(tc.subprocess, "run", fake(1)):
                into = tc._ops_coverage(root, root / "trim")
            self.assertEqual(into, str(root / "trim/ops-coverage-7.18.0"))
            self.assertEqual(calls[-1][1:6], ["-m", "pip", "--python", str(root / tc.OPS_PY), "install"])
            self.assertEqual(calls[-1][-3:], ["--target", into, "coverage==7.18.0"])

    def test_a_checkout_whose_folder_was_lost_is_pruned_before_the_next(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            repo = Repo(Path(tmp))
            into = Path(tmp) / "copy"
            with mock.patch.object(tc, "LINKS", ()):
                tc._checkout(repo.root, repo.base, into)
                shutil.rmtree(into)
                tc._checkout(repo.root, repo.head, into)
            self.assertEqual(git(into, "rev-parse", "HEAD"), repo.head)
            self.assertNotIn("prunable", git(repo.root, "worktree", "list", "--porcelain"))
            tc._drop(repo.root, into)

    def test_an_old_failure_log_goes_when_a_new_measure_starts(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            repo = Repo(Path(tmp))
            log = tc.record_path(repo.base, repo.records).with_name("failed.log")
            log.parent.mkdir(parents=True)
            log.write_text("old\n", encoding="utf-8")
            with (
                mock.patch.object(tc, "_ops_coverage", side_effect=tc.TrimError("no pip")),
                self.assertRaises(tc.TrimError),
            ):
                tc.measure(repo.root, repo.base, (), repo.records)
            self.assertFalse(log.exists())

    def test_a_file_recorded_from_a_subfolder_is_left_out_and_the_record_is_written(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            repo = Repo(Path(tmp))
            (repo.root / "sub").mkdir()
            (repo.root / "sub/inner.py").write_text("y = 2\n", encoding="utf-8")
            runner = repo.root / "factory/ci/random_order.py"
            runner.parent.mkdir(parents=True)
            runner.write_text(RECORDING_RUNNER, encoding="utf-8")
            git(repo.root, "add", ".")
            git(repo.root, "commit", "-qm", "runner")
            sha = git(repo.root, "rev-parse", "HEAD")
            with mock.patch.object(tc, "LINKS", ()):
                path = tc.measure(repo.root, sha, (), repo.records)
            self.assertEqual(path, tc.record_path(tc.content_key(repo.root, sha), repo.records))
            self.assertEqual(tc.load_record(path).sha, sha)
            files = tc.load_record(path).files
            self.assertEqual(files["core/a.py"].lines, frozenset({1, 2, 3, 4}))
            self.assertNotIn("inner.py", files)

    def test_a_skipped_suite_writes_no_record(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            repo = Repo(Path(tmp))
            runner = repo.root / "factory/ci/random_order.py"
            runner.parent.mkdir(parents=True)
            runner.write_text("print('ops/hart-ops/tests skipped: no Python here')\n", encoding="utf-8")
            git(repo.root, "add", ".")
            git(repo.root, "commit", "-qm", "runner")
            sha = git(repo.root, "rev-parse", "HEAD")
            with mock.patch.object(tc, "LINKS", ()), self.assertRaises(tc.TrimError) as err:
                tc.measure(repo.root, sha, (), repo.records)
            self.assertIn("suites were skipped (ops/hart-ops/tests)", str(err.exception))
            self.assertFalse(tc.record_path(sha, repo.records).exists())
            self.assertIn("skipped", tc.record_path(sha, repo.records).with_name("failed.log").read_text())

    def test_report_keeps_source_lines_and_leaves_tests_out(self) -> None:
        tree = Path("/tmp/hart-trim-x")
        entry = {
            "summary": {"num_statements": 4, "num_branches": 2},
            "executed_lines": [3, 1],
            "executed_branches": [[2, -1]],
        }
        report = {"files": {str(tree / "core/a.py"): entry, "core/tests/test_a.py": entry}}
        want = {"core/a.py": {"statements": 4, "lines": [1, 3], "branch_total": 2, "branches": [[2, -1]]}}
        self.assertEqual(tc._files(report, tree), want)

    def test_a_test_file_in_an_old_record_does_not_count(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / "r.json"
            path.write_text(json.dumps(record("s", {"tests/test_a.py": cov(1, [1]), "core/a.py": cov(1, [1])})))
            self.assertEqual(list(tc.load_record(path).files), ["core/a.py"])

    def test_a_failed_suite_writes_no_record(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            repo = Repo(Path(tmp))
            runner = repo.root / "factory/ci/random_order.py"
            runner.parent.mkdir(parents=True)
            runner.write_text(
                "import sys\nprint('--- tools/hosts (3s) FAILED (exit 1)')\nprint('1 failed')\nsys.exit(1)\n",
                encoding="utf-8",
            )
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
            self.assertIn("the unit suites failed (tools/hosts)", str(err.exception))
            self.assertFalse(tc.record_path(sha, repo.records).exists())
            self.assertIn("1 failed", tc.record_path(sha, repo.records).with_name("failed.log").read_text())
            self.assertNotIn("hart-trim-", git(repo.root, "worktree", "list"))

    def test_no_coverage_module_is_one_clear_error(self) -> None:
        def fake(argv: list[str], **kw: object) -> subprocess.CompletedProcess:
            return subprocess.CompletedProcess(argv, 1 if argv[1:] == ["-c", "import coverage"] else 0, b"", b"")

        with mock.patch.object(tc.subprocess, "run", fake), self.assertRaises(tc.TrimError) as err:
            tc.measure(Path("."), "a" * 40)
        self.assertIn("no coverage module", str(err.exception))


class Gate(unittest.TestCase):
    def setUp(self) -> None:
        self.tmp = tempfile.TemporaryDirectory()
        self.repo = Repo(Path(self.tmp.name))

    def tearDown(self) -> None:
        self.tmp.cleanup()

    def gate(self, base: str) -> tuple[int, str, str]:
        out, err = io.StringIO(), io.StringIO()
        with redirect_stdout(out), redirect_stderr(err):
            code = tc.main(["--fewer", base], self.repo.root)
        return code, out.getvalue(), err.getvalue()

    def test_a_test_function_dropped_since_the_base_opens_the_gate(self) -> None:
        self.assertTrue(tc.fewer(self.repo.root, self.repo.base))
        self.assertEqual(self.gate(self.repo.base)[:2], (0, "fell=true\n"))

    def test_the_same_count_keeps_the_gate_shut(self) -> None:
        self.assertFalse(tc.fewer(self.repo.root, self.repo.head))

    def test_more_tests_keep_the_gate_shut(self) -> None:
        (self.repo.root / "tests/test_a.py").write_text(TESTS_BEFORE + "def test_three(): pass\n", encoding="utf-8")
        git(self.repo.root, "commit", "-qam", "more")
        self.assertFalse(tc.fewer(self.repo.root, self.repo.base))

    def test_a_test_file_deleted_with_the_script_it_imports_keeps_the_gate_shut(self) -> None:
        root = self.repo.root
        (root / "tools").mkdir()
        (root / "tools/gone.py").write_text("x = 1\n", encoding="utf-8")
        (root / "tests/test_gone.py").write_text("import gone\ndef test_g(): pass\n", encoding="utf-8")
        git(root, "add", ".")
        git(root, "commit", "-qm", "gone")
        base = git(root, "rev-parse", "HEAD")
        git(root, "rm", "-q", "tools/gone.py", "tests/test_gone.py")
        git(root, "commit", "-qm", "drop")
        self.assertFalse(tc.fewer(root, base))

    def test_a_test_file_deleted_with_the_data_file_it_names_keeps_the_gate_shut(self) -> None:
        root = self.repo.root
        (root / "data").mkdir()
        (root / "data/gone.toml").write_text("x = 1\n", encoding="utf-8")
        (root / "tests/test_gone.py").write_text("P = 'data/gone.toml'\ndef test_g(): pass\n", encoding="utf-8")
        git(root, "add", ".")
        git(root, "commit", "-qm", "gone")
        base = git(root, "rev-parse", "HEAD")
        git(root, "rm", "-q", "data/gone.toml", "tests/test_gone.py")
        git(root, "commit", "-qm", "drop")
        self.assertFalse(tc.fewer(root, base))

    def test_a_base_that_is_no_commit_shuts_the_gate_and_says_why(self) -> None:
        code, out, err = self.gate("no-such-ref")
        self.assertEqual((code, out), (0, "fell=false\n"))
        self.assertIn("no test count against no-such-ref", err)


class FailedMeasure(unittest.TestCase):
    def test_main_exits_1_with_the_reason_so_ci_warns_and_habits_keeps_the_count_rule(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            repo = Repo(Path(tmp))
            err = io.StringIO()
            with (
                mock.patch.dict(os.environ, {tc.TRIM_ENV: str(repo.records)}),
                mock.patch.object(tc, "measure", mock.Mock(side_effect=tc.TrimError("no coverage module"))),
                redirect_stdout(io.StringIO()),
                redirect_stderr(err),
            ):
                self.assertEqual(tc.main([repo.base, repo.head], repo.root), 1)
                self.assertEqual(tc.held(repo.root, repo.base, owner=owner).state, "unknown")
            self.assertIn("trim_coverage: no coverage module", err.getvalue())


class Table(unittest.TestCase):
    def test_the_table_has_a_row_per_domain(self) -> None:
        was = tc.Record(
            "b", (), (), True, {"core/a.py": tc.FileCov(4, frozenset({1, 2, 3}), 2, frozenset({(1, 2), (1, 3)}))}
        )
        now = tc.Record("h", (), (), True, {"core/a.py": tc.FileCov(4, frozenset({1, 2, 3}), 2, frozenset({(1, 2)}))})
        text = tc.table(was, now, owner)
        self.assertIn("| core | 75.00% (3/4) | 75.00% (3/4) | 100.00% (2/2) | 50.00% (1/2) |", text)

    def test_ranges_join_runs_and_cap_the_list(self) -> None:
        self.assertEqual(tc.ranges([5, 1, 2, 3]), "1-3, 5")
        self.assertTrue(tc.ranges(range(1, 40, 2)).endswith("and 12 more"))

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
