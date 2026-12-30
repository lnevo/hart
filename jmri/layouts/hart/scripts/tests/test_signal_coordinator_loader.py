"""signal_coordinator.py's sibling modules load from preference:jython through jython_siblings.py, run against
jmri_fake: JMRI runs the script with no __file__ and that folder off sys.path."""

from __future__ import annotations

import re
import sys
import tempfile
import unittest
from pathlib import Path

sys.path[:0] = [
    str(p / "tools/hartlib/src") for p in Path(__file__).resolve().parents if (p / "tools/hartlib/src").is_dir()
][:1] or sys.exit(f"no tools/hartlib/src above {__file__}")
import hartlib.root  # noqa: E402

hartlib.root.use("jmri/layouts/hart/scripts/tests")
import jmri_fake as jf  # noqa: E402

from hartlib.layout import coordinator  # noqa: E402

SIBLINGS = coordinator.sibling_modules()


class Loader(unittest.TestCase):
    def setUp(self) -> None:
        import __main__

        saved = getattr(__main__, "digicon_sml_controller", None)

        def restore():
            if saved is not None:
                __main__.digicon_sml_controller = saved
            elif hasattr(__main__, "digicon_sml_controller"):
                del __main__.digicon_sml_controller

        self.addCleanup(restore)
        holder = tempfile.TemporaryDirectory()
        self.addCleanup(holder.cleanup)
        self.folder = Path(holder.name) / "jython"
        self.script = jf.stage_jython(coordinator.SCRIPT, self.folder)
        self.layout = jf.Layout(mqtt=False)
        self.layout.jython_dir = self.folder

    def load(self) -> jf.ScriptGlobals:
        return jf.load_script(self.script, self.layout)

    def test_siblings_load_from_the_jython_folder(self) -> None:
        env = self.load()
        self.assertEqual(env["SIBLING_MODULES"], SIBLINGS)
        for name in SIBLINGS:
            self.assertEqual(Path(sys.modules[name].__file__).resolve().parent, self.folder.resolve(), name)
        self.assertNotIn(str(self.folder), sys.path)  # load_script takes the script's entry out again
        self.assertEqual(env["DigiconMqttSml"].__mro__[1].__name__, "SmlBeans")

    def test_every_sibling_is_ascii_or_declares_its_encoding(self) -> None:
        # JMRI runs the script from a string, but imports the modules: Jython 2.7 applies PEP 263 to them and
        # refuses a non-ASCII byte in a file with no coding line (seen in PanelPro 2026-11-22).
        coding = re.compile(rb"^[ \t\f]*#.*?coding[:=][ \t]*[-\w.]+")
        for path in coordinator.files()[1:]:
            data = path.read_bytes()
            declared = any(coding.match(line) for line in data.splitlines()[:2])
            self.assertTrue(data.isascii() or declared, f"{path.name} has non-ASCII bytes and no coding line")

    def test_no_sibling_calls_await(self) -> None:
        # jmri_fake renames Jython's .await( only in the script it loads; a module with it fails to import here.
        for path in coordinator.files()[1:]:
            self.assertNotIn(".await(", path.read_text(encoding="utf-8"), path.name)


if __name__ == "__main__":
    unittest.main()
