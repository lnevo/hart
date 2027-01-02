from __future__ import annotations

import json
import re
import shutil
import subprocess
import unittest
from unittest import mock

from lcos_head_fixtures import (
    BUMPER,
    MASTS,
    ROOT,
    RULES,
    SNAP,
    TWO,
    head,
    mast,
    snapshot,
)


def _route(dest: str, *needs: str):
    """A route through Switch N (needs "5N", "7R", ...) in that order, one OS block each; to a bumper when `dest`
    starts with Bumper (JMRI holds it at Stop)."""
    t, w = SNAP.Turnout, RULES.Watch
    return RULES.Route(
        dest,
        dest.startswith("Bumper"),
        False,
        tuple(t(f"Switch {n[:-1]}", n[-1]) for n in needs),
        tuple(w(f"BS {n[:-1]}", (f"OS Switch {n[:-1]}",)) for n in needs),
        (),
        None,
    )


class BumperSide(unittest.TestCase):
    """Ruling 14: kept routes split at Switch 5 (Normal clear); on the Normal side Mast A goes on through Switches 7
    and 9 Normal, Bumper X leaves it at Switch 7, Bumper Y at Switch 9, and Mast C does not cross Switch 7."""

    def setUp(self):
        self.a, self.x = _route("Mast A", "5N", "7N", "9N"), _route("Bumper X", "5N", "7R")
        self.y, self.b = _route("Bumper Y", "5N", "7N", "9R"), _route("Mast B", "5R")
        self.c = _route("Mast C", "5N", "9N")

    def test_the_switch_where_each_bumper_route_leaves_the_mast_routes(self):
        kept = [self.a, self.x, self.y, self.b]
        split = RULES.find_split(kept)
        assert split is not None
        self.assertEqual((split.switch, split.clear), ("Switch 5", "N"))
        self.assertEqual(
            BUMPER.leaves(kept, split.switch, split.clear),
            [BUMPER.Leave("Switch 7", "N", ("Bumper X",)), BUMPER.Leave("Switch 9", "N", ("Bumper Y",))],
        )
        own, _, _ = RULES.checks(kept, split)
        added, diffs = RULES.bumper_side_checks(kept, own, split)
        self.assertEqual(
            added,
            [
                RULES.Check("Switch 7", "N", "Approach", "bumper side: Normal clear, Reverse Approach"),
                RULES.Check("Switch 9", "N", "Approach", "bumper side: Normal clear, Reverse Approach"),
            ],
        )
        for r, shown in ((self.x, "Approach"), (self.y, "Approach"), (self.a, "Clear"), (self.b, "Approach")):
            self.assertEqual(RULES.lcos_outcome(r, (), own + added, {}), shown, r.dest)
        self.assertEqual(diffs, [])

    def test_a_route_that_does_not_cross_the_switch_is_a_difference_unless_it_shows_approach_anyway(self):
        kept = [self.a, self.x, self.c, self.b]
        split = RULES.find_split(kept)
        own, _, _ = RULES.checks(kept, split)
        added, diffs = RULES.bumper_side_checks(kept, own, split)
        self.assertEqual([c.name for c in added], ["Switch 7"])
        # Mast C shows Clear and does not cross Switch 7: listed; Mast B is already Approach from Switch 5: not
        self.assertEqual([d["kind"] for d in diffs], ["bumper_side_check"])
        self.assertEqual(
            diffs[0]["text"],
            "LCOS: Switch 7 is checked to show Approach toward Bumper X, so it also "
            "drops this head to Approach toward Mast C while Switch 7 is Reverse; JMRI "
            "does not.",
        )

    def test_no_mast_on_the_clear_side_adds_nothing(self):
        kept = [self.x, self.y, _route("Bumper Z", "5R")]
        split = RULES.find_split(kept)
        assert split is not None
        self.assertEqual(BUMPER.leaves(kept, split.switch, split.clear), [])
        self.assertEqual(RULES.bumper_side_checks(kept, [], split), ([], []))

    def test_no_split_adds_nothing(self):
        self.assertEqual(RULES.bumper_side_checks([self.a, self.x], [], None), ([], []))

    def test_a_switch_already_checked_is_not_checked_twice(self):
        kept = [self.a, self.x, self.b]
        split = RULES.find_split(kept)
        own = [RULES.Check("Switch 7", "N", "Stop")]
        self.assertEqual(RULES.bumper_side_checks(kept, own, split), ([], []))

    def test_a_bumper_route_that_does_not_cross_the_switch_is_not_a_difference(self):
        # Bumper W never leaves Mast A (it names no switch past the split), so the Switch 7 check drops it to Approach
        # while Switch 7 is Reverse; JMRI shows Approach toward a bumper anyway, so it is not listed
        kept = [self.a, self.x, _route("Bumper W", "5N"), self.b]
        split = RULES.find_split(kept)
        own, _, _ = RULES.checks(kept, split)
        added, diffs = RULES.bumper_side_checks(kept, own, split)
        self.assertEqual([c.name for c in added], ["Switch 7"])
        self.assertEqual(diffs, [])

    def test_a_switch_already_checked_the_other_way_stops(self):
        kept = [self.a, self.x, self.b]
        split = RULES.find_split(kept)
        own = [RULES.Check("Switch 7", "R", "Stop")]
        with self.assertRaisesRegex(BUMPER.BumperSideError, "Switch 7 is already checked clear R"):
            RULES.bumper_side_checks(kept, own, split)

    def test_bumper_routes_leaving_one_switch_both_ways_stop(self):
        kept = [
            _route("Mast M", "5N", "6N", "8N"),
            _route("Mast P", "5N", "6R", "8R"),
            _route("Bumper X", "5N", "6N", "8R"),
            _route("Bumper Y", "5N", "6R", "8N"),
        ]
        with self.assertRaisesRegex(BUMPER.BumperSideError, "Switch 8 on both sides"):
            BUMPER.leaves(kept, "Switch 5", "N")

    def test_a_clear_side_that_is_not_n_or_r_stops(self):
        with self.assertRaisesRegex(BUMPER.BumperSideError, "is not N or R"):
            BUMPER.leaves([self.a], "Switch 5", "X")  # type: ignore[arg-type]


