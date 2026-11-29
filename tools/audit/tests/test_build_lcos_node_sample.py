"""build_lcos_node_sample.py: one node's Signal Manager page from the live data. The route rule (points side Main and
Diverged, a leg one polarity), the two-head split, the checkbox numbers, and the page for Node C4 as committed."""
from __future__ import annotations

import importlib.util
import sys
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[3]
SPEC = importlib.util.spec_from_file_location("build_lcos_node_sample", ROOT / "tools/wiring/build_lcos_node_sample.py")
assert SPEC is not None and SPEC.loader is not None
NS = importlib.util.module_from_spec(SPEC)
sys.modules[SPEC.name] = NS       # its dataclasses look their module up while the module loads
SPEC.loader.exec_module(NS)

LEGS = ("Track East Ext", "Track Scale")


def mast(facing: str, heads: str = "IH1=Head X") -> dict[str, str]:
    return {"mast": "Mast X", "facing": facing, "head_system_names": heads,
            "system_name": "IF$shsm:basic:one-searchlight(IH1)"}


class RouteRule(unittest.TestCase):
    def test_from_the_points_both_legs(self):
        got = NS.routes(mast("Track Brick-Plane"), LEGS, "Track Brick-Plane")
        self.assertEqual([(r.polarity, r.exit_block) for r in got],
                         [("Main", "Track East Ext"), ("Diverged", "Track Scale")])

    def test_from_a_leg_one_polarity_to_the_points(self):
        self.assertEqual(NS.routes(mast("Track Scale"), LEGS, "Track Brick-Plane"),
                         [NS.Route("Diverged", "Track Brick-Plane")])
        self.assertEqual(NS.routes(mast("Track East Ext"), LEGS, "Track Brick-Plane"),
                         [NS.Route("Main", "Track Brick-Plane")])

    def test_two_head_top_main_bottom_diverged(self):
        heads = NS.heads_of(mast("Track Brick-Plane", "IH1=Head 6R Top;IH2=Head 6R Bottom"))
        self.assertEqual([h.role for h in heads], ["T", "B"])
        both = NS.routes(mast("Track Brick-Plane"), LEGS, "Track Brick-Plane")
        self.assertEqual(NS.head_routes(heads[0], "two-searchlight", both), [both[0]])
        self.assertEqual(NS.head_routes(heads[1], "two-searchlight", both), [both[1]])
        self.assertEqual(NS.head_routes(heads[0], "one-searchlight", both), both)

    def test_single_head_is_S(self):
        self.assertEqual([h.role for h in NS.heads_of(mast("Track Scale"))], ["S"])

    def test_checkbox_local_and_remote(self):
        self.assertEqual(NS.checkbox(4, 5, 4), "Local 4")
        self.assertEqual(NS.checkbox(2, 1, 4), "Remote 8 (Node 2)")


class NodeC4Page(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.text = NS.page(NS.Data(), 4)

    def test_committed_page_is_current(self):
        self.assertEqual((NS.SAMPLE / "node_C4.md").read_text(encoding="utf-8"), self.text)

    def test_wired_head_ports_and_logic(self):
        section = self.text.split("### Mast 6LB, single head", 1)[1].split("### ", 1)[0]
        for line in ("| LCOS signal | 0 (UID 32, packed IH432) | wiring.csv |",
                     "| Port A (Stop) | 8 (C4-OU2-1) | wiring.csv |",
                     "| Port C (Clear) | 10 (C4-OU2-3) | wiring.csv |",
                     "| Aligned | Main | lcos_signal_logic.csv |"):
            self.assertIn(line, section)

    def test_every_head_of_the_node(self):
        self.assertIn("7 masts, 9 heads, 1 wired.", self.text)


if __name__ == "__main__":
    unittest.main()
