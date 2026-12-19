"""factory/ci/changed_tests.py: docs/pipeline-map/checks-and-remote.md."""

from __future__ import annotations

import importlib.util
import io
import os
import subprocess
import sys
import tempfile
import unittest
from contextlib import redirect_stdout
from pathlib import Path
from typing import Any
from unittest import mock

sys.path[:0] = [
    str(p / "tools/hartlib/src") for p in Path(__file__).resolve().parents if (p / "tools/hartlib/src").is_dir()
][:1] or sys.exit(f"no tools/hartlib/src above {__file__}")
import hartlib.root  # noqa: E402

ROOT = hartlib.root.REPO_ROOT
spec = importlib.util.spec_from_file_location("hart_changed_tests_test", ROOT / "factory/ci/changed_tests.py")
assert spec is not None and spec.loader is not None
CT: Any = importlib.util.module_from_spec(spec)
spec.loader.exec_module(CT)

FILES = {
    "tools/lib/rails.py": "X = 1\n",
    "tools/lib/yard.py": "from . import rails\n",
    "tools/lib/__init__.py": "",
    "tools/lib/tests/test_rails.py": "from tools.lib import rails\n",
    "tools/lib/tests/test_yard.py": "from tools.lib import yard\n",
    "tools/lib/tests/test_loaded.py": "SCRIPT = ROOT / 'tools/lib/rails.py'\n",
    "tools/lib/tests/test_shell.py": "run(['bash', 'tools/lib/deploy.sh'])\n",
    "tools/lib/tests/test_other.py": "import json\nrailsx = 1\n",
    "tools/lib/deploy.sh": "true\n",
}
TESTS = sorted(p for p in FILES if "/tests/" in p)


class Selection(unittest.TestCase):
    def setUp(self) -> None:
        self.root = Path(tempfile.mkdtemp())
        for rel, text in FILES.items():
            (self.root / rel).parent.mkdir(parents=True, exist_ok=True)
            (self.root / rel).write_text(text)

    def test_a_module_brings_the_tests_that_import_it_directly_or_through_another_or_name_it(self) -> None:
        self.assertEqual(
            CT.tests_for_code(["tools/lib/rails.py"], TESTS, self.root),
            ["tools/lib/tests/test_loaded.py", "tools/lib/tests/test_rails.py", "tools/lib/tests/test_yard.py"],
        )

    def test_a_shell_script_brings_the_tests_that_name_it(self) -> None:
        self.assertEqual(
            CT.tests_for_code(["tools/lib/deploy.sh"], TESTS, self.root), ["tools/lib/tests/test_shell.py"]
        )

    def test_a_changed_test_file_runs_itself(self) -> None:
        self.assertEqual(
            CT.tests_for_code(["tools/lib/tests/test_other.py"], TESTS, self.root), ["tools/lib/tests/test_other.py"]
        )

    def test_a_bare_import_by_stem_counts_as_naming_it(self) -> None:
        self.assertTrue(CT.names("factory/agent/capacity.py").search("sys.path.insert(0, d)\nimport capacity\n"))
        self.assertFalse(CT.names("factory/agent/capacity.py").search("free capacity left"))

    def test_select_reads_the_tracked_tests_and_keeps_deleted_paths(self) -> None:
        subprocess.run(["git", "init", "-q", str(self.root)], check=True)
        subprocess.run(["git", "-C", str(self.root), "add", "."], check=True)
        tests, read = CT.select(
            ["tools/lib/yard.py", "tools/lib/gone.py"], self.root, graph=lambda root: {"nodes": [], "edges": []}
        )
        self.assertEqual((tests, read), (["tools/lib/tests/test_yard.py"], ["tools/lib/yard.py", "tools/lib/gone.py"]))

    def test_a_deleted_module_still_selects_the_tests_that_name_or_import_it(self) -> None:
        subprocess.run(["git", "init", "-q", str(self.root)], check=True)
        subprocess.run(["git", "-C", str(self.root), "add", "."], check=True)
        (self.root / "tools/lib/rails.py").unlink()
        tests, read = CT.select(["tools/lib/rails.py"], self.root, graph=lambda root: {"nodes": [], "edges": []})
        self.assertEqual(read, ["tools/lib/rails.py"])
        self.assertEqual(tests, ["tools/lib/tests/test_loaded.py", "tools/lib/tests/test_rails.py"])

    def test_a_generic_or_shared_name_matches_only_its_module_path(self) -> None:
        for path, shared in (("tools/lib/utils.py", ()), ("tools/lib/rails.py", {"rails.py"})):
            stem = Path(path).stem
            pattern = CT.names(path, shared)
            self.assertIsNone(pattern.search(f"import {stem}\nrun('{stem}.py')\n"), path)
            self.assertTrue(pattern.search(f"from tools.lib import {stem}\n"), path)
            self.assertTrue(pattern.search(f"import tools.lib.{stem}\n"), path)
            self.assertTrue(pattern.search(f"ROOT / '{path}'\n"), path)
        self.assertIsNone(CT.names("tools/lib/__init__.py").search("import lib\n"))
        self.assertTrue(CT.names("tools/lib/__init__.py").search("import tools.lib\n"))

    def test_the_import_cache_sees_an_edited_file(self) -> None:
        test = self.root / "tools/lib/tests/test_other.py"
        self.assertNotIn(
            "tools/lib/rails.py", CT.changed_kind.import_closure("tools/lib/tests/test_other.py", self.root)
        )
        test.write_text("from tools.lib import rails\n")
        os.utime(test, ns=(test.stat().st_atime_ns, test.stat().st_mtime_ns + 10**9))
        self.assertIn("tools/lib/rails.py", CT.changed_kind.import_closure("tools/lib/tests/test_other.py", self.root))

    def test_a_new_untracked_test_file_runs_too(self) -> None:
        subprocess.run(["git", "init", "-q", str(self.root)], check=True)
        (self.root / "tools/lib/tests/test_new.py").write_text("x = 1\n")
        tests, _ = CT.select(["tools/lib/tests/test_new.py"], self.root, graph=lambda root: {"nodes": [], "edges": []})
        self.assertEqual(tests, ["tools/lib/tests/test_new.py"])


