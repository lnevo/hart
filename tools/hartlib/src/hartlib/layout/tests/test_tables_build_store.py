"""tables_build: Store order, round trip, panel, envelope: wiki/decisions/ADR-029-tables-xml-is-an-output.md"""

from __future__ import annotations

import difflib
import shutil
import sys
import tempfile
import unittest
import xml.etree.ElementTree as ET
from pathlib import Path

sys.path[:0] = [
    str(p / "tools/hartlib/src") for p in Path(__file__).resolve().parents if (p / "tools/hartlib/src").is_dir()
][:1] or sys.exit(f"no tools/hartlib/src above {__file__}")
from hartlib.layout import paths  # noqa: E402
from hartlib.layout import (  # noqa: E402
    tables,
    tables_build as tb,
    tables_normal,
    tables_sml,
)
from schematic import jmri_xml  # noqa: E402
from tables_build_fixtures import STORE  # noqa: E402


def differences(store: bytes, generated: bytes) -> list[str]:
    """[] when a Store and the generated tables are the same bytes once both are normalised; else a unified diff."""
    sides = []
    for data in (generated, store):
        doc = tables.loads(data)
        tables_normal.normalise_store(doc.root)
        sides.append(doc.tobytes().decode("utf-8").splitlines())
    return list(difflib.unified_diff(*sides, lineterm="", n=1))


class Discovered(unittest.TestCase):
    def setUp(self) -> None:
        self.tmp = Path(tempfile.mkdtemp())
        self.addCleanup(shutil.rmtree, self.tmp)

    def test_a_discovered_file_that_is_missing_or_of_another_form_stops(self) -> None:
        with self.assertRaisesRegex(tb.TablesBuildError, "cannot read it"):
            tables_sml.read_discovered(self.tmp / "none.xml")
        other = self.tmp / "other.xml"
        other.write_text("<other />")
        with self.assertRaisesRegex(tb.TablesBuildError, "other.xml: the root is <other>"):
            tables_sml.read_discovered(other)

    def test_the_committed_file_names_only_masts_of_the_tables(self) -> None:
        logics, props = tables_sml.read_discovered()
        masts = {tables.user_name(m) for m in tables.masts(tables.read(paths.REPO_TABLES_XML))}
        named = {x.get("source") for x in logics} | {
            d.get("destination") for x in logics for d in x.findall("destinationMast")
        }
        self.assertEqual(set(), (named | set(props)) - masts)


class StoreOrder(unittest.TestCase):
    def test_the_generated_file_is_in_store_order(self) -> None:
        doc = tables.loads(paths.REPO_TABLES_XML.read_bytes())
        jmri_xml.jmri_sort(doc.root)
        jmri_xml.finish(doc.root)
        self.assertEqual(paths.REPO_TABLES_XML.read_bytes(), doc.tobytes())


class RoundTrip(unittest.TestCase):
    def store_of(self, data: bytes) -> bytes:
        """A Store as JMRI writes one: the file history and the "Written by" comment added, a clock time, the
        derived block paths on every full block pass."""
        doc = tables.loads(data)
        root = doc.root
        root.find("timebase").set("time", "Fri Nov 20 17:36:00 EST 2026")
        for b in tables.blocks(root):
            ET.SubElement(b, "path", block="IB1")
        ET.SubElement(root, "filehistory")
        root.append(ET.Comment("Written by JMRI version 5.16"))
        jmri_xml.finish(root)
        return doc.tobytes()

    def test_a_store_of_the_generated_file_normalises_to_its_bytes(self) -> None:
        generated = paths.REPO_TABLES_XML.read_bytes()
        self.assertEqual([], differences(self.store_of(generated), generated))

    def test_a_changed_store_is_shown(self) -> None:
        generated = paths.REPO_TABLES_XML.read_bytes()
        store = self.store_of(generated).replace(b"<userName>Clock running</userName>", b"<userName>Clock</userName>")
        diff = differences(store, generated)
        self.assertIn("-      <userName>Clock running</userName>", diff)
        self.assertIn("+      <userName>Clock</userName>", diff)


