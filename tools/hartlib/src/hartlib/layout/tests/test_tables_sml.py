"""hartlib.layout.tables_sml: the discovered file written and read back, and the Digicon boot rule on a small Store."""

from __future__ import annotations

import shutil
import sys
import tempfile
import unittest
import xml.etree.ElementTree as ET
from pathlib import Path

sys.path[:0] = [
    str(p / "tools/hartlib/src") for p in Path(__file__).resolve().parents if (p / "tools/hartlib/src").is_dir()
][:1] or sys.exit(f"no tools/hartlib/src above {__file__}")
from hartlib.layout import tables_sml as sml  # noqa: E402
from hartlib.layout.tables_sections import TablesBuildError  # noqa: E402
from schematic import jmri_sml  # noqa: E402
from xml_need import need  # noqa: E402

STORE = """<layout-config>
  <signalmasts>
    <signalmast class="x"><systemName>IF$shsm:basic:one-searchlight(IH432)</systemName><userName>Mast 6LB</userName>
      <properties><property><key>intermediateSignal</key></property></properties><unlit allowed="no" /></signalmast>
    <virtualsignalmast class="y"><systemName>IF$vsm:basic:one-low($1001)</systemName><userName>Mast 4LA</userName>
      <unlit allowed="yes" /></virtualsignalmast>
  </signalmasts>
  <signalmastlogics><logicDelay>500</logicDelay>
    <signalmastlogic source="Mast 6LB"><destinationMast destination="Mast 4LA"><enabled>yes</enabled>
      </destinationMast></signalmastlogic>
  </signalmastlogics>
</layout-config>"""


class Discovered(unittest.TestCase):
    def setUp(self) -> None:
        self.tmp = Path(tempfile.mkdtemp())
        self.addCleanup(shutil.rmtree, self.tmp)

    def test_written_and_read_back(self) -> None:
        path = self.tmp / "discovered.xml"
        self.assertTrue(sml.write_discovered(jmri_sml.discovered_from_store(ET.fromstring(STORE)), path))
        logics, props = sml.read_discovered(path)
        self.assertEqual((["Mast 6LB"], ["Mast 6LB"]), ([x.get("source") for x in logics], list(props)))

    def test_an_unwritable_document_is_not_written(self) -> None:
        with self.assertRaisesRegex(TablesBuildError, "not <discovered-sml>"):
            sml.write_discovered(ET.Element("other"), self.tmp / "d.xml")
        self.assertFalse((self.tmp / "d.xml").exists())


class Digicon(unittest.TestCase):
    def test_destinations_are_disabled_once(self) -> None:
        root = ET.fromstring(STORE)
        self.assertEqual([("Mast 6LB", "Mast 4LA")], sml.enabled_digicon(root, {"Mast 6LB"}))
        self.assertEqual((1, 0), sml.disable_digicon(root, {"Mast 6LB"}))
        self.assertEqual((0, 1), sml.disable_digicon(root, {"Mast 6LB"}))
        self.assertEqual([], sml.enabled_digicon(root, {"Mast 6LB"}))
        self.assertEqual((0, 0), sml.disable_digicon(root, {"Mast 4LA"}))  # no logic of its own

    def test_a_destination_without_enabled_stops(self) -> None:
        root = ET.fromstring(STORE)
        dest = need(root, "signalmastlogics/signalmastlogic/destinationMast")
        dest.remove(need(dest, "enabled"))
        with self.assertRaisesRegex(TablesBuildError, "Mast 6LB -> Mast 4LA has no <enabled>"):
            sml.disable_digicon(root, {"Mast 6LB"})


if __name__ == "__main__":
    unittest.main()
