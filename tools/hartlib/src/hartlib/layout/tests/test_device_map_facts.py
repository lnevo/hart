import sys
import unittest
from pathlib import Path

sys.path[:0] = [
    str(p / "tools/hartlib/src") for p in Path(__file__).resolve().parents if (p / "tools/hartlib/src").is_dir()
][:1] or sys.exit(f"no tools/hartlib/src above {__file__}")
from hartlib.layout import railroad_facts as rf  # noqa: E402
import hartlib.layout.device_map_facts as dm  # noqa: E402


ROLES = {"block": "track", "occupancy": "track", "turnout": "turnout", "head": "head"}


def drow(layer: str, user: str, id: str = "", jmri_name: str = "") -> dm.DeviceRow:
    return dm.DeviceRow(level=2, layer=layer, user_name=user, role=ROLES[layer], id=id, jmri_name=jmri_name)


class DeviceMapFacts(unittest.TestCase):
    def test_railroad_facts_gives_the_same_names(self) -> None:
        names = (
            "DETECTORS",
            "DEVICE_COLUMNS",
            "DEVICE_FACTS",
            "DEVICE_LAYERS",
            "MAST_DIRS",
            "NAME_LAYERS",
            "DeviceMap",
            "check_virtual_names",
            "device_facts",
            "read_device_map",
            "turnout_switch",
        )
        for name in names:
            self.assertIs(getattr(rf, name), getattr(dm, name), name)

    def test_a_rows_fact_columns_in_order(self) -> None:
        self.assertEqual(
            dm.device_facts({"layer": "occupancy", "detector": "wired", "system_name": "", "dir": "east"}),
            [
                "a occupancy row has dir",
                "an occupancy row names no blocks",
                "a wired detector needs system name (it has '')",
            ],
        )
        self.assertEqual(
            dm.device_facts({"layer": "mast", "switch": "7a", "stop": "yes"}),
            [
                "a mast row has stop",
                "a mast row names no facing block",
                "switch '7a' is not a switch number",
                "dir None is not one of east, west",
            ],
        )
        self.assertEqual(dm.device_facts({"layer": "block", "stop": "no"}), ["stop 'no' is not yes or empty"])
        self.assertEqual(dm.device_facts({"layer": "mast", "facing": "Track 1-3", "dir": "west"}), [])

    def test_an_owner_named_blocks_detector_is_held_to_the_names_form(self) -> None:
        block = drow("block", "The Long Siding", id="block:2A-end")
        occ = drow("occupancy", "BS The Long Siding", id="det:block:2A-end", jmri_name="IS:HART:C3:B:1-3")
        owner = {(2, "block:2A-end")}
        self.assertEqual(dm.check_virtual_names([block, occ], owner), [])
        self.assertTrue(dm.check_virtual_names([block, occ]))
        bad = drow("occupancy", "BS The Long Siding", id="det:block:2A-end", jmri_name="IS77")
        self.assertEqual(
            dm.check_virtual_names([block, bad], owner),
            ["occupancy BS The Long Siding: jmri_name 'IS77' is no virtual block sensor"],
        )
        self.assertEqual(dm.check_virtual_names([block, bad], owner, swapped={(2, "det:block:2A-end")}), [])

    def test_the_problems_keep_their_order(self) -> None:
        rows = [
            drow("block", "Track 1-3"),
            drow("block", "Track 1-3"),
            drow("turnout", "Switch 101", id="switch:101", jmri_name="IT9"),
            drow("head", "Head 2L", jmri_name=""),
        ]
        bad = dm.check_virtual_names(rows)
        self.assertEqual(bad[0], "block rows given twice: Track 1-3")
        self.assertIn("blocks and occupancy rows differ", bad[1])
        self.assertIn("turnout Switch 101: jmri_name 'IT9', not ", bad[2])
        self.assertIn("head Head 2L: jmri_name '', not ", bad[3])
        self.assertEqual(bad[4:], ["head rows: a virtual name is empty or given twice"])


if __name__ == "__main__":
    unittest.main()
