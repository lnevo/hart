"""plan_swap.carry on a made-up ladder of three switches."""

from __future__ import annotations

import sys
import unittest
from pathlib import Path
from typing import Any

sys.path[:0] = [
    str(p / "tools/hartlib/src") for p in Path(__file__).resolve().parents if (p / "tools/hartlib/src").is_dir()
][:1] or sys.exit(f"no tools/hartlib/src above {__file__}")
import hartlib.root  # noqa: E402

hartlib.root.use("jmri/build/schematic")
from hartlib.layout.relabel_places import PX_PER_CM  # noqa: E402
from plan_swap import carry, in_old_order, same_answers  # noqa: E402


def ladder(*cms: float) -> dict[str, Any]:
    """Switches at `cms` along a line, each one's points at the straight leg of the one before."""
    ids = [f"S{cm:g}" for cm in cms]
    nodes: dict[str, Any] = {
        n: {"kind": "switch", "hand": 1, "xy": [cm * PX_PER_CM, 0.0], "z": 0.0} for n, cm in zip(ids, cms)
    }
    nodes["END"] = {"kind": "end", "sub": "bumper", "xy": [0.0, 0.0]}
    edges = [{"u": a, "up": "B", "v": b, "vp": "A"} for a, b in zip(ids, ids[1:])]
    edges += [{"u": n, "up": "C", "v": "END", "vp": ""} for n in ids]
    return {"nodes": nodes, "edges": [e | {"id": f"e{i}"} for i, e in enumerate(edges)]}


def places(*cms: float) -> list[dict[str, Any]]:
    return [{"cm": [cm, 0.0], "z": 0.0, "label": str(i)} for i, cm in enumerate(cms, 1)]


class CarryTest(unittest.TestCase):
    def test_a_moved_switch_keeps_its_number(self) -> None:
        now = places(0, 50, 100)
        got = carry(ladder(0, 50, 100), places(0, 50, 100), ladder(0, 75, 100), now)
        self.assertEqual((got.moved, got.lost), ({"Switch 2": (places(0, 50)[1], now[1])}, {}))
        self.assertEqual(now, places(0, 75, 100))

    def test_a_second_run_finds_the_same_moved_switch_and_its_permanent_number(self) -> None:
        now = places(0, 75, 100)
        new = ladder(0, 75, 100)
        got = carry(ladder(0, 50, 100), places(0, 50, 100), new, now)
        self.assertEqual(got.moved, {"Switch 2": (places(0, 50)[1], now[1])})
        pieces = {f"N{i}": {"kind": "turnout", "x": str(cm), "y": "0", "z": "0"} for i, cm in enumerate((0, 50, 100))}
        self.assertEqual(same_answers(got.moved.values(), pieces, new["nodes"]), ["--same=N1=S75"])

    def test_a_moved_switch_keeps_its_order_and_its_tracks_keep_their_ids(self) -> None:
        old, new = ladder(0, 50, 100), ladder(0, 75, 100)
        ids = [e["id"] for e in old["edges"]]
        new["nodes"]["S75"] = new["nodes"].pop("S75")
        new["edges"] = [e | {"id": f"new{i}"} for i, e in enumerate(reversed(new["edges"]))]
        got = in_old_order(old, new, carry(old, places(0, 50, 100), new, places(0, 50, 100)).names)
        self.assertEqual(list(got["nodes"]), ["S0", "S75", "S100", "END"])
        self.assertEqual([e["id"] for e in got["edges"]], ids)

    def test_a_switch_with_other_neighbours_is_left_to_the_owner(self) -> None:
        now = places(0, 50, 100)
        got = carry(ladder(0, 50, 100), places(0, 50, 100), ladder(0, 60, 75, 100), now)
        self.assertEqual((got.moved, got.lost), ({}, {"Switch 2": ["S60", "S75"]}))
        self.assertEqual(now, places(0, 50, 100))

    def test_a_switch_with_no_numbered_neighbour_left_is_not_carried(self) -> None:
        now = places(0, 50, 100)
        got = carry(ladder(0, 50, 100), places(0, 50, 100), ladder(400, 450, 500), now)
        self.assertEqual((got.moved, set(got.lost)), ({}, {"Switch 1", "Switch 2", "Switch 3"}))
        self.assertEqual(now, places(0, 50, 100))

    def test_two_moved_neighbours_are_carried_one_from_the_other(self) -> None:
        now = places(0, 50, 100, 150)
        got = carry(ladder(0, 50, 100, 150), places(0, 50, 100, 150), ladder(0, 60, 110, 160), now)
        self.assertEqual((set(got.moved), got.lost), ({"Switch 2", "Switch 3", "Switch 4"}, {}))
        self.assertEqual(now, places(0, 60, 110, 160))


if __name__ == "__main__":
    unittest.main()
