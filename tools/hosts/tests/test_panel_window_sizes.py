"""panel_window_sizes.py: a profile's saved panel windows take tables.xml's size; position, zoom, other windows and
the rest of the file stay as JMRI wrote them. hartlib.control.jmri_profile's own tests cover the edit."""

import contextlib
import io
import sys
import tempfile
import unittest
import unittest.mock
from pathlib import Path

sys.path[:0] = [
    str(p / "tools/hartlib/src") for p in Path(__file__).resolve().parents if (p / "tools/hartlib/src").is_dir()
][:1] or sys.exit(f"no tools/hartlib/src above {__file__}")
from hartlib import root  # noqa: E402

with unittest.mock.patch.object(sys, "path", list(sys.path)):
    root.use("tools/hosts")
    import panel_window_sizes as pws

TABLES = """<?xml version="1.0" encoding="UTF-8"?>
<layout-config>
  <LayoutEditor class="x" name="HART Railroad" windowwidth="1920" windowheight="1032" panelheight="1272"/>
  <LayoutEditor class="x" name="Main Level" windowwidth="1920" windowheight="385" panelheight="325"/>
  <LayoutEditor class="x" name="New Level" windowwidth="1920" windowheight="400" panelheight="340"/>
</layout-config>
"""
UI = """<?xml version="1.0" encoding="UTF-8"?>
<auxiliary-configuration>
    <windowDetails xmlns="http://jmri.org/xml/schema/auxiliary-configuration/window-details-4-3-5.xsd">
        <window xmlns="" class="jmri.jmrit.display.layoutEditor.LayoutEditor:Main Level" height="408.0" locX="-69.0" locY="406.0" width="1920.0">
            <properties><property><key>zoom</key><value class="java.lang.Double">0.79</value></property></properties>
        </window>
        <window xmlns="" class="jmri.jmrit.withrottle.UserInterface" height="250.0" locX="25.0" locY="26.0" width="400.0"/>
        <window xmlns="" class="jmri.jmrit.display.layoutEditor.LayoutEditor:HART Railroad" height="1018.0" locX="0.0" locY="26.0" width="1920.0"/>
    </windowDetails>
</auxiliary-configuration>
"""


class PanelWindowSizes(unittest.TestCase):
    def files(self, ui=UI):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        t, u = Path(tmp.name) / "tables.xml", Path(tmp.name) / "user-interface.xml"
        t.write_text(TABLES)
        u.write_text(ui)
        return t, u

    def run_main(self, *argv):
        out, err = io.StringIO(), io.StringIO()
        with contextlib.redirect_stdout(out), contextlib.redirect_stderr(err):
            code = pws.main(list(argv))
        self.err = err.getvalue()
        return code, out.getvalue().splitlines()

    def test_check_changes_nothing_and_says_whether_sizes_differ(self):
        t, u = self.files()
        self.assertEqual(self.run_main(str(u), "--tables", str(t), "--check")[0], 1)
        self.assertEqual(u.read_text(), UI)
        self.run_main(str(u), "--tables", str(t))
        code, lines = self.run_main(str(u), "--tables", str(t), "--check")
        self.assertEqual(code, 0)
        self.assertIn("every saved panel window already has the tables' size", lines)

    def test_a_file_that_is_not_a_user_interface_file_exits_2(self):
        t, u = self.files(ui="<other/>")
        self.assertEqual(self.run_main(str(u), "--tables", str(t))[0], 2)
        self.assertIn("panel_window_sizes:", self.err)
        self.assertIn("no <windowDetails>", self.err)
        self.assertEqual(u.read_text(), "<other/>")


if __name__ == "__main__":
    unittest.main()
