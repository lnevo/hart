"""build_device_map.py: room-only boards, switch pairs: wiki/decisions/ADR-028-main-upper-virtual-devices.md"""

from __future__ import annotations

import sys
import unittest
from pathlib import Path

sys.path[:0] = [
    str(p / "tools/hartlib/src") for p in Path(__file__).resolve().parents if (p / "tools/hartlib/src").is_dir()
][:1] or sys.exit(f"no tools/hartlib/src above {__file__}")
from device_map_fixtures import BD, R, rows  # noqa: E402


class NoBoardRoomOnly(unittest.TestCase):
    """Only the draft plant's lack of board room leaves a mast's heads unplaced; any other plant error stops."""

    def test_no_board_room_is_its_own_error(self):
        self.assertTrue(issubclass(BD.NoBoardRoom, BD.MapError))
        nodes = BD.Nodes([])
        with self.assertRaises(BD.NoBoardRoom):
            nodes.place_mast(2, "Nowhere", 1)

    def test_a_mast_takes_free_pins_on_any_board_in_use_before_a_new_one(self):
        # first fit over every 5V board, not only the last (no head left out while room exists)
        nodes = BD.Nodes([R.LcosNode(0, 2, "North", 52)])
        place = lambda heads: [p.ports for p in nodes.place_mast(2, "North", heads)[1]]  # noqa: E731
        self.assertEqual(place(1), [((1, 1), (1, 2), (1, 3))])
        self.assertEqual(place(2)[0][0], (2, 1))  # six pins: not after the one head on board 1
        self.assertEqual(place(1), [((1, 4), (1, 5), (1, 6))])  # back on board 1, not a third

    def test_a_head_takes_a_board_in_use_in_its_zone_on_either_level_before_a_new_one(self):
        nodes = BD.Nodes([R.LcosNode(0, 2, "North", 42), R.LcosNode(0, 3, "North", 22), R.LcosNode(0, 2, "West", 33)])
        nodes.used[22]["block"] = 1  # node 22's first 5V board is in use (calibration)
        nodes.used[42]["block"] = 1
        nodes.used[33]["block"] = 1
        nodes.boards[42][1].update(range(1, 8))  # node 42's is full
        self.assertEqual(nodes.zone(2, "North"), [42, 22])
        node, (head,) = nodes.place_mast(2, "North", 1, prefer=[42])
        self.assertEqual((node, head.ports), (22, ((1, 1), (1, 2), (1, 3))))
        nodes.boards[22][1].update(range(1, 9))
        node, (head,) = nodes.place_mast(2, "North", 1, prefer=[42])
        self.assertEqual((node, head.ports), (42, ((2, 1), (2, 2), (2, 3))))

    def test_the_committed_map_places_every_main_and_upper_head(self):
        heads = {r["user_name"]: r for r in rows() if r["layer"] == "head" and r["level"] != "1"}
        self.assertEqual([h for h, r in heads.items() if r["notes"] == BD.HEAD_NOT_WIRED], [])
        self.assertTrue(heads["Head 102R Top"]["system_name"] and heads["Head 126LB Bottom"]["system_name"])

    def test_each_committed_head_has_three_pins(self):
        from hartlib.layout import wiring

        for r in rows():
            if r["layer"] == "head":
                with self.subTest(head=r["user_name"]):
                    self.assertEqual(len(wiring.head_text(r["comment"]).pins), 3)


if __name__ == "__main__":
    unittest.main()