class KeptRoutes(unittest.TestCase):
    def route(self, dest: str, need: str):
        return RULES.Route(dest, False, False, (SNAP.Turnout("Switch 1", need),), (), (), None)

    def test_a_tie_keeps_main_on_top_and_diverged_on_the_bottom(self):
        lit = [self.route("A", "N"), self.route("B", "R")]
        m = mast("Mast 2L", "two-searchlight", TWO.format("2L"), "1")
        top, bottom = RULES.heads_of(m)
        self.assertEqual([r.dest for r in RULES.kept_routes(m, top, lit)], ["A"])
        self.assertEqual([r.dest for r in RULES.kept_routes(m, bottom, lit)], ["B"])


class DisabledPairs(unittest.TestCase):
    """A pair stored disabled is no route, except a Digicon mast's: the build disables those on purpose."""

    def doc(self, digicon: frozenset) -> dict:
        snap = snapshot()
        for p in snap["pairs"]:
            if (p["source"], p["dest"]) in (("Mast 8RA", "Mast 24RB"), ("Mast 8RB", "Mast 34R")):
                p["enabled"] = False
        plan = {("Mast 2L", "B"): RULES.PlanHead(4, 435, ("OU3-4", "OU3-5", "OU3-6"))}
        return RULES.build(RULES.Inputs(snap, MASTS, plan, {}, {}, {"BS Switch 1": (4, 2)}, digicon=digicon))

    @staticmethod
    def dests(doc: dict, name: str) -> list[str]:
        return [r["dest"] for r in next(m for m in doc["masts"] if m["mast"] == name)["all"]]

    def test_a_digicon_sources_disabled_pair_is_a_route_with_a_note(self):
        doc = self.doc(frozenset({"Mast 8RA"}))
        self.assertEqual(sorted(self.dests(doc, "Mast 8RA")), ["Mast 24RB", "Mast 32R"])
        m = next(m for m in doc["masts"] if m["mast"] == "Mast 8RA")
        route = next(r for r in m["all"] if r["dest"] == "Mast 24RB")
        self.assertTrue(route["digicon"])
        self.assertEqual(route["aspect_source"], "rule")
        self.assertEqual(
            (route["next_clear"], route["next_stop"]), (None, "Approach")
        )  # Mast 24RB has no pairs: always at Stop
        self.assertIn(
            "Toward Mast 24RB: JMRI runs this pair through signal_coordinator (Digicon), not ABS.", m["notes"]
        )
        self.assertFalse(next(r for r in m["all"] if r["dest"] == "Mast 32R")["digicon"])

    def test_any_other_sources_disabled_pair_is_still_dropped(self):
        doc = self.doc(frozenset({"Mast 8RA"}))
        self.assertEqual(self.dests(doc, "Mast 8RB"), ["Mast 32R"])
        self.assertEqual(self.dests(self.doc(frozenset()), "Mast 8RA"), ["Mast 32R"])


