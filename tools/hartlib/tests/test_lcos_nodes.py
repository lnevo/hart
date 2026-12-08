"""hartlib.lcos_nodes on small fixtures: lcos_nodes.csv's node_id, level, area and address."""

from __future__ import annotations

import sys
import unittest
from pathlib import Path

sys.path[:0] = [
    str(p / "tools/hartlib/src") for p in Path(__file__).resolve().parents if (p / "tools/hartlib/src").is_dir()
][:1] or sys.exit(f"no tools/hartlib/src above {__file__}")
from hartlib import lcos_nodes as ln  # noqa: E402
from test_railroad_facts import Tmp  # noqa: E402


class LcosNodes(Tmp):
    def path(self, *extra: dict) -> Path:
        rows = [
            dict(node_id="node:brick-staging-a", level=1, area="Brick", address=4, source="v86"),
            dict(node_id="node:north-main-a", level=2, area="North", address=10),
        ]
        return self.write_rows("lcos_nodes.csv", ("node_id", "level", "area", "address", "source"), rows + list(extra))

    def test_the_nodes(self) -> None:
        self.assertEqual(
            ln.read_lcos_nodes(self.path()),
            [
                ln.LcosNode(2, 1, "Brick", 4, "v86", "node:brick-staging-a"),
                ln.LcosNode(3, 2, "North", 10, "", "node:north-main-a"),
            ],
        )

    def test_the_address_is_the_node(self) -> None:
        north = ln.read_lcos_nodes(self.path())[1]
        self.assertEqual((north.node_id, north.node, north.address), ("node:north-main-a", 10, 10))

    def test_a_bad_row_stops(self) -> None:
        cases = (
            (dict(node_id="node:south-upper-a", level=3, area="South", address=4), r"lines 2 and 4: both list node 4"),
            (dict(node_id="node:south-upper-a", level=3, area="", address=11), r"lcos_nodes.csv line 4: no area$"),
            (dict(node_id="node:south-upper-a", level=4, area="South", address=11), r"line 4: level is 1, 2 or 3"),
            (
                dict(node_id="node:south-upper-a", level=3, area="South", address="x"),
                r"line 4: address is a whole number, not 'x'",
            ),
            (
                dict(node_id="node:north-main-a", level=3, area="South", address=11),
                r"lines 3 and 4: both are node:north",
            ),
            (
                dict(node_id="node:south-upper-1", level=3, area="South", address=11),
                r"line 4: node_id 'node:south-upper-1'",
            ),
            (dict(node_id="", level=3, area="South", address=11), r"line 4: no node_id|node_id '' is not"),
            (dict(node_id="node:South-upper-a", level=3, area="South", address=11), r"line 4: node_id 'node:South"),
            (
                dict(node_id="node:south-lower-a", level=3, area="South", address=11),
                r"line 4: node_id 'node:south-lower",
            ),
        )
        for row, pattern in cases:
            with self.subTest(row):
                self.fails(lambda: ln.read_lcos_nodes(self.path(row)), pattern)


if __name__ == "__main__":
    unittest.main()
