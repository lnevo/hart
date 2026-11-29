"""tools/ci/data_tests.py: which tests read a changed data file, by the pipeline map, and the run's exit."""
from __future__ import annotations

import importlib.util
import io
import tempfile
import unittest
from contextlib import redirect_stdout
from pathlib import Path
from typing import Any
from unittest import mock

ROOT = Path(__file__).resolve().parents[3]
spec = importlib.util.spec_from_file_location("hart_data_tests_test", ROOT / "tools/ci/data_tests.py")
assert spec is not None and spec.loader is not None
DT: Any = importlib.util.module_from_spec(spec)
spec.loader.exec_module(DT)

GRAPH = {"nodes": [{"id": "d/cars.csv", "path": "d/cars.csv", "kind": "structured"},
                   {"id": "out/t.xml", "path": "out/t.xml", "kind": "output"}],
         "edges": [{"from": "d/cars.csv", "to": "tools/x/build_cars.py"}, {"from": "out/t.xml", "to": "tools/y.py"}]}
TEXTS = {"a/tests/test_build_cars.py": "", "a/tests/test_counts.py": "ROOT / 'd/cars.csv'; 42 rows",
         "a/tests/test_other.py": "nothing here", "a/tests/test_y.py": "t.xml"}


def read(path: Path) -> str:
    return TEXTS[str(path.relative_to(DT.ROOT))]


class Finds(unittest.TestCase):
    def test_structured_data_only(self) -> None:
        self.assertEqual(DT.data_files(["d/cars.csv", "out/t.xml", "x.py"], GRAPH), ["d/cars.csv"])

    def test_tests_that_name_the_file_or_test_a_map_reader(self) -> None:
        found = DT.tests_for(["d/cars.csv"], GRAPH, list(TEXTS), read=read)
        self.assertEqual(found, ["a/tests/test_build_cars.py", "a/tests/test_counts.py"])


class Runs(unittest.TestCase):
    def run_main(self, changed: list[str], run: Any) -> tuple[int, str]:
        out = io.StringIO()
        real = DT.tests_for
        with mock.patch.object(DT, "changed_files", return_value=changed), \
                mock.patch.object(DT, "git_lines", return_value=list(TEXTS)), \
                mock.patch.object(DT.json, "loads", return_value=GRAPH), \
                mock.patch.object(DT, "tests_for", lambda d, g, t: real(d, g, t, read=read)), redirect_stdout(out):
            code = DT.main(["--git"], run=run)
        return code, out.getvalue()

    def test_a_failure_exits_1_and_names_the_test(self) -> None:
        code, out = self.run_main(["d/cars.csv"], lambda t, root: (t != "a/tests/test_counts.py", "AssertionError: 41 != 42"))
        self.assertEqual(code, 1, out)
        self.assertIn("FAILED a/tests/test_counts.py\n    AssertionError: 41 != 42", out)
        self.assertIn("ok a/tests/test_build_cars.py", out)
        self.assertTrue(out.strip().endswith("a/tests/test_counts.py"), out)

    def test_no_data_change_runs_nothing(self) -> None:
        ran: list[str] = []
        def run(test: str, root: Path) -> tuple[bool, str]:
            ran.append(test)
            return True, ""

        code, out = self.run_main(["x.py"], run)
        self.assertEqual((code, ran), (0, []))
        self.assertIn("no changed data file", out)


class RunTest(unittest.TestCase):
    def test_a_pass_a_failure_with_its_output_and_a_timeout(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            (root / "t").mkdir()
            (root / "t/test_ok.py").write_text("import unittest\nclass T(unittest.TestCase):\n"
                                               "    def test_a(self): pass\n", encoding="utf-8")
            (root / "t/test_bad.py").write_text("import unittest\nclass T(unittest.TestCase):\n"
                                                "    def test_a(self): self.assertEqual(41, 42)\n", encoding="utf-8")
            (root / "t/test_slow.py").write_text("import time, unittest\nclass T(unittest.TestCase):\n"
                                                 "    def test_a(self): time.sleep(5)\n", encoding="utf-8")
            self.assertTrue(DT.run_test("t/test_ok.py", root)[0])
            ok, output = DT.run_test("t/test_bad.py", root)
            self.assertFalse(ok)
            self.assertIn("41 != 42", output)
            self.assertEqual((False, "timed out after 0.5 s"), DT.run_test("t/test_slow.py", root, timeout=0.5))


if __name__ == "__main__":
    unittest.main()
