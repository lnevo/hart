"""hartlib.core's gate and the old names of its modules (wiki/decisions/ADR-044-platform-domains.md)."""

import ast
import importlib.util
import re
import subprocess
import sys
import unittest
from pathlib import Path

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
    def test_the_flat_old_names_are_gone(self):
        for old in (
            "hartlib.errors",
            "hartlib.files",
            "hartlib.paths",
            "hartlib.devices",
            "hartlib.operations",
            "hartlib.hosts",
        ):
            with self.subTest(old=old):
                self.assertIsNone(importlib.util.find_spec(old))
        self.assertEqual(hartlib.__all__, ["control", "core", "layout", "ops"])
        self.assertFalse(any(type(f).__module__ == "hartlib" for f in sys.meta_path))

    def test_python_m_runs_a_moved_module_by_its_new_name(self):
        done = subprocess.run(
            [sys.executable, "-m", "hartlib.layout.level_devices", "--help"],
            capture_output=True,
            text=True,
            timeout=60,
            env={"PYTHONPATH": str(SRC)},
            check=False,
        )
        self.assertEqual(done.returncode, 0, done.stderr)
        self.assertIn("hartlib.layout.level_devices", done.stdout)

    def test_python_m_refuses_an_old_name(self):
        bad = subprocess.run(
            [sys.executable, "-m", "hartlib.devices", "check"],
            capture_output=True,
            text=True,
            timeout=60,
            env={"PYTHONPATH": str(SRC)},
            check=False,
        )
        self.assertEqual(bad.returncode, 1, bad.stderr)
        self.assertIn("No module named hartlib.devices", bad.stderr)

    def test_every_module_imports_by_its_subpackage_name(self):
        for sub in ("core", "layout", "ops", "control"):
            for file in sorted((SRC / "hartlib" / sub).glob("*.py")):
                name = f"hartlib.{sub}.{file.stem}" if file.stem != "__init__" else f"hartlib.{sub}"
                with self.subTest(name=name):
                    self.assertEqual(importlib.import_module(name).__name__, name)

    def test_no_tracked_python_file_imports_a_flat_old_name(self):
        top = {"root", "film_pace", "hand_tables", "core", "layout", "ops", "control"}
        pattern = re.compile(r"^\s*from hartlib import ([^#\n(]+)", re.M)
        done = subprocess.run(
            ["git", "ls-files", "*.py"], cwd=hartlib.root.REPO_ROOT, capture_output=True, text=True, check=True
        )
        found = []
        for rel in done.stdout.split():
            if rel.startswith(("archive/", "external/")):
                continue
            for m in pattern.finditer((hartlib.root.REPO_ROOT / rel).read_text(encoding="utf-8", errors="replace")):
                names = {n.strip().split(" as ")[0] for n in m.group(1).split(",")} - {""}
                found += [f"{rel}: {n}" for n in sorted(names - top)]
        self.assertEqual(found, [])

    def test_a_module_on_the_core_names_raises_core_errors(self):
        self.assertTrue(issubclass(store_items.SplitError, hartlib.core.errors.HartlibError))


if __name__ == "__main__":
    unittest.main()
