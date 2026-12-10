from __future__ import annotations

import sys
import unittest
from pathlib import Path

sys.path[:0] = [
    str(p / "tools/hartlib/src") for p in Path(__file__).resolve().parents if (p / "tools/hartlib/src").is_dir()
][:1] or sys.exit(f"no tools/hartlib/src above {__file__}")
import hartlib.root  # noqa: E402

hartlib.root.use("docs/wiring/scripts")
import lcos_head_rules  # noqa: E402
import lcos_route_rules as RR  # noqa: E402
import sml_snapshot  # noqa: E402


def route(dest: str, *turnouts: tuple[str, str]) -> RR.Route:
    return RR.Route(dest, False, False, tuple(sml_snapshot.Turnout(n, w) for n, w in turnouts), (), (), None)


class LcosRouteRulesTest(unittest.TestCase):
    def test_lcos_head_rules_names_the_same_objects(self) -> None:
        for name in ("Route", "Check", "Split", "Watch", "Skip", "find_split", "lcos_outcome", "kept_routes"):
            self.assertIs(getattr(lcos_head_rules, name), getattr(RR, name), name)

    def test_names_joins_with_the_word(self) -> None:
        self.assertEqual(RR._names(["A"]), "A")
        self.assertEqual(RR._names(["A", "B", "C"], "or"), "A, B or C")

    def test_a_turnout_off_its_safe_alignment_sets_its_aspect(self) -> None:
        r = route("Mast B", ("Switch 5", "R"))
        self.assertEqual(RR.lcos_outcome(r, (), [RR.Check("Switch 5", "N", "Stop")], {}), "Stop")
        self.assertEqual(RR.lcos_outcome(r, (), [RR.Check("Switch 5", "R", "Stop")], {}), "Clear")
        self.assertEqual(RR.lcos_outcome(r, (), [RR.Check("Switch 5", "ANY", "Stop")], {}), "Clear")

    def test_an_occupied_block_sets_its_aspect(self) -> None:
        r = route("Mast B")
        self.assertEqual(RR.lcos_outcome(r, ("S1",), [], {"S1": "Approach"}), "Approach")
        self.assertEqual(RR.lcos_outcome(r, ("S2",), [], {"S1": "Approach"}), "Clear")

    def test_no_split_without_a_switch_needed_both_ways(self) -> None:
        self.assertIsNone(RR.find_split([route("A", ("Switch 5", "N")), route("B", ("Switch 5", "N"))]))


if __name__ == "__main__":
    unittest.main()
