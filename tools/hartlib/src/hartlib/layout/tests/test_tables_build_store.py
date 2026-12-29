"""tables_build: Store order, round trip, panel, envelope: wiki/decisions/ADR-029-tables-xml-is-an-output.md"""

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
from hartlib.layout import paths  # noqa: E402
from hartlib.layout import (  # noqa: E402
    tables,
    tables_build as tb,
    tables_normal,
    tables_roundtrip,
    tables_sections as ts,
    tables_sml,
)
from tables_build_fixtures import STORE  # noqa: E402


class Discovered(unittest.TestCase):
    def setUp(self) -> None:
        self.tmp = Path(tempfile.mkdtemp())
        self.addCleanup(shutil.rmtree, self.tmp)

    def test_a_store_round_trips_through_the_file(self) -> None:
        store = tables.loads(STORE).root
        doc = tables_sml.discovered_from_store(store)
        path = self.tmp / "d.xml"
        self.assertTrue(tables_sml.write_discovered(doc, path))
        self.assertFalse(tables_sml.write_discovered(doc, path))  # unchanged bytes: not written again
        logics, props = tables_sml.read_discovered(path)
        self.assertEqual(["Mast 6LB"], [x.get("source") for x in logics])
        self.assertEqual(["Mast 6LB"], list(props))
        target = tables.loads(STORE).root
        for m in tables.masts(target):
            p = m.find("properties")
            if p is not None:
                m.remove(p)
        box = target.find("signalmastlogics")
        box.remove(box.find("signalmastlogic"))
        tables_sml.merge_discovered(target, logics, props)
        mast = tables.masts(target)[0]
        self.assertEqual(["systemName", "userName", "properties", "unlit"], [c.tag for c in tables.elements(mast)])
        self.assertEqual(["logicDelay", "signalmastlogic"], [c.tag for c in tables.elements(box)])

    def test_a_store_without_logic_stops(self) -> None:
        root = tables.loads(STORE).root
        box = root.find("signalmastlogics")
        box.remove(box.find("signalmastlogic"))
        with self.assertRaisesRegex(tb.TablesBuildError, "no Signal Mast Logic"):
            tables_sml.discovered_from_store(root)

    def test_logic_naming_a_mast_the_tables_lack_stops(self) -> None:
        logics, props = tables_sml.read_discovered_root(tables_sml.discovered_from_store(tables.loads(STORE).root), "x")
        target = tables.loads(STORE).root
        box = target.find("signalmastlogics")
        box.remove(box.find("signalmastlogic"))
        sm = target.find("signalmasts")
        sm.remove(sm.find("virtualsignalmast"))
        with self.assertRaisesRegex(tb.TablesBuildError, "names masts the tables do not hold \\(Mast 4LA\\)"):
            tables_sml.merge_discovered(target, logics, props)

    def test_a_bad_discovered_file_stops(self) -> None:
        for body, why in (
            ("<other />", "not <discovered-sml>"),
            ("<discovered-sml><signalmastlogic /></discovered-sml>", "source ''"),
            ("<discovered-sml><x /></discovered-sml>", "neither signalmastlogic"),
            ("<discovered-sml><mastproperties mast='M' /></discovered-sml>", "exactly one"),
        ):
            with self.subTest(why=why), self.assertRaisesRegex(tb.TablesBuildError, why):
                tables_sml.read_discovered_root(ET.fromstring(body), "d.xml")
        with self.assertRaisesRegex(tb.TablesBuildError, "cannot read it"):
            tables_sml.read_discovered(self.tmp / "none.xml")

    def test_the_committed_file_names_only_masts_of_the_tables(self) -> None:
        logics, props = tables_sml.read_discovered()
        masts = {tables.user_name(m) for m in tables.masts(tables.read(paths.REPO_TABLES_XML))}
        named = {x.get("source") for x in logics} | {
            d.get("destination") for x in logics for d in x.findall("destinationMast")
        }
        self.assertEqual(set(), (named | set(props)) - masts)


