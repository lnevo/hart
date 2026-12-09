"""hartlib.core's gate and the old names of its modules (wiki/decisions/ADR-044-platform-domains.md)."""

import ast
import importlib
import re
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
from hartlib import store_items  # noqa: E402

CORE = Path(hartlib.core.__file__).parent
# why: root.py stays at hartlib.root, the bootstrap's name, and is Core where it is
CORE_FILES = [*sorted(CORE.rglob("*.py")), CORE.parent / "root.py"]
CORE_NAMES = ("hartlib.core", "hartlib.root")
CORE_FOLDERS = ("tools/hartlib/", "tools/env/")


def top_folders() -> set[str]:
    return {p.name for p in hartlib.root.REPO_ROOT.iterdir() if p.is_dir() and p.name != ".git"}


def domain_folders(text: str, tops: set[str]) -> list[str]:
    named = re.compile(r"(?<![\w.-])(?:" + "|".join(map(re.escape, sorted(tops))) + r")/[\w./-]*")
    return [m.group() for m in named.finditer(text) if not (m.group() + "/").startswith(CORE_FOLDERS)]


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
            package = "hartlib.core" if path.parent == CORE else "hartlib"
            bad = outside_core(path.read_text(encoding="utf-8"), package, tops)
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


class OldNamesTest(unittest.TestCase):
    def test_an_old_name_is_the_core_module(self):
        for old, new in (("hartlib.errors", hartlib.core.errors), ("hartlib.files", hartlib.core.files)):
            self.assertIs(importlib.import_module(old), new)
            self.assertIs(sys.modules[old], new)
            self.assertIs(getattr(hartlib, old.rpartition(".")[2]), new)
            self.assertEqual(new.__spec__.name, new.__name__)
        self.assertIs(importlib.import_module("hartlib.errors").FactsError, hartlib.core.errors.FactsError)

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
