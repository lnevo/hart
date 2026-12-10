"""hartlib.core's gate and the old names of its modules (wiki/decisions/ADR-044-platform-domains.md)."""

import ast
import importlib
import re
import subprocess
import sys
import unittest
from pathlib import Path
from unittest import mock

sys.path[:0] = [
    str(p / "tools/hartlib/src") for p in Path(__file__).resolve().parents if (p / "tools/hartlib/src").is_dir()
][:1] or sys.exit(f"no tools/hartlib/src above {__file__}")
import hartlib  # noqa: E402
import hartlib.core  # noqa: E402
import hartlib.core.errors  # noqa: E402
import hartlib.core.files  # noqa: E402
import hartlib.root  # noqa: E402
from hartlib.layout import store_items  # noqa: E402

CORE = Path(hartlib.core.__file__).parent
SRC = CORE.parent.parent
# why: root.py stays at hartlib.root, the bootstrap's name, and runs the package's __init__.py on every import
CORE_FILES = [*sorted(CORE.rglob("*.py")), CORE.parent / "root.py", CORE.parent / "__init__.py"]
CORE_NAMES = ("hartlib.core", "hartlib.root")
CORE_FOLDERS = ("tools/hartlib/", "tools/env/")


def top_folders() -> set[str]:
    return {p.name for p in hartlib.root.REPO_ROOT.iterdir() if p.is_dir() and p.name != ".git"}


def domain_folders(text: str, tops: set[str]) -> list[str]:
    named = re.compile(r"(?<![\w.-])(?:" + "|".join(map(re.escape, sorted(tops))) + r")/[\w./-]*")
    return [m.group() for m in named.finditer(text) if not (m.group() + "/").startswith(CORE_FOLDERS)]


def package_of(path: Path, src: Path = SRC) -> str:
    return ".".join(path.relative_to(src).parent.parts)


def hartlib_imports(text: str, package: str) -> list[str]:
    found: list[str] = []
    for node in ast.walk(ast.parse(text)):
        if isinstance(node, ast.Import):
            found += [a.name for a in node.names]
        elif isinstance(node, ast.ImportFrom):
            base = package.rsplit(".", node.level - 1)[0] if node.level else ""
            module = ".".join(p for p in (base, node.module or "") if p)
            found += [f"{module}.{a.name}" for a in node.names]
    return [m for m in found if m.split(".")[0] == "hartlib"]


def outside_core(text: str, package: str, tops: set[str]) -> list[str]:
    imports = [
        m for m in hartlib_imports(text, package) if not any(m == n or m.startswith(n + ".") for n in CORE_NAMES)
    ]
    return domain_folders(text, tops) + imports


class CoreGateTest(unittest.TestCase):
    def test_core_names_no_domain_folder_and_imports_only_core(self):
        tops = top_folders()
        found = {}
        for path in CORE_FILES:
            bad = outside_core(path.read_text(encoding="utf-8"), package_of(path), tops)
            if bad:
                found[path.relative_to(CORE.parent).as_posix()] = bad
        self.assertEqual(found, {})
        self.assertIn(CORE / "files.py", CORE_FILES)

    def test_the_gate_finds_a_domain_folder_and_a_non_core_import(self):
        tops = top_folders()
        other = sorted(tops - {"tools"})[0]
        text = f'"""Reads {other}/x.csv once."""\nfrom .. import paths\nfrom . import errors\nimport hartlib.root\n'
        text += "# tools/hartlib/README.md and tools/env/hart.env are Core\n"
        self.assertEqual(outside_core(text, "hartlib.core", tops), [f"{other}/x.csv", "hartlib.paths"])
        self.assertEqual(outside_core("from hartlib import tables\n", "hartlib", tops), ["hartlib.tables"])

    def test_a_module_below_core_resolves_its_relative_imports_from_its_own_folder(self):
        sub = SRC / "hartlib/core/sub/x.py"
        self.assertEqual(package_of(sub), "hartlib.core.sub")
        text = "from . import y\nfrom ... import paths\n"
        self.assertEqual(outside_core(text, package_of(sub), top_folders()), ["hartlib.paths"])
        self.assertEqual(package_of(CORE.parent / "__init__.py"), "hartlib")


class OldNamesTest(unittest.TestCase):
    def test_an_old_name_is_the_core_module(self):
        for old, new in (("hartlib.errors", hartlib.core.errors), ("hartlib.files", hartlib.core.files)):
            self.assertIs(importlib.import_module(old), new)
            self.assertIs(sys.modules[old], new)
            self.assertIs(getattr(hartlib, old.rpartition(".")[2]), new)
            self.assertEqual(new.__spec__.name, new.__name__)
        self.assertIs(importlib.import_module("hartlib.errors").FactsError, hartlib.core.errors.FactsError)

    def test_python_m_runs_an_old_name_as_the_moved_module(self):
        done = subprocess.run(
            [sys.executable, "-m", "hartlib.level_devices", "--help"],
            capture_output=True,
            text=True,
            timeout=60,
            env={"PYTHONPATH": str(SRC)},
            check=False,
        )
        self.assertEqual(done.returncode, 0, done.stderr)
        self.assertIn("hartlib.level_devices", done.stdout)
        bad = subprocess.run(
            [sys.executable, "-m", "hartlib.devices", "no-such-command"],
            capture_output=True,
            text=True,
            timeout=60,
            env={"PYTHONPATH": str(SRC)},
            check=False,
        )
        self.assertEqual(bad.returncode, 2, bad.stderr)
        self.assertIn("invalid choice: 'no-such-command'", bad.stderr)

    def test_a_second_import_of_the_package_adds_no_second_finder(self):
        code = (
            "import sys; sys.path.insert(0, sys.argv[1]); import hartlib\n"
            "for name in [n for n in sys.modules if n == 'hartlib' or n.startswith('hartlib.')]:\n"
            "    del sys.modules[name]\n"
            "import hartlib, hartlib.files\n"
            "print(sum(type(f).__name__ == '_OldNames' for f in sys.meta_path))\n"
        )
        done = subprocess.run(
            [sys.executable, "-I", "-c", code, str(SRC)],
            capture_output=True,
            text=True,
            timeout=60,
        )
        self.assertEqual((done.returncode, done.stdout.strip()), (0, "1"), done.stderr)

    def test_a_module_on_the_core_names_raises_core_errors(self):
        self.assertTrue(issubclass(store_items.SplitError, hartlib.core.errors.HartlibError))

    def test_a_patch_of_an_old_name_patches_what_the_code_uses(self):
        readme = "tools/hartlib/README.md"
        self.assertEqual(hartlib.core.files.tracked_files(hartlib.root.REPO_ROOT, readme, submodules=False), [readme])
        with mock.patch("hartlib.files.SUBMODULE_MODE", "100644"):
            self.assertEqual(hartlib.core.files.tracked_files(hartlib.root.REPO_ROOT, readme, submodules=False), [])
        with mock.patch("hartlib.files.write_atomic") as fake:
            self.assertIs(hartlib.core.files.write_atomic, fake)
        self.assertIsNot(hartlib.core.files.write_atomic, fake)


if __name__ == "__main__":
    unittest.main()
