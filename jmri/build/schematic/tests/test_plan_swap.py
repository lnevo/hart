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
from plan_swap import carry  # noqa: E402


def ladder(*cms: float) -> dict[str, Any]:
    """Switches at `cms` along a line, each one's points at the straight leg of the one before."""
    ids = [f"S{cm:g}" for cm in cms]
    nodes: dict[str, Any] = {
        n: {"kind": "switch", "hand": 1, "xy": [cm * PX_PER_CM, 0.0], "z": 0.0} for n, cm in zip(ids, cms)
    }
    nodes["END"] = {"kind": "end", "sub": "bumper", "xy": [0.0, 0.0]}
    edges = [{"u": a, "up": "B", "v": b, "vp": "A"} for a, b in zip(ids, ids[1:])]
    edges += [{"u": n, "up": "C", "v": "END", "vp": ""} for n in ids]
    return {"nodes": nodes, "edges": edges}


def places(*cms: float) -> list[dict[str, Any]]:
    return [{"cm": [cm, 0.0], "z": 0.0, "label": str(i)} for i, cm in enumerate(cms, 1)]


class CarryTest(unittest.TestCase):
    def test_a_moved_switch_keeps_its_number(self) -> None:
        now = places(0, 50, 100)
        got = carry(ladder(0, 50, 100), places(0, 50, 100), ladder(0, 75, 100), now)
        self.assertEqual((got.moved, got.lost), ({"Switch 2": 25.0}, {}))
        self.assertEqual(now, places(0, 75, 100))

    def test_a_switch_with_other_neighbours_is_left_to_the_owner(self) -> None:
        now = places(0, 50, 100)
        got = carry(ladder(0, 50, 100), places(0, 50, 100), ladder(0, 60, 75, 100), now)
        self.assertEqual((got.moved, got.lost), ({}, {"Switch 2": ["S60", "S75"]}))
        self.assertEqual(now, places(0, 50, 100))


if __name__ == "__main__":
    unittest.main()
