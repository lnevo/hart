import sys
import unittest
from pathlib import Path

sys.path[:0] = [
    str(p / "tools/hartlib/src") for p in Path(__file__).resolve().parents if (p / "tools/hartlib/src").is_dir()
][:1] or sys.exit(f"no tools/hartlib/src above {__file__}")
import hartlib.root  # noqa: E402

hartlib.root.use("jmri/build/schematic")
import layout_facts_base as base  # noqa: E402
from hartlib.layout import paths  # noqa: E402


class LayoutFactsBaseTest(unittest.TestCase):
    def test_trace_and_facts_come_from_their_folders(self) -> None:
        self.assertEqual(Path(base.trace.__file__).resolve().parent, paths.CATS_DIR / "scripts")
        self.assertEqual(Path(base.facts.__file__).resolve().parent, paths.LAYOUT_SCRIPTS)

    def test_cats_scripts_is_on_the_path_once(self) -> None:
        self.assertEqual(sys.path.count(str(paths.CATS_DIR / "scripts")), 1)


if __name__ == "__main__":
    unittest.main()
