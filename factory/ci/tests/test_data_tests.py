"""factory/ci/data_tests.py: which tests read a changed data file, by the pipeline map, and the run's exit."""

from __future__ import annotations

import importlib.util
import io
import shlex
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
from hartlib import root

ROOT = root.REPO_ROOT
spec = importlib.util.spec_from_file_location("hart_data_tests_test", ROOT / "factory/ci/data_tests.py")
assert spec is not None and spec.loader is not None
DT: Any = importlib.util.module_from_spec(spec)
spec.loader.exec_module(DT)

GRAPH = {
    "nodes": [
        {"id": "d/cars.csv", "path": "d/cars.csv", "kind": "structured"},
        {"id": "out/t.xml", "path": "out/t.xml", "kind": "output"},
    ],
    "edges": [{"from": "d/cars.csv", "to": "tools/x/build_cars.py"}, {"from": "out/t.xml", "to": "tools/y.py"}],
}
TEXTS = {
    "a/tests/test_build_cars.py": "",
    "a/tests/test_counts.py": "ROOT / 'd/cars.csv'; 42 rows",
    "a/tests/test_other.py": "nothing here",
    "a/tests/test_y.py": "t.xml",
}


def read(path: Path) -> str:
    return TEXTS[str(path.relative_to(DT.ROOT))]


class Finds(unittest.TestCase):
    def test_structured_data_only(self) -> None:
        self.assertEqual(DT.data_files(["d/cars.csv", "out/t.xml", "x.py"], GRAPH), ["d/cars.csv"])

    def test_a_file_under_folder_boxes_is_the_innermost_box_once(self) -> None:
        boxes = [{"id": p, "path": p, "kind": "structured"} for p in ("m", "m/in", "m/in/deep", "m/i")]
        for order in (boxes, boxes[::-1]):
            graph = {"nodes": order, "edges": []}
            with self.subTest(first=order[0]["id"]):
                self.assertEqual(DT.data_files(["m/in/a.toml", "m/in/b.toml", "m/x.toml"], graph), ["m/in", "m"])

    def test_tests_that_name_the_file_or_test_a_map_reader(self) -> None:
        found = DT.tests_for(["d/cars.csv"], GRAPH, list(TEXTS), read=read)
        self.assertEqual(found, ["a/tests/test_build_cars.py", "a/tests/test_counts.py"])


class Runs(unittest.TestCase):
    def run_main(self, changed: list[str], run: Any) -> tuple[int, str]:
        out = io.StringIO()
        real = DT.tests_for
        with (
            mock.patch.object(DT, "changed_files", return_value=changed),
            mock.patch.object(DT, "git_lines", return_value=list(TEXTS)),
            mock.patch.object(DT, "load_graph", return_value=GRAPH),
            mock.patch.object(DT, "tests_for", lambda d, g, t: real(d, g, t, read=read)),
            redirect_stdout(out),
        ):
            code = DT.main(["--git"], run=run)
        return code, out.getvalue()

    def test_a_failure_exits_1_and_names_the_test(self) -> None:
        code, out = self.run_main(
            ["d/cars.csv"], lambda t, root, main=None: (t != "a/tests/test_counts.py", "AssertionError: 41 != 42")
        )
        self.assertEqual(code, 1, out)
        self.assertIn("FAILED a/tests/test_counts.py\n    AssertionError: 41 != 42", out)
        self.assertIn("ok a/tests/test_build_cars.py", out)
        self.assertTrue(out.strip().endswith("a/tests/test_counts.py"), out)

    def test_no_data_change_runs_nothing(self) -> None:
        ran: list[str] = []

        def run(test: str, root: Path, main: Path | None = None) -> tuple[bool, str]:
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
            (root / "t/test_ok.py").write_text(
                "import unittest\nclass T(unittest.TestCase):\n    def test_a(self): pass\n", encoding="utf-8"
            )
            (root / "t/test_bad.py").write_text(
                "import unittest\nclass T(unittest.TestCase):\n    def test_a(self): self.assertEqual(41, 42)\n",
                encoding="utf-8",
            )
            (root / "t/test_slow.py").write_text(
                "import time, unittest\nclass T(unittest.TestCase):\n    def test_a(self): time.sleep(5)\n",
                encoding="utf-8",
            )
            self.assertTrue(DT.run_test("t/test_ok.py", root)[0])
            ok, output = DT.run_test("t/test_bad.py", root)
            self.assertFalse(ok)
            self.assertIn("41 != 42", output)
            self.assertEqual((False, "timed out after 0.5 s"), DT.run_test("t/test_slow.py", root, timeout=0.5))


def fake_venv(top: Path, code: str) -> Path:
    """An ops/hart-ops/.venv/bin/python under `top` that is a shell script running `code` before python3."""
    py = top / DT.OPS_PY
    py.parent.mkdir(parents=True)
    py.write_text(f'#!/bin/sh\n{code}\nexec {shlex.quote(DT.sys.executable)} "$@"\n', encoding="utf-8")
    py.chmod(0o755)
    return py


