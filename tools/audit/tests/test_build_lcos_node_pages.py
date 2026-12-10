"""build_lcos_node_pages.py: the LCOS Signal Manager reference, one page per node, from the live data. The route rule
(points side Main and Diverged, a leg one polarity), the two-head split, the checkbox numbers, the README plan reader,
and that a rebuild gives the committed pages."""

from __future__ import annotations

import importlib.util
import io
import sys
import unittest
from unittest import mock
from pathlib import Path

sys.path[:0] = [
    str(p / "tools/hartlib/src") for p in Path(__file__).resolve().parents if (p / "tools/hartlib/src").is_dir()
][:1] or sys.exit(f"no tools/hartlib/src above {__file__}")
import hartlib.root  # noqa: E402
from hartlib.core.errors import FactsError  # noqa: E402

ROOT = hartlib.root.REPO_ROOT
SPEC = importlib.util.spec_from_file_location(
    "build_lcos_node_pages", ROOT / "docs/wiring/scripts/build_lcos_node_pages.py"
)
assert SPEC is not None and SPEC.loader is not None
NS = importlib.util.module_from_spec(SPEC)
sys.modules[SPEC.name] = NS  # its dataclasses look their module up while the module loads
SPEC.loader.exec_module(NS)

LEGS = ("Track East Ext", "Track Scale")
PLAN = """### C4 — Brick + Plane (radio 4, packed `4xx`)

| Mast | Disc | Packed | R (Stop) | Y (Approach) | G (Clear) |
|------|------|--------|----------|--------------|-----------|
| 2L | T | `IH438` | OU3-1 | OU3-2 | OU3-3 |
| 6LA | | `IH434` | OU2-7 | OU3-8 | OU3-7 |
| 6R | T | not placed | | | |

### LCOS Signal Manager (Unheld)

| 9X | | `IH999` | OU1-1 | OU1-2 | OU1-3 |
"""


def mast(facing: str, heads: str = "IH1=Head X") -> dict[str, str]:
    return {
        "mast": "Mast X",
        "facing": facing,
        "head_system_names": heads,
        "system_name": "IF$shsm:basic:one-searchlight(IH1)",
    }


class RouteRule(unittest.TestCase):
    def test_run_ends_of_a_track_and_a_crossover_half(self):
        self.assertEqual(NS.run_ends("block:1C-5A#1+1C-5A#2"), {"1C", "5A"})
        self.assertEqual(NS.run_ends("os:35:A-39A"), {"A", "39A"})
        self.assertEqual(NS.run_ends("os:5"), set())

    def fallback_data(self, ends: dict[str, set[str]]):
        data = NS.Data.__new__(NS.Data)
        data.masts = []
        data.switch_rows = [
            type("Row", (), {"switch": 5, "os_block": "OS Switch 5", "closed_leg": LEGS[0], "thrown_leg": LEGS[1]})()
        ]
        data.block_ends = ends
        return data

    def test_points_fallback_one_track(self):
        data = self.fallback_data({"Track Brick-Plane": {"1C", "5A"}, "Track 13-15": {"13A", "15A"}})
        self.assertEqual(data.points("OS Switch 5", LEGS), "Track Brick-Plane")

    def test_points_fallback_two_tracks_stops(self):
        data = self.fallback_data({"Track A": {"1C", "5A"}, "Track B": {"5A", "end"}})
        with self.assertRaises(NS.PageError):
            data.points("OS Switch 5", LEGS)

    def test_from_the_points_both_legs(self):
        got = NS.routes(mast("Track Brick-Plane"), LEGS, "Track Brick-Plane")
        self.assertEqual(
            [(r.polarity, r.exit_block) for r in got], [("Main", "Track East Ext"), ("Diverged", "Track Scale")]
        )

    def test_from_a_leg_one_polarity_to_the_points(self):
        self.assertEqual(
            NS.routes(mast("Track Scale"), LEGS, "Track Brick-Plane"), [NS.Route("Diverged", "Track Brick-Plane")]
        )
        self.assertEqual(
            NS.routes(mast("Track East Ext"), LEGS, "Track Brick-Plane"), [NS.Route("Main", "Track Brick-Plane")]
        )

    def test_two_head_top_main_bottom_diverged(self):
        heads = NS.heads_of(mast("Track Brick-Plane", "IH1=Head 6R Top;IH2=Head 6R Bottom"))
        self.assertEqual([h.role for h in heads], ["T", "B"])
        both = NS.routes(mast("Track Brick-Plane"), LEGS, "Track Brick-Plane")
        for mtype in ("two-searchlight", "two-low"):
            self.assertEqual(NS.head_routes(heads[0], mtype, both), [both[0]])
            self.assertEqual(NS.head_routes(heads[1], mtype, both), [both[1]])
        self.assertEqual(NS.head_routes(heads[0], "one-searchlight", both), both)

    def test_single_head_is_S(self):
        self.assertEqual([h.role for h in NS.heads_of(mast("Track Scale"))], ["S"])

    def test_checkbox_local_and_remote(self):
        self.assertEqual(NS.checkbox(4, 5, 4), "Local 4")
        self.assertEqual(NS.checkbox(2, 1, 4), "Remote 8 (Node 2)")