PANEL = (
    '<layout-config>\n  <LayoutEditor class="LE" name="HART Railroad" x="0" y="0" sliders="no" windowwidth="1900" '
    'windowheight="1140" panelwidth="2509">\n'
    '    <layoutturnout ident="TOL15" type="LH_TURNOUT" ver="1" xcen="1018.6" ycen="282.0" xa="1011.3" ya="272.5" '
    'xb="1026.0" yb="291.5" xc="1030.6" yc="282.0" xd="1011.3" yd="272.5" />\n'
    '    <tracksegment ident="TG63" angle="90" />\n'
    '    <positionablepoint ident="AGE1" x="1761.2" y="195.0" />\n'
    '    <BlockContentsIcon blockcontents="OS Switch 1" editable="true" x="10" y="20" />\n'
    '    <positionablelabel text="SW-1" x="389" y="159" />\n'
    "  </LayoutEditor>\n</layout-config>\n"
)


class PanelRewrites(unittest.TestCase):
    """normalise_panel: each rewrite a PanelPro Store makes to the panel compares equal, and nothing more does."""

    def same(self, store: str) -> list[str]:
        return differences(store.encode(), PANEL.encode())

    def test_window_state(self) -> None:
        self.assertEqual(
            [],
            self.same(
                PANEL.replace(
                    'x="0" y="0" sliders="no" windowwidth="1900" windowheight="1140"',
                    'x="270" y="147" sliders="yes" windowwidth="1600" windowheight="900"',
                )
            ),
        )
        self.assertNotEqual([], self.same(PANEL.replace('panelwidth="2509"', 'panelwidth="2600"')))

    def test_attribute_order(self) -> None:
        self.assertEqual(
            [],
            self.same(
                PANEL.replace('class="LE" name="HART Railroad"', 'name="HART Railroad" class="LE"').replace(
                    'ident="TG63" angle="90"', 'angle="90" ident="TG63"'
                )
            ),
        )

    def test_element_order(self) -> None:
        moved = PANEL.replace('    <positionablelabel text="SW-1" x="389" y="159" />\n', "").replace(
            "    <layoutturnout", '    <positionablelabel text="SW-1" x="389" y="159" />\n    <layoutturnout'
        )
        self.assertEqual([], self.same(moved))

    def test_numbers_at_float32(self) -> None:
        self.assertEqual(
            [], self.same(PANEL.replace('x="1761.2"', 'x="1761.199951171875"').replace('angle="90"', 'angle="90.0"'))
        )
        self.assertNotEqual([], self.same(PANEL.replace('x="1761.2"', 'x="1761.3"')))  # no wider tolerance

    def test_block_contents_editable(self) -> None:
        self.assertEqual([], self.same(PANEL.replace('editable="true"', 'editable="false"')))
        self.assertNotEqual([], self.same(PANEL.replace('blockcontents="OS Switch 1"', 'blockcontents="OS Switch 3"')))

    def test_derived_turnout_points(self) -> None:
        """JMRI computes a version 1 turnout's A and D from its centre and B (2 x 1018.6 - 1026.0, in doubles from
        floats), so a Store writes 1011.199951171875 where the file held 1011.3; a changed B still differs."""
        derived = PANEL.replace('xa="1011.3"', 'xa="1011.199951171875"').replace(
            'xd="1011.3"', 'xd="1011.199951171875"'
        )
        self.assertEqual([], self.same(derived))
        self.assertNotEqual([], self.same(PANEL.replace('xb="1026.0"', 'xb="1026.5"')))

    def test_a_label_change_still_differs(self) -> None:
        self.assertNotEqual([], self.same(PANEL.replace('text="SW-1"', 'text="SW-2"')))


class Envelope(unittest.TestCase):
    def test_strip_takes_out_what_a_store_writes(self) -> None:
        root = tables.loads(
            STORE.replace(
                b"<signalmasts>",
                b'<timebase time="x" /><memories><memory value="1">'
                b"<systemName>IM1</systemName></memory></memories><signalmasts>",
            )
        ).root
        self.assertEqual(
            ["filehistory", "the 'Written by' comment", "timebase@time", "memory@value"],
            tables_normal.envelope_items(root),
        )
        tables_normal.strip_envelope(root)
        self.assertEqual([], tables_normal.envelope_items(root))

    def test_the_generated_file_has_the_fixed_envelope(self) -> None:
        doc = tables.load(paths.REPO_TABLES_XML)
        self.assertEqual((jmri_xml.PROLOG, jmri_xml.EPILOG), (doc.prolog, doc.epilog))
        self.assertEqual([], tables_normal.envelope_items(doc.root))


if __name__ == "__main__":
    unittest.main()
