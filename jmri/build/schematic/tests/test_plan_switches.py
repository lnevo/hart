"""plan_switches.match on a made-up plan: a ladder of three switches off a lead."""

from __future__ import annotations

import sys
import unittest
from pathlib import Path

sys.path[:0] = [
    str(p / "tools/hartlib/src") for p in Path(__file__).resolve().parents if (p / "tools/hartlib/src").is_dir()
][:1] or sys.exit(f"no tools/hartlib/src above {__file__}")
import hartlib.root  # noqa: E402

hartlib.root.use("jmri/build/schematic")
from plan_switches import Reach, Switch, match  # noqa: E402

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


if __name__ == "__main__":
    unittest.main()
