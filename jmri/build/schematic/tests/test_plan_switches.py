"""plan_switches.match on a made-up plan: a ladder of three switches off a lead."""

from __future__ import annotations

import struct
import sys
import unittest
from pathlib import Path

sys.path[:0] = [
    str(p / "tools/hartlib/src") for p in Path(__file__).resolve().parents if (p / "tools/hartlib/src").is_dir()
][:1] or sys.exit(f"no tools/hartlib/src above {__file__}")
import hartlib.root  # noqa: E402

hartlib.root.use("jmri/build/schematic")
from plan_switches import Reach, Switch, element_number, match  # noqa: E402

END = Reach("", "", 100.0)


def ladder(*names: str, step: float = 30.0) -> dict[str, Switch]:
    """Switches in a row, `step` cm apart, each one's points at the straight leg of the one before."""
    out = {}
    for i, name in enumerate(names):
        before = Reach(names[i - 1], "B", step) if i else END
        after = Reach(names[i + 1], "A", step) if i + 1 < len(names) else END
        out[name] = Switch(
            f"guid-{name}", name, "turnout", "L", i * step, 0.0, 0.0, {"A": before, "B": after, "C": END}
        )
    return out


class MatchTest(unittest.TestCase):
    old = ladder("1", "2", "3")

    def test_guid_place_and_neighbours_decide_together(self) -> None:
        self.assertEqual(match(self.old, self.old).found, {"1": "1", "2": "2", "3": "3"})

        yard_moved = {n: s._replace(x=s.x + 45) for n, s in self.old.items()}
        self.assertEqual(match(self.old, yard_moved).found, {"1": "1", "2": "2", "3": "3"})

        rebuilt = {n: s._replace(guid=f"new-{n}") for n, s in self.old.items()}
        self.assertEqual(match(self.old, rebuilt).found, {"1": "1", "2": "2", "3": "3"})

        pushed_along = match(self.old, ladder("0", "1", "2", "3"))
        self.assertEqual(pushed_along.found, {"3": "3"})
        self.assertEqual(pushed_along.looks_like, {"1": "1", "2": "2"})

        other_hand = self.old | {"2": self.old["2"]._replace(hand="R")}
        self.assertEqual(match(self.old, other_hand).found, {"1": "1", "3": "3"})


class ElementNumberTest(unittest.TestCase):
    def test_a_label_does_not_change_the_element_number(self) -> None:
        def text(value: str) -> bytes:
            return struct.pack("<Q", len(value.encode())) + value.encode()

        for label, number in (("", 0.0), ("", -16.38), ("T1", 0.0), ("T1", -16.38), ("Größe 5, " * 40, 0.0)):
            before = b"\x05\x00" + struct.pack("<II", 900, 34837) + text(label) + struct.pack("<d", number)
            with self.subTest(label=label, number=number):
                self.assertEqual(element_number(before + text("SL-8351"), len(before)), 34837)
        self.assertIsNone(element_number(b"\x01" * 40, 40))


if __name__ == "__main__":
    unittest.main()
