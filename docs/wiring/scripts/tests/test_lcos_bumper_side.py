"""A split head's route order by OS block: wiki/projects/lcos-standard-build.md."""

from __future__ import annotations

import sys
import unittest
from pathlib import Path
from typing import NamedTuple

sys.path[:0] = [
    str(p / "tools/hartlib/src") for p in Path(__file__).resolve().parents if (p / "tools/hartlib/src").is_dir()
][:1] or sys.exit(f"no tools/hartlib/src above {__file__}")
import hartlib.root  # noqa: E402

hartlib.root.use("docs/wiring/scripts")
import lcos_bumper_side as bumper  # noqa: E402


class Turnout(NamedTuple):
    name: str
    need: str


class Watch(NamedTuple):
    blocks: tuple[str, ...]


class Route(NamedTuple):
    dest: str
    dest_stop: bool
    turnouts: tuple[Turnout, ...]
    stop: tuple[Watch, ...]


ROUTE = Route(
    dest="Mast 12",
    dest_stop=False,
    turnouts=(Turnout("7", "N"), Turnout("3", "R"), Turnout("9", "N")),
    stop=(Watch(("Main 1",)), Watch(("OS 3a",)), Watch(("OS 7",))),
)


class RouteOrderTest(unittest.TestCase):
    def test_a_switch_is_found_at_its_os_block_with_or_without_a_letter(self) -> None:
        self.assertEqual((1, 2), (bumper.os_at(ROUTE, "3"), bumper.os_at(ROUTE, "7")))

    def test_a_switch_with_no_os_block_on_the_route_is_minus_one(self) -> None:
        self.assertEqual(-1, bumper.os_at(ROUTE, "9"))

    def test_turnouts_come_in_path_order_with_unplaced_ones_last(self) -> None:
        self.assertEqual(["3", "7", "9"], [t.name for t in bumper.in_path_order(ROUTE)])


if __name__ == "__main__":
    unittest.main()