class Run(unittest.TestCase):
    def main(self, tests: list[str], *argv: str, ok: bool = True) -> tuple[int, str, list[str]]:
        ran: list[str] = []

        def run(rel: str, root: Path, main: Path | None = None) -> tuple[bool, str]:
            ran.append(rel)
            return ok, "boom"

        out = io.StringIO()
        with mock.patch.object(CT, "select", return_value=(tests, ["a.py"])), redirect_stdout(out):
            code = CT.main(["a.py", *argv], run=run)
        return code, out.getvalue(), ran

    def test_matching_tests_run_and_pass(self) -> None:
        code, out, ran = self.main(["t/tests/test_a.py", "t/tests/test_b.py"])
        self.assertEqual((code, sorted(ran)), (0, ["t/tests/test_a.py", "t/tests/test_b.py"]))
        self.assertIn("changed tests: 2 passed", out)

    def test_the_count_of_tests_run_goes_to_the_file_make_ready_names(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            file = Path(tmp) / "ran"
            with (
                mock.patch.dict(os.environ, {"HART_TESTS_RAN_FILE": str(file)}),
                mock.patch.object(CT, "select", return_value=(["t/tests/test_a.py", "t/tests/test_b.py"], ["a.py"])),
            ):
                run = lambda rel, root, main=None: (True, "..\nRan 7 tests in 0.1s\n\nOK")  # noqa: E731
                with redirect_stdout(io.StringIO()):
                    CT.main(["a.py"], run=run)
            self.assertEqual(file.read_text(encoding="utf-8"), "14")

    def test_a_failure_names_the_file_and_exits_one(self) -> None:
        code, out, _ = self.main(["t/tests/test_a.py"], ok=False)
        self.assertEqual(code, 1)
        self.assertIn("FAILED t/tests/test_a.py", out)

    def test_more_tests_than_the_limit_run_none_and_point_to_make_remote(self) -> None:
        code, out, ran = self.main([f"t/tests/test_{i}.py" for i in range(5)], "--limit", "4")
        self.assertEqual((code, ran), (CT.EXIT_TOO_MANY, []))
        self.assertIn('make remote CMD="./factory/check.sh"', out)

    def test_over_limit_ok_runs_none_and_passes_with_the_line(self) -> None:
        code, out, ran = self.main([f"t/tests/test_{i}.py" for i in range(5)], "--limit", "4", "--over-limit-ok")
        self.assertEqual((code, ran), (0, []))
        self.assertIn("over the local limit of 4", out)

    def test_quiet_prints_the_failures_and_the_last_line_only(self) -> None:
        code, out, _ = self.main(["t/tests/test_a.py", "t/tests/test_b.py"], "--quiet")
        self.assertEqual((code, out.strip()), (0, "changed tests: 2 passed"))
        code, out, _ = self.main(["t/tests/test_a.py"], "--quiet", ok=False)
        self.assertEqual(code, 1)
        self.assertIn("FAILED t/tests/test_a.py", out)

    def test_no_matching_test_is_a_pass_that_says_so(self) -> None:
        code, out, ran = self.main([])
        self.assertEqual((code, ran), (0, []))
        self.assertIn("changed tests: none", out)


if __name__ == "__main__":
    unittest.main()