class HeadCheck(unittest.TestCase):
    def test_a_mast_type_the_appearances_do_not_hold_stops(self):
        m = {**mast("Track Scale"), "system_name": "IF$shsm:basic:three-searchlight(IH1)"}
        with self.assertRaisesRegex(NS.PageError, r"^Mast X: mast type 'three-searchlight' in .* is not one of "):
            NS.check_head(m, NS.heads_of(m)[0], None)
        m = {**mast("Track Scale"), "system_name": "IF$vsm:basic:one-low(IH1)"}  # no type: (none), unquoted
        with self.assertRaisesRegex(NS.PageError, r"^Mast X: mast type \(none\) in 'IF\$vsm:basic:one-low\(IH1\)' is "):
            NS.check_head(m, NS.heads_of(m)[0], None)

    def test_a_head_past_the_type_head_count_stops(self):
        m = mast("Track Scale", "IH1=Head X Top;IH2=Head X Bottom")
        NS.check_head(m, NS.heads_of(m)[0], None)
        said = r"^Mast X: Head X Bottom is head 2, and a one-searchlight mast has 1$"
        with self.assertRaisesRegex(NS.PageError, said):
            NS.check_head(m, NS.heads_of(m)[1], None)

    def test_a_field_head_without_three_lamps_stops(self):
        m = mast("Track Scale")
        NS.check_head(m, NS.heads_of(m)[0], {"lamps": {"R": "C4-OU1-1", "Y": "C4-OU1-2", "G": "C4-OU1-3"}})
        with self.assertRaisesRegex(NS.PageError, r"^Mast X, head S: wiring.csv has no Y, G lamp \(it has R\)$"):
            NS.check_head(m, NS.heads_of(m)[0], {"lamps": {"R": "C4-OU1-1"}})


class PlanReader(unittest.TestCase):
    def test_rows_under_their_node_heading(self):
        plan = NS.read_plan(PLAN)
        self.assertEqual(
            plan,
            {
                ("Mast 2L", "T"): NS.PlanHead(4, 438, ("OU3-1", "OU3-2", "OU3-3")),
                ("Mast 6LA", "S"): NS.PlanHead(4, 434, ("OU2-7", "OU3-8", "OU3-7")),
            },
        )

    def test_a_head_has_only_the_pins_it_lights(self):
        text = PLAN.replace("| OU3-1 | OU3-2 | OU3-3 |", "| OU3-1 | - | - |")
        self.assertEqual(NS.read_plan(text)[("Mast 2L", "T")].ports, ("OU3-1",))
        text = PLAN.replace("| OU3-1 | OU3-2 | OU3-3 |", "| OU3-1 | OU3-2 | - |")
        self.assertEqual(NS.read_plan(text)[("Mast 2L", "T")].ports, ("OU3-1", "OU3-2"))
        with self.assertRaisesRegex(FactsError, "after an unused one"):
            NS.read_plan(PLAN.replace("| OU3-1 | OU3-2 | OU3-3 |", "| OU3-1 | - | OU3-3 |"))

    def test_main_reports_a_bad_plan_row_in_one_line(self):
        with (
            mock.patch.object(NS, "Data", side_effect=FactsError("README.md: a lamp after an unused one")),
            mock.patch("sys.stderr", new_callable=io.StringIO) as err,
        ):
            self.assertEqual(NS.main([]), 1)
        self.assertIn("after an unused one", err.getvalue())

    def test_not_placed_rows_name_their_node_and_hold_no_pins(self):
        self.assertEqual(NS.read_unplaced(PLAN), {("Mast 6R", "T"): 4})
        self.assertNotIn(("Mast 6R", "T"), NS.read_plan(PLAN))

    def test_intermediate_or_aspect_is_approach(self):
        self.assertEqual(NS.or_aspect({"switch": ""}), "Approach")
        self.assertEqual(NS.or_aspect({"switch": "5"}), "Stop")

    def test_signal_index_from_packed(self):
        self.assertEqual(NS.PlanHead(4, 438, ("", "", "")).signal_index, 6)
        self.assertEqual(NS.PlanHead(11, 1132, ("", "", "")).signal_index, 0)


