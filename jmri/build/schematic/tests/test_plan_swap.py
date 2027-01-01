"""plan_swap.carry on a made-up ladder of switches."""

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
from hartlib.layout.permanent_numbers import Numbered  # noqa: E402
from hartlib.layout.relabel_places import PX_PER_CM  # noqa: E402
from plan_swap import Carried, Pieces, carry, in_old_order, replaced, returned, same_answers  # noqa: E402
from plan_switches import Switch  # noqa: E402

OLD = {"g1": 0.0, "g2": 50.0, "g3": 100.0}


def ladder(at: dict[str, float]) -> dict[str, Any]:
    """Switches along a line, each one's points at the straight leg of the one before. `at`: {GUID: cm}."""
    nodes: dict[str, Any] = {
        f"S{cm:g}": {"kind": "switch", "hand": 1, "xy": [cm * PX_PER_CM, 0.0], "z": 0.0} for cm in at.values()
    }
    ids = list(nodes)
    nodes["END"] = {"kind": "end", "sub": "bumper", "xy": [0.0, 0.0]}
    edges = [{"u": a, "up": "B", "v": b, "vp": "A"} for a, b in zip(ids, ids[1:])]
    edges += [{"u": n, "up": "C", "v": "END", "vp": ""} for n in ids]
    return {"nodes": nodes, "edges": [e | {"id": f"e{i}"} for i, e in enumerate(edges)]}


def places(*cms: float) -> list[dict[str, Any]]:
    return [{"cm": [cm, 0.0], "z": 0.0, "label": str(i)} for i, cm in enumerate(cms, 1)]


def switches(at: dict[str, float], prefix: str) -> dict[str, Switch]:
    """A GUID is its key up to a "-"; one that starts with "none" is missing."""
    guids = {key: "" if key.startswith("none") else key.partition("-")[0] for key in at}
    return {
        f"{prefix}{cm:g}": Switch(guids[key], f"{prefix}{cm:g}", "turnout", "R", cm, 0.0, 0.0, {})
        for key, cm in at.items()
    }


def pieces(new: dict[str, float]) -> Pieces:
    nodes = {n.replace("S", "E"): d for n, d in ladder(new)["nodes"].items() if d["kind"] != "end"}
    return Pieces(switches(OLD, "N"), switches(new, "E"), nodes)


def carried(new: dict[str, float], now: list[dict[str, Any]]) -> Carried:
    return carry(ladder(OLD), places(*OLD.values()), ladder(new), now, pieces(new))


