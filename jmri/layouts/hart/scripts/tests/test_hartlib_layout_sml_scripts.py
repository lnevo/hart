"""The CPython scripts moved onto hartlib: each finds this checkout's files through hartlib.layout.paths."""

from __future__ import annotations

import importlib.util
import sys
import unittest
from pathlib import Path

sys.path[:0] = [
    str(p / "tools/hartlib/src") for p in Path(__file__).resolve().parents if (p / "tools/hartlib/src").is_dir()
][:1] or sys.exit(f"no tools/hartlib/src above {__file__}")
import hartlib.root  # noqa: E402

SCRIPTS = hartlib.root.REPO_ROOT / "jmri/layouts/hart/scripts"
REPO = hartlib.root.REPO_ROOT
TABLES = REPO / "jmri/layouts/hart/output/tables.xml"
from hartlib.layout import devices  # noqa: E402


def load(name: str):
    spec = importlib.util.spec_from_file_location(name, SCRIPTS / f"{name}.py")
    mod = importlib.util.module_from_spec(spec)
    assert spec.loader is not None
    sys.modules[name] = mod  # dataclasses look their module up here
    spec.loader.exec_module(mod)
    return mod


class PathsTest(unittest.TestCase):
    def test_the_master_is_this_checkouts(self):
        self.assertTrue(devices.MASTER.is_relative_to(REPO))

    def test_every_moved_script_points_at_this_checkout(self):
        for name, attrs in {
            "disable_digicon_sml_in_tables": {
                "ROOT": REPO,
                "NEW_TABLES": TABLES,
                "WIRING": REPO / "jmri/layouts/hart/data/wiring.csv",
            },
            "check_bean_comments": {
                "ROOT": REPO,
                "TABLES": TABLES,
                "DEVICES": REPO / "jmri/layouts/hart/data" / devices.MASTER_FILE,
            },
            "layout_facts": {"DATA": REPO / "jmri/layouts/hart/data"},
        }.items():
            mod = load(name)
            for attr, want in attrs.items():
                with self.subTest(script=name, attr=attr):
                    self.assertEqual(want, getattr(mod, attr))


if __name__ == "__main__":
    unittest.main()
