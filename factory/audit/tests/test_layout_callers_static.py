"""Callers of hartlib's subpackages that no test loads: wiki/decisions/ADR-044-platform-domains.md"""

import ast
import importlib
import sys
import unittest
from pathlib import Path

sys.path[:0] = [
    str(p / "tools/hartlib/src") for p in Path(__file__).resolve().parents if (p / "tools/hartlib/src").is_dir()
][:1] or sys.exit(f"no tools/hartlib/src above {__file__}")
from hartlib.root import REPO_ROOT  # noqa: E402

CALLERS = (
    "factory/audit/layout_facts_uss.py",
    "jmri/build/schematic/cats_panel_shapes.py",
    "jmri/scripts/generate_nx_pairs.py",
    "docs/wiring/scripts/node_grid_svg.py",
    "www/scripts/build_opspro_guide.py",
    "tools/hosts/mac/dispatcher/dispatcher.py",
)
SUBPACKAGES = ("hartlib.core", "hartlib.layout", "hartlib.ops", "hartlib.control")


def layout_uses(tree: ast.Module) -> dict[str, set[str]]:
    uses: dict[str, set[str]] = {}
    bound: dict[str, str] = {}
    for node in ast.walk(tree):
        if isinstance(node, ast.ImportFrom) and node.module and node.module.startswith(SUBPACKAGES):
            for alias in node.names:
                if node.module in SUBPACKAGES:
                    module = f"{node.module}.{alias.name}"
                    uses.setdefault(module, set())
                    bound[alias.asname or alias.name] = module
                else:
                    uses.setdefault(node.module, set()).add(alias.name)
    for node in ast.walk(tree):
        if isinstance(node, ast.Attribute) and isinstance(node.value, ast.Name) and node.value.id in bound:
            uses[bound[node.value.id]].add(node.attr)
    return uses


class LayoutCallersStaticTest(unittest.TestCase):
    def test_each_script_reads_names_that_exist_in_hartlib_layout(self) -> None:
        for rel in CALLERS:
            uses = layout_uses(ast.parse((REPO_ROOT / rel).read_text()))
            with self.subTest(script=Path(rel).name):
                self.assertTrue(uses, f"{rel} imports nothing from a hartlib subpackage")
            for module, names in uses.items():
                lib = importlib.import_module(module)
                for name in sorted(names):
                    with self.subTest(script=Path(rel).name, name=f"{module}.{name}"):
                        self.assertTrue(hasattr(lib, name))

    def test_a_missing_name_is_found(self) -> None:
        uses = layout_uses(ast.parse("from hartlib.layout import railroad_facts\nrailroad_facts.no_such_name\n"))
        self.assertEqual(uses, {"hartlib.layout.railroad_facts": {"no_such_name"}})
        self.assertFalse(hasattr(importlib.import_module("hartlib.layout.railroad_facts"), "no_such_name"))


if __name__ == "__main__":
    unittest.main()
