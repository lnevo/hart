"""Scripts that read the device master and the levels through hartlib.layout (wiki/decisions/ADR-044-platform-domains.md)."""

import importlib.util
import sys
import unittest
from pathlib import Path
from types import ModuleType

sys.path[:0] = [
    str(p / "tools/hartlib/src") for p in Path(__file__).resolve().parents if (p / "tools/hartlib/src").is_dir()
][:1] or sys.exit(f"no tools/hartlib/src above {__file__}")
from hartlib.root import REPO_ROOT, use  # noqa: E402

from hartlib.layout import devices, level_masts, levels  # noqa: E402

CALLERS = (
    ("jmri/layouts/hart/scripts", "audit_panel_tables.py", {"devices": devices, "levels": levels}),
    ("jmri/build/schematic", "layout_facts_levels.py", {"devices": devices, "level_masts": level_masts}),
    ("jmri/build/schematic", "cats_panel_bound.py", {"level_masts": level_masts}),
    ("docs/wiring/scripts", "lcos_standard.py", {"devices": devices}),
)


def load(folder: str, file: str) -> ModuleType:
    use(folder)
    name = Path(file).stem
    spec = importlib.util.spec_from_file_location(name, REPO_ROOT / folder / file)
    assert spec is not None and spec.loader is not None
    module = importlib.util.module_from_spec(spec)
    sys.modules[name] = module
    spec.loader.exec_module(module)
    return module


class DeviceLayoutCallersTest(unittest.TestCase):
    def test_each_script_uses_the_layout_modules(self) -> None:
        for folder, file, uses in CALLERS:
            module = load(folder, file)
            for name, lib in uses.items():
                with self.subTest(file=file, name=name):
                    self.assertIs(getattr(module, name), lib)
                    self.assertEqual(lib.__name__, f"hartlib.layout.{name}")

    def test_cats_panel_bound_reads_level_text_from_the_layout_levels(self) -> None:
        self.assertIs(load("jmri/build/schematic", "cats_panel_bound.py").level_text, levels.level_text)


if __name__ == "__main__":
    unittest.main()
