"""hartlib.layout.tables_build: the template and the master's beans by level and by assignment for the generated tables.xml
(ADR-029), on small fixtures and on the committed sources."""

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
from hartlib.layout import devices as D, level_devices  # noqa: E402
from hartlib.layout import jmri_bean  # noqa: E402
from hartlib.layout import tables, tables_build as tb, tables_sections as ts  # noqa: E402
from schematic import jmri_xml  # noqa: E402
from tables_build_fixtures import LENGTHS, blank, rows  # noqa: E402


class Template(unittest.TestCase):
    def setUp(self) -> None:
        self.tmp = Path(tempfile.mkdtemp())
        self.addCleanup(shutil.rmtree, self.tmp)

    def copy(self, edit=None) -> Path:
        doc = tables.load(tb.TEMPLATE)
        if edit:
            edit(doc.root)
        p = self.tmp / "t.xml"
        p.write_bytes(doc.tobytes())
        return p

    def test_the_committed_template_reads(self) -> None:
        doc = tb.read_template()
        got = [jmri_xml.section_key(s) for s in tables.elements(doc.root)]
        # the known sections in order; a split may keep an extra one the owner made (a Route table, audio)
        self.assertEqual([k for k in got if k in ts.SECTIONS], list(ts.SECTIONS))
        held = jmri_xml.bean_names(doc.root)
        self.assertIn("ISCLOCKRUNNING", held)
        self.assertIn("IQ:AUTO:0001", held)

    def test_the_template_holds_no_bean_of_the_master(self) -> None:
        master = {n for r in D.load() for n in (r.user_name, r.jmri_name, r.system_name) if n}
        self.assertEqual(set(), jmri_xml.bean_names(tb.read_template().root) & master)

    def test_a_missing_section_stops_naming_it(self) -> None:
        p = self.copy(lambda root: root.remove(root.find("memories")))
        with self.assertRaisesRegex(tb.TablesBuildError, "no <memories class=.*> section"):
            tb.read_template(p)

    def test_sections_out_of_order_stop(self) -> None:
        def swap(root):
            m = root.find("memories")
            root.remove(m)
            root.append(m)

        with self.assertRaisesRegex(tb.TablesBuildError, "not exactly"):
            tb.read_template(self.copy(swap))

    def test_what_a_store_writes_stops(self) -> None:
        for edit, what in (
            (lambda r: r.find("timebase").set("time", "Mon"), "timebase@time"),
            (lambda r: r.find("memories")[0].set("value", "1"), "memory@value"),
            (lambda r: ET.SubElement(r, "filehistory"), "filehistory"),
        ):
            with self.subTest(what=what), self.assertRaisesRegex(tb.TablesBuildError, what):
                tb.read_template(self.copy(edit))

    def test_a_panel_or_logic_in_the_template_stops(self) -> None:
        def add(root):
            ET.SubElement(root.find("signalmastlogics"), "signalmastlogic", source="Mast 1")

        with self.assertRaisesRegex(tb.TablesBuildError, "Signal Mast Logic or a panel"):
            tb.read_template(self.copy(add))

    def test_a_block_or_mast_in_the_template_stops(self) -> None:
        def add_block(root):
            el = ET.SubElement(root.find("blocks"), "block", systemName="IB99")
            ET.SubElement(el, "systemName").text = "IB99"

        with self.assertRaisesRegex(tb.TablesBuildError, "holds block IB99, but .* come from the device master"):
            tb.read_template(self.copy(add_block))

        def add_mast(root):
            el = ET.SubElement(root.find("signalmasts"), "virtualsignalmast")
            ET.SubElement(el, "systemName").text = "IF$vsm:basic:one-low($9)"

        with self.assertRaisesRegex(tb.TablesBuildError, "holds virtualsignalmast"):
            tb.read_template(self.copy(add_mast))

    def test_a_changed_envelope_stops(self) -> None:
        p = self.copy()
        p.write_bytes(
            p.read_bytes().replace(b'<?xml-stylesheet href="/xml/XSLT/panelfile-5-5-5.xsl"', b"<?xml-stylesheet")
        )
        with self.assertRaisesRegex(tb.TablesBuildError, "fixed envelope"):
            tb.read_template(p)

    def test_an_unreadable_template_names_the_file(self) -> None:
        with self.assertRaisesRegex(tb.TablesBuildError, "cannot read it"):
            tb.read_template(self.tmp / "none.xml")


