"""build_permanent_numbers.carry on a made-up plan of one switch, whose hand and switch number change in one update."""

from __future__ import annotations

import sys
import unittest
from pathlib import Path

sys.path[:0] = [
    str(p / "tools/hartlib/src") for p in Path(__file__).resolve().parents if (p / "tools/hartlib/src").is_dir()
][:1] or sys.exit(f"no tools/hartlib/src above {__file__}")
import hartlib.root  # noqa: E402

hartlib.root.use("jmri/build/schematic")
from build_permanent_numbers import Answers, Device, NumberError, Outcome, carry  # noqa: E402
from plan_switches import Reach, Switch  # noqa: E402

END = Reach("", "", 100.0)
PLAN = {"9": Switch("guid-9", "9", "turnout", "L", 0.0, 0.0, 0.0, {"A": END, "B": END, "C": END})}
FLIPPED = {"9": PLAN["9"]._replace(hand="R")}


def devices(label: str) -> list[Device]:
    return [Device("block", "os", f"os:{label}"), Device("mast", "home", f"mast:{label}:A:east")]


class RenumberedDevice(unittest.TestCase):
    def first(self, held: set[str]) -> Outcome:
        return carry(Outcome({}, {}), PLAN, {"9": "33"}, devices("33"), held, "1")

    def test_a_held_device_stops_the_build_when_its_id_changed_too(self) -> None:
        before = self.first({"switch:33", "os:33", "mast:33:A:east"})
        held = {"switch:34", "os:34", "mast:34:A:east"}
        with self.assertRaisesRegex(NumberError, r"N0001 \(switch:33\) is not recognised"):
            carry(before, FLIPPED, {"9": "34"}, devices("34"), held, "2")

        after = carry(before, FLIPPED, {"9": "34"}, devices("34"), held, "2", Answers(same={"N0001": "9"}))
        ids = {"N0001": "switch:34", "N0002": "os:34", "N0003": "mast:34:A:east"}
        self.assertEqual({n: r.id for n, r in after.numbers.items()}, ids)

    def test_a_held_block_and_mast_stop_it_too(self) -> None:
        for kind, was, now in (("block", "os:33", "os:34"), ("mast", "mast:33:A:east", "mast:34:A:east")):
            with self.subTest(kind), self.assertRaisesRegex(NumberError, rf"\({was}\) is not recognised"):
                carry(self.first({was}), FLIPPED, {"9": "34"}, devices("34"), {now}, "2")

    def test_an_unbuilt_device_is_retired_and_numbered_anew(self) -> None:
        after = carry(self.first(set()), FLIPPED, {"9": "34"}, devices("34"), set(), "2")
        self.assertEqual([r.retired for _n, r in sorted(after.numbers.items())], ["2"] * 3 + [""] * 3)


if __name__ == "__main__":
    unittest.main()
