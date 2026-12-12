from __future__ import annotations

import sys
import unittest
from pathlib import Path

sys.path[:0] = [
    str(p / "tools/hartlib/src") for p in Path(__file__).resolve().parents if (p / "tools/hartlib/src").is_dir()
][:1] or sys.exit(f"no tools/hartlib/src above {__file__}")
from hartlib.layout import devices  # noqa: E402
from hartlib.layout.device_describe import describe  # noqa: E402
from hartlib.core.errors import FactsError  # noqa: E402


def row(role: str, **cells: str) -> dict[str, str]:
    return {**dict.fromkeys(devices.COLUMNS, ""), "role": role, "layer": "block", **cells}


class TheSentences(unittest.TestCase):
    def test_a_block_role_is_named_by_its_user_name(self):
        want = {
            "os": "Block B 1: the track through the points of its switch.",
            "xover_corner": "Block B 1: one corner of a double crossover.",
            "track": "Track block B 1.",
            "spur": "Block B 1: a spur that ends at a buffer stop.",
            "loop_half": "Block B 1: one half of a balloon loop.",
            "helix": "Block B 1: a helix track, one block for its whole length.",
            "spare": "Spare detector B 1: a field detector with no block assigned.",
        }
        self.assertEqual({role: describe(row(role, user_name="B 1")) for role in want}, want)

    def test_a_part_names_its_block_twice(self):
        self.assertEqual(
            describe(row("part", user_name="P {1}", part_of="Track 7")),
            "Piece P {1} of block Track 7: a JMRI block of its own on Track 7's occupancy sensor.",
        )

    def test_a_feedback_sensor_names_its_node_when_it_has_one(self):
        self.assertEqual(
            describe(row("fb", user_name="FB 3N", node="12")),
            "Feedback sensor FB 3N: reports one position of its turnout on LCOS node 12.",
        )
        self.assertEqual(
            describe(row("fb", user_name="FB 3N")), "Feedback sensor FB 3N: reports one position of its turnout."
        )

    def test_a_mast_faces_its_block_or_its_track(self):
        self.assertEqual(
            describe(row("home", layer="mast", user_name="Mast 2L", facing="Track 7")),
            "Signal mast Mast 2L at a switch, facing Track 7.",
        )
        self.assertEqual(
            describe(row("intermediate", layer="mast", user_name="Mast 9")),
            "Intermediate signal mast Mast 9 between two blocks, facing its track.",
        )
        self.assertEqual(
            describe(row("hidden", layer="mast", user_name="Mast H1", facing="Helix 2")),
            "Hidden routing mast Mast H1, facing Helix 2; it shows no signal on the panel.",
        )

    def test_a_head_names_its_mast_and_how_it_is_wired(self):
        self.assertEqual(
            describe(row("head", layer="head", user_name="Head 2L upper", assignment="field")),
            "Signal head Head 2L upper of Mast 2L, wired in JMRI.",
        )
        self.assertEqual(
            describe(row("head", layer="head", user_name="Head 2L upper", assignment="virtual")),
            "Signal head Head 2L upper of Mast 2L, a virtual stand-in until the plant is wired.",
        )

    def test_an_alias_gives_its_dcc_address_or_says_it_has_none(self):
        self.assertEqual(
            describe(row("lcc_alias", user_name="DCC Switch 3", dcc="103")),
            "LCC alias DCC Switch 3 of the turnout with the same number, DCC address 103.",
        )
        self.assertEqual(
            describe(row("lcc_alias", user_name="DCC Switch 3")),
            "LCC alias DCC Switch 3 of the turnout with the same number, DCC address not set.",
        )

    def test_a_level_less_turnout_has_no_place(self):
        self.assertEqual(
            describe(row("turnout", layer="turnout", user_name="Switch 900", assignment="field", node="4")),
            "Turnout Switch 900, wired in JMRI on LCOS node 4.",
        )

    def test_a_turnout_layer_row_that_names_no_switch_stops_whatever_its_role(self):
        for role in ("turnout", "lcc_alias"):
            with self.subTest(role), self.assertRaisesRegex(FactsError, "names no switch"):
                describe(row(role, layer="turnout", level="1", id="nothing", user_name="Switch 1"))

    def test_a_role_with_no_sentence_stops(self):
        with self.assertRaisesRegex(devices.DevicesError, r"no description rule for role 'panel_status' \(SML Mode\)"):
            describe(row("panel_status", user_name="SML Mode"))


if __name__ == "__main__":
    unittest.main()
