"""hide_band_panels.py's text: the panels it hides, the one name it leaves in JMRI's shared Jython engine, ASCII."""

import ast
import sys
import unittest
from pathlib import Path

sys.path[:0] = [
    str(p / "tools/hartlib/src") for p in Path(__file__).resolve().parents if (p / "tools/hartlib/src").is_dir()
][:1] or sys.exit(f"no tools/hartlib/src above {__file__}")
import hartlib.root  # noqa: E402

hartlib.root.use("jmri/layouts/hart/scripts")
from hartlib.layout import bands  # noqa: E402

SCRIPT = hartlib.root.REPO_ROOT / "jmri/layouts/hart/scripts/hide_band_panels.py"


class HideBandPanels(unittest.TestCase):
    def test_the_names_are_hartlibs(self):
        cls = next(n for n in ast.parse(SCRIPT.read_text()).body if isinstance(n, ast.ClassDef))
        node = next(n for n in cls.body if isinstance(n, ast.Assign) and n.targets[0].id == "BAND_PANELS")
        self.assertEqual(tuple(ast.literal_eval(node.value)), tuple(bands.panel_names()))

    def test_it_defines_one_module_name_and_leaves_the_cats_scripts_names_alone(self):
        """The shared Jython engine: hide_cats_desk_windows.py's queued passes look up _state and _pass again."""
        tree = ast.parse(SCRIPT.read_text())
        names = {t.id for n in tree.body if isinstance(n, ast.Assign) for t in n.targets}
        names |= {n.name for n in tree.body if isinstance(n, (ast.FunctionDef, ast.ClassDef))}
        self.assertEqual(names, {"HartBandPanelHider"})

    def test_the_script_stays_ascii(self):
        SCRIPT.read_bytes().decode("ascii")
        self.assertFalse([l for l in SCRIPT.read_text().splitlines() if l.startswith("from __future__")])


if __name__ == "__main__":
    unittest.main()