class Setups(unittest.TestCase):
    def test_setup_from_the_lamps_jmri_shows(self):
        self.assertEqual(RULES.setup_of(["red"]).map, {"Stop": "red", "Clear": "red"})
        self.assertEqual(RULES.setup_of([]).type, "STOP/CLEAR")
        ry = RULES.setup_of(["red", "yellow"])
        self.assertEqual((ry.type, ry.wire, ry.shows("Clear")), ("STOP/APPROACH/CLEAR", ["red", "yellow"], "Approach"))
        full = RULES.setup_of(["yellow", "green"])
        self.assertEqual((full.wire, full.shows("Clear")), (["red", "yellow", "green"], "Clear"))

    def test_ports_from_the_device_master_when_no_plan(self):
        dev = {"Head 32R": RULES.wiring.head_text("Node: 14 Signal: 1 | OU: 1 Ports: 4,5,6")}
        doc = RULES.build(RULES.Inputs(snapshot(), MASTS, {}, {}, {}, device_heads=dev))
        one = head(doc, "Mast 32R S")
        self.assertEqual(one["node"], "C14")
        self.assertEqual(
            {k: one["ports"][k] for k in ("from", "signal", "uid", "packed")},
            {"from": "device map", "signal": 1, "uid": 33, "packed": 1433},
        )
        pins = {a: m["pin"] for a, m in one["signal"]["map"].items()}
        self.assertEqual(pins, {"Stop": "C14-OU1-4", "Clear": "C14-OU1-4"})  # JMRI keeps it red
        self.assertEqual(one["signal"]["wire"], ["red", "yellow", "green"])
        self.assertEqual(one["signal"]["free_pins"], ["C14-OU1-5", "C14-OU1-6"])

    def test_head_text_parses_only_a_heads_wiring(self):
        self.assertEqual(
            RULES.wiring.head_text("Node: 14 Signal: 0 | OU: 1 Ports: 1,2,3"),
            RULES.wiring.HeadText(14, 0, ("OU1-1", "OU1-2", "OU1-3")),
        )
        self.assertIsNone(RULES.wiring.head_text("Node: 4 Turnout: 0 | OU: 1 Ports: 1,2"))
        self.assertIsNone(RULES.wiring.head_text(""))


class RepoHeads(unittest.TestCase):
    """The repo's own heads."""

    doc: dict

    @classmethod
    def setUpClass(cls):
        cls.doc = RULES.build(RULES.load_inputs())

    def test_2r_t_and_40la_t(self):
        two, forty = head(self.doc, "Mast 2R T"), head(self.doc, "Mast 40LA T")
        self.assertEqual((two["signal"]["map"]["Clear"]["lamp"], two["signal"]["free_pins"]), ("green", []))
        self.assertEqual(two["signal"]["map"]["Clear"]["pin"], "C4-OU2-7")
        self.assertEqual((forty["signal"]["map"]["Clear"]["lamp"], forty["signal"]["pinned_red"]), ("green", False))
        self.assertEqual((forty["signal"]["map"]["Clear"]["pin"], forty["signal"]["free_pins"]), ("C11-OU2-3", []))

    def test_each_head_is_wired_red_yellow_and_green(self):
        """docs/wiring/README.md: every head has a node and three pins, one per lamp."""
        for h in self.doc["heads"]:
            with self.subTest(head=h["id"]):
                self.assertTrue(h["ports"], "no pins")
                self.assertEqual(h["signal"]["wire"], ["red", "yellow", "green"])
                used = {a["pin"] for a in h["signal"]["map"].values()}
                self.assertEqual(len(used | set(h["signal"]["free_pins"])), 3)

    def test_a_planned_main_level_head_lights_no_lamp_jmri_does_not(self):
        """108R B, 124R B, 126LA B and 126LB T: wired red, yellow and green, the lamps JMRI never lights stay dark."""
        for h in self.doc["heads"]:
            if h["ports"]["from"] == "device map":
                with self.subTest(head=h["id"]):
                    lit = {a["lamp"] for a in h["signal"]["map"].values()}
                    self.assertLessEqual(lit, set(h["signal"]["jmri_lamps"]))

    def test_c4_board_plan(self):
        """2L on OU3-3, OU3-7 and OU3-8 around 2R B; 6R on the new OU5; signals in board order (docs/wiring/README.md)."""

        def pins(head_id: str) -> tuple[int, list[str]]:
            p = head(self.doc, head_id)["ports"]
            return p["signal"], [p[x]["pin"] for x in "ABC" if x in p]

        self.assertEqual(pins("Mast 2L S"), (3, ["C4-OU3-3", "C4-OU3-7", "C4-OU3-8"]))
        self.assertEqual(pins("Mast 6R T"), (7, ["C4-OU5-1", "C4-OU5-2", "C4-OU5-3"]))
        self.assertEqual(pins("Mast 6R B"), (8, ["C4-OU5-4", "C4-OU5-5", "C4-OU5-6"]))
        self.assertEqual(pins("Mast 6LB S"), (0, ["C4-OU2-1", "C4-OU2-2", "C4-OU2-3"]))

    def test_34l_b_stays_red_toward_8la_and_yellow_to_the_bumpers(self):
        # Ruling 13: Switch 13 checked, Stop when Normal (toward 8LA); Switch 23 clear Reverse, so the EH bumper
        # routes are yellow; no case left where JMRI is red and LCOS green.
        h = head(self.doc, "Mast 34L B")
        got = {t["name"]: (t["clear"], t["otherwise"]) for t in h["lcos"]["turnouts"]}
        self.assertEqual((got["Switch 13"], got["Switch 23"]), (("R", "Stop"), ("R", "Approach")))
        self.assertFalse(
            [
                r["dest"]
                for r in h["routes"]
                for c in ("next_clear", "next_stop")
                if r["jmri"][c] and r["jmri"][c]["head"] == "Stop" and r["lcos"][c] == "Clear"
            ]
        )
        self.assertEqual(h["compare"]["less_restrictive"], 0)
        node = next(n for n in self.doc["nodes"] if n["id"] == h["node"])
        self.assertEqual(
            node["compare"]["cases"],
            sum(x["compare"]["cases"] for x in self.doc["heads"] if x["mast"] in node["masts"]),
        )