class MasterBeans(unittest.TestCase):
    def test_each_kind_lands_in_its_section_with_its_comment(self) -> None:
        doc = tb.base(rows(), lengths=LENGTHS)
        root = doc.root
        sec = {jmri_xml.section_key(s): s for s in tables.elements(root)}
        self.assertEqual(["M2S401", "M2S470", "M2S471"], [tables.system_name(e) for e in sec[ts.MQTT_SENSORS]])
        mqtt = sec[ts.MQTT_TURNOUTS].find("turnout")
        self.assertEqual(("FB Switch 1 R", "FB Switch 1 N"), (mqtt.get("sensor1"), mqtt.get("sensor2")))
        self.assertEqual("Node: 4 Turnout: 0 | DCC: 100 | OU: 1 Ports: 1,2", mqtt.findtext("comment"))
        alias = sec[ts.LCC_TURNOUTS].find("turnout")
        self.assertEqual("Node: 4 Turnout: 0 | OU: 1 Ports: 1,2", alias.findtext("comment"))  # no DCC group
        heads = {tables.system_name(h): h.findtext("comment") for h in tables.signal_heads(root)}
        self.assertEqual(
            {
                "IH432": "Node: 4 Signal: 0 | OU: 2 Ports: 1,2,3",
                "IH:HART:C1:2L": "Brick | Switch 1 | internal, not wired",
            },
            heads,
        )
        self.assertEqual(["IH432", "IH:HART:C1:2L"], list(heads))  # JMRI order: digits before ':'
        masts = {tables.user_name(m): m for m in tables.masts(root)}
        self.assertEqual("virtualsignalmast", masts["Mast 4LA"].tag)
        self.assertEqual("yes", masts["Mast 4LA"].find("unlit").get("allowed"))
        self.assertEqual("no", masts["Mast 2L"].find("unlit").get("allowed"))
        full = tables.blocks(root)[0]
        # the plan length (9.2 in), not the measured one (22.6 in): JMRI takes plan_in on every level (step 5 part 2)
        self.assertEqual(("233.7", "0"), (full.get("length"), full.get("curve")))
        self.assertEqual(["systemName", "userName", "comment", "permissive", "occupancysensor"], [c.tag for c in full])
        self.assertEqual(1, len(tables.blocks(root, full=False)))
        lb = tables.layout_blocks(root)[0]
        self.assertEqual(
            ["systemName", "occupancysensor", "occupiedsense", "trackcolor", "occupiedcolor", "extracolor"],
            list(lb.attrib),
        )
        self.assertNotIn("Track 101-103", jmri_xml.bean_names(root))  # assignment none: no bean

    def test_the_template_settings_stay_first(self) -> None:
        root = tb.base(rows(), lengths=LENGTHS).root
        internal = [s for s in root.findall("sensors") if "Internal" in s.get("class")][0]
        self.assertEqual("defaultInitialState", next(tables.elements(internal)).tag)
        blocks = root.find("blocks")
        self.assertEqual("defaultspeed", next(tables.elements(blocks)).tag)

    def test_a_turnout_without_its_feedback_stops(self) -> None:
        bad = [r for r in rows() if r["user_name"] != "FB Switch 1 R"]
        with self.assertRaisesRegex(tb.TablesBuildError, "Switch 1.*no feedback bean fb:1:R"):
            tb.base(bad, lengths=LENGTHS)

    def test_a_block_with_no_length_or_layout_block_stops(self) -> None:
        with self.assertRaisesRegex(tb.TablesBuildError, "OS Switch 1.*no row in block_lengths.csv"):
            tb.base(rows(), lengths={})
        bad = [dict(r, layout_block="") if r["layer"] == "block" else r for r in rows()]
        with self.assertRaisesRegex(tb.TablesBuildError, "no layout_block"):
            tb.base(bad, lengths=LENGTHS)

    def test_a_block_with_two_detectors_stops(self) -> None:
        extra = blank(
            layer="occupancy",
            role="os",
            user_name="BS Switch 1b",
            assignment="field",
            system_name="M2S402",
            jmri_name="M2S402",
            wiring="Node: 4 Block: 3",
            blocks="OS Switch 1",
        )
        with self.assertRaisesRegex(tb.TablesBuildError, "detected by 2 occupancy rows"):
            tb.base(rows() + [extra], lengths=LENGTHS)

    def test_an_unknown_bean_stops(self) -> None:
        for row, why in (
            (
                blank(
                    layer="sensor",
                    role="panel_status",
                    user_name="Odd",
                    assignment="field",
                    system_name="XS1",
                    jmri_name="XS1",
                    jmri_comment="x",
                ),
                "no manager section",
            ),
            (
                blank(
                    layer="mast",
                    role="home",
                    user_name="Mast 9",
                    assignment="virtual",
                    system_name="IF$dsm:x",
                    jmri_name="IF$dsm:x",
                    jmri_comment="x",
                ),
                "neither a head mast",
            ),
            (
                blank(
                    layer="head",
                    role="head",
                    user_name="Head 9",
                    assignment="virtual",
                    system_name="IH:HART:C1:9",
                    jmri_name="IH:HART:C1:9",
                ),
                "neither wiring nor",
            ),
        ):
            with self.subTest(why=why), self.assertRaisesRegex(tb.TablesBuildError, why):
                tb.base(rows() + [row], lengths=LENGTHS)

    def test_a_duplicate_name_stops(self) -> None:
        twin = dict(rows()[2], user_name="FB Switch 1 X")  # the same system name M2S470 again
        with self.assertRaisesRegex(tb.TablesBuildError, "names given twice: sensor 'M2S470' x2"):
            tb.base(rows() + [twin], lengths=LENGTHS)

    def test_a_master_bean_the_template_holds_too_stops(self) -> None:
        clock = blank(
            layer="sensor",
            role="panel_status",
            user_name="Clock running",
            assignment="virtual",
            system_name="ISCLOCKRUNNING",
            jmri_name="ISCLOCKRUNNING",
            jmri_comment="x",
        )
        with self.assertRaisesRegex(tb.TablesBuildError, "holds beans the master gives too.*ISCLOCKRUNNING"):
            tb.base(rows() + [clock], lengths=LENGTHS)

    def test_a_level_less_device_lands_as_its_bean(self) -> None:
        """A device added in PanelPro (no level, its Store bean in jmri_bean) goes into tables.xml as it was."""
        store = ET.fromstring(
            '<turnout feedback="MONITORING" inverted="false"><systemName>MTT999</systemName>'
            "<userName>Test 999</userName></turnout>"
        )
        row = blank(
            level="",
            layer="turnout",
            user_name="Test 999",
            assignment="field",
            system_name="MTT999",
            jmri_name="MTT999",
        )
        row["jmri_bean"] = jmri_bean.bean_json([(ts.LCC_TURNOUTS, store)], row)
        root = tb.base(rows() + [row], lengths=LENGTHS).root
        got = next(el for el in root.iter("turnout") if tables.system_name(el) == "MTT999")
        self.assertEqual(
            ("MONITORING", "Test 999", None), (got.get("feedback"), tables.user_name(got), got.get("sensor1"))
        )

    def test_a_level_less_bean_a_level_row_makes_too_stops(self) -> None:
        store = ET.fromstring("<turnout><systemName>MTT100</systemName></turnout>")
        row = blank(
            level="", layer="turnout", user_name="Test", assignment="field", system_name="MTT100", jmri_name="MTT100"
        )
        row["jmri_bean"] = jmri_bean.bean_json([(ts.LCC_TURNOUTS, store)], row)
        with self.assertRaisesRegex(tb.TablesBuildError, "a level row makes too \\(MTT100\\)"):
            tb.base(rows() + [row], lengths=LENGTHS)

    def test_a_bad_master_row_stops_before_any_bean(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            p = Path(tmp) / "devices.csv"
            p.write_text(D.master_text([dict(rows()[0], role="nonsense")]), encoding="utf-8")
            with self.assertRaisesRegex(D.DevicesError, "role 'nonsense'"):
                tb.base([r.cells() for r in D.load(p)], lengths=LENGTHS)

    def test_the_committed_master_reads_into_a_base(self) -> None:
        """Every level's blocks (naming-layers step 11): the lower level's 45 and its 14 parts, and the main
        level's 65; and the startup LogixNG of the main and upper virtual detectors and turnouts."""
        root = tb.base().root
        self.assertEqual(59 + 65, len(tables.blocks(root)))
        self.assertIsNone(root.find("LayoutEditor"))
        self.assertEqual([], tables.mast_logics(root))
        self.assertEqual(57, len(level_devices.clear_sensors(root)))
        self.assertEqual(23, len(level_devices.turnout_states(root)))


class MasterBeansByAssignment(unittest.TestCase):
    """What master_beans makes of a row by its assignment (field is MasterBeans' fixture), pinned before the builder
    merge sends every level through it (ADR-033 step 1)."""

    def section(self, root: ET.Element, key: tuple) -> list[str]:
        return [
            tables.system_name(e)
            for e in tables.elements({jmri_xml.section_key(s): s for s in tables.elements(root)}[key])
        ]

    def test_a_spare_detector_is_a_sensor_no_block_takes(self) -> None:
        spare = blank(
            layer="occupancy",
            role="spare",
            user_name="unused Block 2-2",
            assignment="spare",
            system_name="M2S201",
            jmri_name="M2S201",
            wiring="Node: 2 Block: 2",
        )
        root = tb.base(rows() + [spare], lengths=LENGTHS).root
        self.assertIn("M2S201", self.section(root, ts.MQTT_SENSORS))
        self.assertEqual({"BS Switch 1"}, {b.findtext("occupancysensor") for b in tables.blocks(root)})

    def test_a_virtual_part_with_a_jmri_block_takes_its_blocks_sensor(self) -> None:
        part = blank(
            layer="block",
            role="part",
            user_name="Track 1-3 at 1",
            assignment="virtual",
            jmri_name="IB:AUTO:0052",
            layout_block="ILB52",
            part_of="OS Switch 1",
            jmri_comment="Part of OS Switch 1",
        )
        lengths = dict(LENGTHS, **{"Track 1-3 at 1": 3.0})
        root = tb.base(rows() + [part], lengths=lengths).root
        full = next(b for b in tables.blocks(root) if tables.system_name(b) == "IB:AUTO:0052")
        self.assertEqual(("76.2", "BS Switch 1"), (full.get("length"), full.findtext("occupancysensor")))
        lb = next(b for b in tables.layout_blocks(root) if tables.system_name(b) == "ILB52")
        self.assertEqual(("Track 1-3 at 1", "BS Switch 1"), (tables.user_name(lb), lb.get("occupancysensor")))

    def test_a_row_with_assignment_none_gives_no_bean(self) -> None:
        part = blank(layer="block", role="part", user_name="Track 1-3 at 3", assignment="none", part_of="OS Switch 1")
        root = tb.base(rows() + [part], lengths=LENGTHS).root
        self.assertNotIn("Track 1-3 at 3", jmri_xml.bean_names(root))

    def test_a_virtual_panel_lamp_is_an_internal_sensor(self) -> None:
        lamp = blank(
            layer="sensor",
            role="panel_status",
            user_name="Test Lamp",
            assignment="virtual",
            system_name="IS:TEST_LAMP",
            jmri_name="IS:TEST_LAMP",
            jmri_comment="Test lamp; ACTIVE=on",
        )
        root = tb.base(rows() + [lamp], lengths=LENGTHS).root
        self.assertIn("IS:TEST_LAMP", self.section(root, jmri_xml.INTERNAL_SENSORS))
        self.assertNotIn("IS:TEST_LAMP", self.section(root, ts.MQTT_SENSORS))

    def test_a_main_or_upper_row_gives_its_bean_in_the_base(self) -> None:
        """Every level's rows give beans (naming-layers step 11: GENERATED_LEVELS went), a virtual one on its
        jmri_name with its row's bean_comment."""
        level = [
            blank(
                level="2",
                layer="turnout",
                role="turnout",
                id="switch:101",
                user_name="Switch 101",
                assignment="virtual",
                system_name="M2T3408",
                jmri_name="IT:HART:C3:101",
                bean_comment="t",
            ),
            blank(
                level="2",
                layer="occupancy",
                role="track",
                user_name="BS 101-103",
                assignment="virtual",
                jmri_name="IS:HART:C3:B:101-103",
                blocks="Track 101-103",
                bean_comment="s",
            ),
            blank(
                level="3",
                layer="mast",
                role="home",
                user_name="Mast 201R",
                assignment="virtual",
                jmri_name="IF$shsm:basic:one-searchlight(IH:HART:C3:201R)",
                bean_comment="m",
            ),
            blank(
                level="3",
                layer="head",
                role="head",
                user_name="Head 201R",
                assignment="virtual",
                jmri_name="IH:HART:C3:201R",
                bean_comment="h",
            ),
        ]
        root = tb.base(rows() + level, lengths=LENGTHS).root
        self.assertLessEqual({n for r in level for n in (r["user_name"], r["jmri_name"])}, jmri_xml.bean_names(root))
        self.assertNotIn("M2T3408", jmri_xml.bean_names(root))  # a virtual turnout's planned name is a draft
        self.assertEqual(
            "t", next(t.findtext("comment") for t in tables.turnouts(root) if tables.user_name(t) == "Switch 101")
        )


if __name__ == "__main__":
    unittest.main()