class SignalNumbers(unittest.TestCase):
    """Each node's LCOS signals run 0, 1, 2 ... with no gaps or repeats, in board-pin order (owner ruling,
    docs/wiring/README.md): the README's planned heads, with each wired head of wiring.csv in its place."""

    nodes: dict[int, list[tuple[tuple[int, int], int, tuple[str, str]]]]  # node: [(R pin, signal, (mast, role))]

    PLACE = {"single": "S", "top": "T", "bottom": "B"}

    @classmethod
    def setUpClass(cls):
        heads: dict[tuple[str, str], tuple[int, int, tuple[int, int]]] = {}
        for key, h in NS.read_plan(NS.WIRING_README.read_text(encoding="utf-8")).items():
            board, port = h.ports[0].split("-")
            heads[key] = (h.node, h.signal_index, (int(board[2:]), int(port)))
        for w in NS.wiring.read():
            if w.kind == "head":
                board, port = w.pins[0]
                heads[(w.mast, cls.PLACE[w.place])] = (w.node, w.lcos_index, (int(board[2:]), port))
        cls.nodes = {}
        for key, (node, signal, pin) in heads.items():
            cls.nodes.setdefault(node, []).append((pin, signal, key))

    def test_signals_run_from_zero_with_no_gaps_or_repeats(self):
        self.assertTrue(self.nodes)
        for node, rows in self.nodes.items():
            self.assertEqual(sorted(signal for _pin, signal, _key in rows), list(range(len(rows))), f"C{node}")

    def test_signals_follow_board_pin_order(self):
        for node, rows in self.nodes.items():
            self.assertEqual(
                [key for _pin, _signal, key in sorted(rows)],
                [key for _pin, _signal, key in sorted(rows, key=lambda r: r[1])],
                f"C{node}",
            )

    def test_6lb_stays_signal_0(self):
        self.assertIn(((2, 1), 0, ("Mast 6LB", "S")), self.nodes[4])


class Pages(unittest.TestCase):
    pages: dict[str, str]

    @classmethod
    def setUpClass(cls):
        cls.pages = NS.pages(NS.Data())

    def test_rebuild_gives_the_committed_pages(self):
        committed = {p.name: p.read_text(encoding="utf-8") for p in NS.OUT.glob("*.md")}
        self.assertEqual(sorted(committed), sorted(self.pages))
        for name, text in self.pages.items():
            self.assertEqual(committed[name], text, f"{name}: run python3 docs/wiring/scripts/build_lcos_node_pages.py")

    def section(self, page: str, head: str) -> str:
        return self.pages[page].split(f"### {head}\n", 1)[1].split("\n### ", 1)[0]

    def test_wired_head_ports_and_logic(self):
        section = self.section("node_C4.md", "Mast 6LB, single head")
        for line in (
            "| LCOS signal | 0 (UID 32, packed IH432) | wiring.csv |",
            "| Port A (Stop) | 8 (C4-OU2-1) | wiring.csv |",
            "| Port C (Clear) | 10 (C4-OU2-3) | wiring.csv |",
            "| Aligned | Main | lcos_signal_logic.csv |",
        ):
            self.assertIn(line, section)

    def test_2l_t_and_40la_t_light_all_three_lamps(self):
        two = self.section("node_C4.md", "Mast 2L, head T")
        self.assertIn("| Port C (Clear) | plan: 14 (C4-OU2-7) | plan: README.md |", two)
        self.assertIn("| Clear | green | C (Clear) |", two)
        three = self.section("node_C11.md", "Mast 40LA, head T")
        self.assertIn("| Clear | green | C (Clear) |", three)

    def test_unwired_head_shows_its_plan(self):
        section = self.section("node_C4.md", "Mast 2L, head T")
        self.assertIn("| LCOS signal | plan: 2 (UID 34, packed IH434) | plan: README.md |", section)
        self.assertIn("| Port A (Stop) | plan: 16 (C4-OU3-1) | plan: README.md |", section)

    def test_readme_heads_match_masts_csv(self):
        """Every head masts.csv gives a staging mast has a signal on its page (C4's board plan placed Masts 2R and
        6R, docs/wiring/README.md)."""
        unplaced = set()
        for page, text in self.pages.items():
            for section in text.split("\n### ")[1:]:
                head = section.split("\n", 1)[0]
                if "| LCOS signal | - |" in section:
                    unplaced.add((page, head))
        self.assertEqual(unplaced, set())
        self.assertNotIn("Heads with no node yet", self.pages["index.md"])

    def test_aspect_rows_only_what_the_head_lights_and_stop(self):
        bottom = self.section("node_C4.md", "Mast 2L, head B")
        table = bottom.split("**Aspects", 1)[1].splitlines()
        rows = [line.split(" | ", 1)[0] for line in table if line.startswith("| ")]
        self.assertEqual(rows[1:], ["| Diverging Clear", "| Diverging Approach", "| Stop"])

    def test_every_route_names_its_track(self):
        """A plant with no mast facing its points (Switch 39 today) reads the track from the plan run that ends
        at its points; Switch 5's route names Track Brick-Plane and Mast 6R's points."""
        for page, text in self.pages.items():
            self.assertNotIn(", into -;", text, page)
        self.assertIn(
            "Switch 5 Main, into Track Brick-Plane, to Mast 2R;", self.section("node_C4.md", "Mast 6LB, single head")
        )
        self.assertIn("BS Brick-Plane", self.section("node_C4.md", "Mast 6LA, single head"))

    def test_every_node_and_the_index(self):
        self.assertIn("index.md", self.pages)
        self.assertIn("7 masts, 9 heads: 1 wired, 8 planned.", self.pages["node_C4.md"])
        for name in self.pages:
            if name != "index.md":
                self.assertIn(f"]({name})", self.pages["index.md"])


if __name__ == "__main__":
    unittest.main()