class CarryTest(unittest.TestCase):
    def check(
        self, new: dict[str, float], now: list[dict[str, Any]], after: list[float], same: dict[str, str]
    ) -> Carried:
        """Runs carry twice; both runs give the places `after` and the same answers, and lose no switch."""
        for run in (1, 2):
            with self.subTest(run=run):
                got = carried(new, now)
                self.assertEqual([p["cm"][0] for p in now], after)
                self.assertEqual(same_answers(got.moved.values(), pieces(new), switches(OLD, "N")), same)
                self.assertEqual(got.lost, {})
        return got

    def test_a_new_switch_beside_one_that_moved_gets_no_number(self) -> None:
        got = self.check({"g1": 0, "new": 47, "g2": 53, "g3": 103}, places(0, 50, 100), [0, 53, 103],
                         {"N50": "E53", "N100": "E103"})  # fmt: skip
        self.assertEqual(got.unnumbered, ["S47"])

    def test_another_switch_at_the_old_place_does_not_take_the_number(self) -> None:
        self.check({"g1": 0, "new": 50, "g2": 75, "g3": 100}, places(0, 50, 100), [0, 75, 100], {"N50": "E75"})
        self.check({"g1": 50, "g2": 100, "g3": 150}, places(0, 50, 100), [50, 100, 150],
                   {"N0": "E50", "N50": "E100", "N100": "E150"})  # fmt: skip
        self.check({"g1": 0, "g3": 50, "g2": 100}, places(0, 50, 100), [0, 100, 50],
                   {"N50": "E100", "N100": "E50"})  # fmt: skip

        got = carried({"g1": 0, "g3": 50}, now := places(0, 50, 100))
        self.assertEqual((set(got.lost), now[2]["cm"]), ({"Switch 2"}, [50, 0]))

    def test_a_guid_that_is_missing_gone_or_there_twice_carries_nothing(self) -> None:
        for new in ({"none": 75.0}, {"new": 75.0}, {"g2": 75.0, "g2-copy": 85.0}):
            with self.subTest(new=new):
                now = places(0, 50, 100)
                got = carried({"g1": 0, **new, "g3": 100}, now)
                self.assertEqual((got.moved, list(got.lost)), ({}, ["Switch 2"]))
                self.assertEqual(got.lost["Switch 2"], [f"S{cm:g}" for cm in new.values()])
                self.assertEqual(now, places(0, 50, 100))

    def test_a_place_goes_back_when_the_switch_does(self) -> None:
        now, back = places(0, 75, 100), {"g1": 0.0, "g2": 50.1, "g3": 100.0}
        self.assertEqual(carried(back, now).moved, {})
        self.assertEqual(now, places(0, 50, 100))
        last = switches(OLD, "N")
        last["N50"] = last["N50"]._replace(x=75.0)
        self.assertEqual(same_answers([], pieces(back), last), {"N50": "E50.1"})
        last["N50"] = last["N50"]._replace(x=50.0, guid="new")
        self.assertEqual(same_answers([], pieces(back), last), {"N50": "E50.1"})

    def test_a_place_of_an_earlier_run_or_a_hand_does_not_hold_a_switch_with_a_guid(self) -> None:
        now = places(50, 75, 100)  # an earlier run's: every switch one place along
        got = carried({"g1": 0, "new": 50, "g2": 62, "g3": 75}, now)
        self.assertEqual(([p["cm"][0] for p in now], got.unnumbered, got.lost), ([0, 62, 75], ["S50"], {}))
        self.assertEqual({name: p and p["cm"][0] for name, p in got.reset.items()}, {"Switch 1": 50, "Switch 2": 75})

        self.check(OLD, swapped := places(0, 100, 50), [0, 50, 100], {})
        self.assertEqual([p["label"] for p in swapped], ["1", "2", "3"])

        renumbered = places(0, 50, 100)
        renumbered[1]["label"] = "9"
        got = carried(OLD, renumbered)
        self.assertEqual([p["label"] for p in renumbered], ["1", "2", "9", "3"])
        self.assertEqual((list(got.lost), got.reset), (["Switch 9"], {"Switch 2": None}))

    def test_a_place_set_by_hand_holds_a_switch_with_no_guid_match(self) -> None:
        self.check({"g1": 0.0, "new": 75.0, "g3": 100.0}, places(0, 75, 100), [0, 75, 100], {"N50": "E75"})

    def test_a_new_piece_at_the_same_place_keeps_the_number(self) -> None:
        new, last = {"g1": 0.0, "new": 50.0, "g3": 100.0}, switches(OLD, "N")
        stayed = carried(new, places(0, 50, 100)).stayed
        kept = {"Switch 2": ("N50", "E50")}
        self.assertEqual(replaced(stayed, pieces(new), last, {}), kept)
        self.assertEqual(replaced(stayed, pieces(new), last, {"N50": "E9"}), {})
        del last["N50"]
        self.assertEqual(replaced(stayed, pieces(new), last, {}), {})
        for other in ({"none": 50.0}, {"new": 50.0, "new2": 51.0}, {"new": 50.0, "g2": 75.0}, {"g3": 50.0}):
            with self.subTest(other=other):
                new = {"g1": 0.0, **other}
                stayed = carried(new, places(0, 50, 100)).stayed
                self.assertEqual(replaced(stayed, pieces(new), switches(OLD, "N"), {}), {})

    def test_a_switch_an_earlier_run_retired_and_the_plan_has_again_is_found(self) -> None:
        numbers = {n: Numbered(n, "switch", "", "", "", "5.6N" if n == "N50" else "") for n in switches(OLD, "N")}
        self.assertEqual(returned(pieces(OLD), numbers), ["N50"])
        self.assertEqual(returned(pieces({"g1": 0.0, "new": 50.0, "g3": 100.0}), numbers), [])

    def test_a_moved_switch_keeps_its_order_and_its_tracks_keep_their_ids(self) -> None:
        at = {"g1": 0.0, "g2": 75.0, "g3": 100.0}
        old, new = ladder(OLD), ladder(at)
        ids = [e["id"] for e in old["edges"]]
        new["nodes"]["S75"] = new["nodes"].pop("S75")
        new["edges"] = [e | {"id": f"new{i}"} for i, e in enumerate(reversed(new["edges"]))]
        got = in_old_order(old, new, carried(at, places(0, 50, 100)).names)
        self.assertEqual(list(got["nodes"]), ["S0", "S75", "S100", "END"])
        self.assertEqual([e["id"] for e in got["edges"]], ids)


if __name__ == "__main__":
    unittest.main()