SORTABLE = b"""<?xml version="1.0" encoding="UTF-8"?>
<layout-config>
  <sensors class="x">
    <defaultInitialState>unknown</defaultInitialState>
    <sensor><systemName>ISCLOCKRUNNING</systemName></sensor>
    <sensor><systemName>IS:SML_MODE</systemName></sensor>
    <sensor><systemName>IS:HART:C3:B:101</systemName></sensor>
  </sensors>
  <blocks class="y">
    <defaultspeed>Normal</defaultspeed>
    <block systemName="IB:AUTO:0001"><systemName>IB:AUTO:0001</systemName></block>
    <block systemName="IB24"><systemName>IB24</systemName></block>
    <block systemName="IB:AUTO:0001" length="1.0"><systemName>IB:AUTO:0001</systemName><permissive>no</permissive></block>
    <block systemName="IB24" length="2.0"><systemName>IB24</systemName><permissive>no</permissive>
      <path block="IB:AUTO:0001" /></block>
  </blocks>
  <LogixNGs>
    <Thread><id>0</id></Thread>
    <LogixNG><systemName>IQ:AUTO:0001</systemName></LogixNG>
    <LogixNG><systemName>IQ$HART:C3:X</systemName></LogixNG>
    <InitializationTable />
  </LogixNGs>
</layout-config>
"""


class StoreOrder(unittest.TestCase):
    def test_beans_take_jmri_order_and_settings_stay(self) -> None:
        root = tables.loads(SORTABLE).root
        ts.jmri_sort(root)
        internal = root.find("sensors")
        self.assertEqual(
            ["defaultInitialState", "IS:HART:C3:B:101", "IS:SML_MODE", "ISCLOCKRUNNING"],
            [tables.system_name(e) or e.tag for e in tables.elements(internal)],
        )
        blocks = [(tables.system_name(e), bool(e.get("length"))) for e in root.find("blocks").findall("block")]
        self.assertEqual([("IB24", False), ("IB:AUTO:0001", False), ("IB24", True), ("IB:AUTO:0001", True)], blocks)
        self.assertEqual(
            ["Thread", "IQ$HART:C3:X", "IQ:AUTO:0001", "InitializationTable"],
            [tables.system_name(e) or e.tag for e in tables.elements(root.find("LogixNGs"))],
        )

    def test_the_generated_file_is_in_store_order(self) -> None:
        doc = tables.loads(paths.REPO_TABLES_XML.read_bytes())
        ts.jmri_sort(doc.root)
        tb.finish(doc.root)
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
        tb.finish(root)
        return doc.tobytes()

    def test_a_store_of_the_generated_file_normalises_to_its_bytes(self) -> None:
        generated = paths.REPO_TABLES_XML.read_bytes()
        self.assertEqual([], tables_roundtrip.roundtrip_differences(self.store_of(generated), generated))

    def test_a_changed_store_is_shown(self) -> None:
        generated = paths.REPO_TABLES_XML.read_bytes()
        store = self.store_of(generated).replace(b"<userName>Clock running</userName>", b"<userName>Clock</userName>")
        diff = tables_roundtrip.roundtrip_differences(store, generated)
        self.assertIn("-      <userName>Clock running</userName>", diff)
        self.assertIn("+      <userName>Clock</userName>", diff)

    def test_the_report_fails_a_staging_block_with_no_derived_path(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            store, counts = Path(tmp) / "store.xml", Path(tmp) / "paths.tsv"
            store.write_bytes(self.store_of(paths.REPO_TABLES_XML.read_bytes()))
            counts.write_text("IB1\tOS Switch 13\t3\nIB3\tTrack Scale\t0\n", encoding="utf-8")
            ok, lines = tables_roundtrip.roundtrip_report(store, counts, paths.REPO_TABLES_XML)
            self.assertFalse(ok)
            self.assertTrue(
                any(
                    line.startswith("FAIL: lower level blocks with no derived path: ") and "IB3" in line
                    for line in lines
                ),
                lines,
            )
            self.assertTrue(
                any(line.startswith("ok: the Store and the generated tables.xml are the same bytes") for line in lines),
                lines,
            )
            self.assertEqual("FAIL: the PanelPro round trip does not give the generated tables.xml back", lines[-1])
            counts.write_text("IB1 broken\n", encoding="utf-8")
            with self.assertRaisesRegex(tb.TablesBuildError, "line 1 is not"):
                tables_roundtrip.roundtrip_report(store, counts, paths.REPO_TABLES_XML)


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
        return tables_roundtrip.roundtrip_differences(store.encode(), PANEL.encode())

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
        self.assertEqual((tables_normal.PROLOG, tables_normal.EPILOG), (doc.prolog, doc.epilog))
        self.assertEqual([], tables_normal.envelope_items(doc.root))


if __name__ == "__main__":
    unittest.main()
