"""hartlib.layout.level_devices: the main and upper virtual names come from each device's own name alone."""

import sys
import unittest
from pathlib import Path

sys.path[:0] = [
    str(p / "tools/hartlib/src") for p in Path(__file__).resolve().parents if (p / "tools/hartlib/src").is_dir()
][:1] or sys.exit(f"no tools/hartlib/src above {__file__}")

from hartlib.layout import level_masts, level_devices as D  # noqa: E402
from hartlib.layout import tables  # noqa: E402


class NamesTest(unittest.TestCase):
    def test_block_sensors(self):
        self.assertEqual(
            [
                D.block_sensor(b)
                for b in ("Track 107-109", "Track 107 Loop 2", "OS Switch 225b", "Track 135-H1", "Track 101 Spur 1")
            ],
            [
                "IS:HART:C3:B:107-109",
                "IS:HART:C3:B:107_Loop_2",
                "IS:HART:C3:B:OS225b",
                "IS:HART:C3:B:135-H1",
                "IS:HART:C3:B:101_Spur_1",
            ],
        )
        self.assertEqual(
            [D.occupancy_user(b) for b in ("Track 107 Loop 2", "OS Switch 225b")], ["BS 107 Loop 2", "BS Switch 225b"]
        )
        for bad in ("Track 1/2", "Track ", "Yard"):
            with self.subTest(block=bad), self.assertRaises(ValueError):
                D.block_sensor(bad)
        self.assertTrue(D.is_block_sensor("IS:HART:C3:B:OS101"))
        self.assertFalse(D.is_block_sensor("IS:SML_MODE"))

    def test_mast_names(self):
        for ok in ("Mast 108R", "Mast 108LA", "Mast A83", "Mast B92"):
            self.assertTrue(D.MAST_USER.fullmatch(ok), ok)
        for bad in ("Mast 108X", "Mast 1O8L", "Mast C83", "Mast 108", "Head 108R"):
            self.assertIsNone(D.MAST_USER.fullmatch(bad), bad)

    def test_heads_and_clear_actions(self):
        self.assertEqual(D.head_name("Head 108R Top"), "IH:HART:C3:108R_Top")
        self.assertEqual(D.clear_action("IS:HART:C3:B:OS101"), "IQDA$HART:C3:B:OS101")
        with self.assertRaises(ValueError):
            D.clear_action("IS:SML_MODE")

    def test_the_naming_rule_holds_every_main_and_upper_name_and_no_other(self):
        """is_level_name: every name of a main or upper device in the released tables follows it (system and user
        names; a layout block by its user name, the block's, since JMRI may number one added in PanelPro anywhere; the
        sensors-clear LogixNG by its system names), and no other device's name does, staging's Mast 67 and 68
        included (2035 and 2036 before ADR-024)."""
        root = tables.read()
        level = {
            "IT:HART:C3:",
            "IS:HART:C3:B:",
            "IH:HART:C3:",
            "IB:C3:",
            "IQ$HART:C3:",
            "IQC$HART:C3:",
            "IQDA$HART:C3:",
        }
        beans = [
            el
            for sec in tables.elements(root)
            if sec.tag != "LayoutEditor"
            for el in tables.elements(sec)
            if tables.system_name(el)
        ]
        mine = [
            el
            for el in beans
            if tables.system_name(el).startswith(tuple(level))
            or "(IH:HART:C3:" in tables.system_name(el)
            or level_masts.is_level_virtual(tables.system_name(el))
        ]
        users = {tables.user_name(el) for el in mine} - {""}
        lbs = [lb for lb in tables.layout_blocks(root) if tables.user_name(lb) in users]
        self.assertEqual(
            len(lbs), 126
        )  # Track 227-241 two blocks (APB split); 121 and 125 one crossover each (2026-11-19); 131-H1 and 131-H2 went with the one-block helix (2026-11-20); six single crossovers two OS blocks each
        # a hidden main or upper virtual mast is known by its ordinal (level_masts.is_level_virtual), its user name by
        # the naming rule
        names = (
            {tables.system_name(el) for el in mine if not level_masts.is_level_virtual(tables.system_name(el))}
            | (users - {D.CLEAR_USER})
            | {tables.user_name(lb) for lb in lbs}
        )
        self.assertEqual(sorted(n for n in names if not D.is_level_name(n)), [])
        others = [el for el in beans if el not in mine and el not in lbs]
        self.assertGreater(len(others), 300)
        self.assertEqual(
            [n for el in others for n in (tables.system_name(el), tables.user_name(el)) if D.is_level_name(n)], []
        )
        self.assertFalse(
            D.is_level_name("Mast 2035")
            or D.is_level_name("Mast 67")
            or D.is_level_name("Switch 39")
            or D.is_level_name("")
        )
        self.assertTrue(D.is_level_name("Mast 140RA") and D.is_level_name("IB:C3:0999"))  # gone, by rule

    def test_clear_sensors_of_the_released_tables(self):
        root = tables.read()
        got = D.clear_sensors(root)
        self.assertEqual(
            sorted(got),
            sorted(tables.system_name(s) for s in tables.sensors(root) if D.is_block_sensor(tables.system_name(s))),
        )
        self.assertTrue(got)