class UnplacedStagingHeads(unittest.TestCase):
    """check() refuses a lower level head with no node, but the restored 2L and 6R heads until C4's board plan."""

    @staticmethod
    def doc(head_id: str) -> dict:
        head = {"id": head_id, "level": 1, "node": "", "routes": [], "lcos": {"blocks": []}}
        return {"heads": [head], "nodes": [], "masts": []}

    def test_a_staging_head_with_no_node_fails(self):
        self.assertEqual(RULES.check(self.doc("Mast 8RA S")), ["Mast 8RA S: a lower level head with no LCOS node"])

    def test_every_staging_head_has_a_node(self):
        """C4's board plan placed Masts 2L and 6R (docs/wiring/README.md), so no lower level head is exempt."""
        self.assertEqual(RULES.NOT_ON_A_BOARD_YET, frozenset())
        self.assertEqual(RULES.check(self.doc("Mast 2L S")), ["Mast 2L S: a lower level head with no LCOS node"])

    def test_an_exempt_head_is_let_off_and_must_leave_the_set_once_placed(self):
        with mock.patch.object(RULES, "NOT_ON_A_BOARD_YET", frozenset({"Mast 2L S"})):
            self.assertEqual(RULES.check(self.doc("Mast 2L S")), [])
            doc = self.doc("Mast 2L S")
            doc["heads"][0]["node"] = "C4"
            self.assertEqual(RULES.check(doc), ["Mast 2L S: has a node, remove it from NOT_ON_A_BOARD_YET"])


@unittest.skipUnless(shutil.which("node"), "node is not installed")
class SheetColumns(unittest.TestCase):
    """The sheet page's sortCols under node: a column labelled with its lamp ("Clear (yellow)") sorts by its aspect."""

    def test_a_lamp_labelled_column_sorts_as_its_aspect(self):
        page = (ROOT / "www/astro/src/pages/library/lcos-sheets.astro").read_text(encoding="utf-8")
        rank = re.search(r"var RANK = \{[^}]*\};", page)
        sort = re.search(r"function sortCols\(cols\) \{.*?\n      \}\n", page, re.S)
        assert rank and sort
        cols = [{"asp": "Stop"}, {"asp": "Approach"}, {"asp": "Clear (yellow)", "rank": "Clear"}]
        js = (
            rank.group(0)
            + sort.group(0)
            + f"process.stdout.write(JSON.stringify(sortCols({json.dumps(cols)}).map(c => c.asp)));"
        )
        out = subprocess.run([shutil.which("node") or "node", "-e", js], capture_output=True, text=True, check=True)
        self.assertEqual(json.loads(out.stdout), ["Clear (yellow)", "Approach", "Stop"])


if __name__ == "__main__":
    unittest.main()