class OpsVenv(unittest.TestCase):
    """Tests under ops/hart-ops/ run with its venv's Python: this checkout's, else the main checkout's."""

    def test_other_tests_use_this_python(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            fake_venv(Path(tmp), "")
            self.assertEqual(DT.python_for("tools/x/tests/test_a.py", Path(tmp), None), (DT.sys.executable, ""))

    def test_this_checkouts_venv_then_the_main_checkouts(self) -> None:
        with tempfile.TemporaryDirectory() as a, tempfile.TemporaryDirectory() as b:
            here, main = Path(a), Path(b)
            main_py = fake_venv(main, "")
            rel = "ops/hart-ops/tests/test_cards.py"
            self.assertEqual(DT.python_for(rel, here, main), (str(main_py.absolute()), ""))
            here_py = fake_venv(here, "")
            self.assertEqual(DT.python_for(rel, here, main), (str(here_py.absolute()), ""))

    def test_no_venv_runs_python3_and_a_failure_says_so(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            (root / "ops/hart-ops/tests").mkdir(parents=True)
            (root / "ops/hart-ops/tests/test_bad.py").write_text(
                "import unittest\nclass T(unittest.TestCase):\n    def test_a(self): self.fail('x')\n", encoding="utf-8"
            )
            self.assertEqual(DT.python_for("ops/hart-ops/tests/test_bad.py", root, None)[0], DT.sys.executable)
            ok, output = DT.run_test("ops/hart-ops/tests/test_bad.py", root)
            self.assertFalse(ok)
            self.assertIn(f"no {DT.OPS_PY} in this checkout or the main one", output)

    def test_a_timeout_with_no_venv_carries_the_note(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            (root / "ops/hart-ops/tests").mkdir(parents=True)
            (root / "ops/hart-ops/tests/test_slow.py").write_text(
                "import time, unittest\nclass T(unittest.TestCase):\n    def test_a(self): time.sleep(5)\n",
                encoding="utf-8",
            )
            ok, output = DT.run_test("ops/hart-ops/tests/test_slow.py", root, timeout=0.5)
            self.assertFalse(ok)
            self.assertIn("timed out after 0.5 s", output)
            self.assertIn(f"no {DT.OPS_PY} in this checkout or the main one", output)

    def test_run_test_runs_the_venv_python(self) -> None:
        with tempfile.TemporaryDirectory() as a, tempfile.TemporaryDirectory() as b:
            root, main = Path(a), Path(b)
            (root / "ops/hart-ops/tests").mkdir(parents=True)
            (root / "ops/hart-ops/tests/test_venv.py").write_text(
                "import os, unittest\nclass T(unittest.TestCase):\n"
                "    def test_a(self): self.assertEqual(os.environ.get('FAKE_VENV'), '1')\n",
                encoding="utf-8",
            )
            self.assertFalse(DT.run_test("ops/hart-ops/tests/test_venv.py", root, main=main)[0])
            fake_venv(main, "FAKE_VENV=1; export FAKE_VENV")
            self.assertEqual(DT.run_test("ops/hart-ops/tests/test_venv.py", root, main=main), (True, mock.ANY))

    def test_main_passes_the_main_checkout_only_for_ops_tests(self) -> None:
        graph = {
            "nodes": [{"id": "ops/hart-ops/data/cars.csv", "path": "ops/hart-ops/data/cars.csv", "kind": "structured"}],
            "edges": [],
        }
        seen: list[tuple[str, Path | None]] = []

        def run(test: str, root: Path, main: Path | None = None) -> tuple[bool, str]:
            seen.append((test, main))
            return True, ""

        with (
            mock.patch.object(DT, "changed_files", return_value=["ops/hart-ops/data/cars.csv"]),
            mock.patch.object(DT, "git_lines", return_value=["ops/hart-ops/tests/test_cars.py"]),
            mock.patch.object(DT, "load_graph", return_value=graph),
            mock.patch.object(DT, "tests_for", return_value=["ops/hart-ops/tests/test_cars.py"]),
            mock.patch.object(DT, "main_checkout", return_value=Path("/main")),
            redirect_stdout(io.StringIO()),
        ):
            self.assertEqual(DT.main(["--git"], run=run), 0)
        self.assertEqual(seen, [("ops/hart-ops/tests/test_cars.py", Path("/main"))])


class PoolSizeTest(unittest.TestCase):
    def test_least_of_default_slots_and_two(self) -> None:
        self.assertEqual(DT.pool_size(8, 12), 2)
        self.assertEqual(DT.pool_size(1, 12), 1)
        self.assertEqual(DT.pool_size(None, 12), 2)
        self.assertEqual(DT.pool_size(None, 3), 1)  # cores less two
        self.assertEqual(DT.pool_size(4, 4), 2)
        self.assertEqual(DT.pool_size(4, 2), 1)  # never below one

    def test_slots_from_check_sh_env(self) -> None:
        self.assertEqual(DT.env_slots({"CHECK_MAX_JOBS": "6"}), 6)
        self.assertIsNone(DT.env_slots({}))
        self.assertIsNone(DT.env_slots({"CHECK_MAX_JOBS": "x"}))


if __name__ == "__main__":
    unittest.main()