class FieldDetected(unittest.TestCase):
    """field_detected: the main and upper blocks on a field sensor, for the PanelPro smoke test."""

    TABLES = """<layout-config>
  <sensors class="x">
    <sensor inverted="false"><systemName>IS:HART:C3:B:107-109</systemName><userName>BS 107-109</userName></sensor>
    <sensor inverted="false"><systemName>M2S3305</systemName><userName>BS 107 Loop 1</userName></sensor>
    <sensor inverted="false"><systemName>M2S100</systemName><userName>BS Switch 13</userName></sensor>
  </sensors>
  <blocks class="x">
    <block systemName="IB:C3:0041"><systemName>IB:C3:0041</systemName><userName>Track 107 Loop 1</userName>
      <occupancysensor>BS 107 Loop 1</occupancysensor></block>
    <block systemName="IB:C3:0042"><systemName>IB:C3:0042</systemName><userName>Track 107-109</userName>
      <occupancysensor>BS 107-109</occupancysensor></block>
    <block systemName="IB:C3:0043"><systemName>IB:C3:0043</systemName><userName>Track 109 Spur</userName>
      <permissive>no</permissive></block>
    <block systemName="IB12"><systemName>IB12</systemName><userName>Track Scale</userName>
      <occupancysensor>BS Switch 13</occupancysensor></block>
  </blocks>
</layout-config>"""

    def root(self, text=None):
        import xml.etree.ElementTree as ET

        return ET.fromstring(text or self.TABLES)

    def test_a_swapped_detector_and_no_other(self):
        # a virtual sensor, a block with none and a staging block are not here
        self.assertEqual(D.field_detected(self.root()), {"IB:C3:0041": "M2S3305"})

    def test_the_committed_tables_have_none(self):
        self.assertEqual(D.field_detected(tables.read()), {})

    def test_a_sensor_that_is_no_bean_stops(self):
        with self.assertRaisesRegex(ValueError, "IB:C3:0041 .*'BS 107 Loop 1' is no sensor of the tables"):
            D.field_detected(self.root(self.TABLES.replace("<userName>BS 107 Loop 1</userName>", "")))

    def test_the_command_prints_one_line_per_block(self):
        import contextlib
        import io
        import tempfile

        with tempfile.TemporaryDirectory() as d:
            p = Path(d) / "tables.xml"
            p.write_text(self.TABLES, encoding="utf-8")
            out = io.StringIO()
            with contextlib.redirect_stdout(out):
                self.assertEqual(D.main(["field-detected", str(p)]), 0)
        self.assertEqual(out.getvalue(), "IB:C3:0041 M2S3305\n")


if __name__ == "__main__":
    unittest.main()
