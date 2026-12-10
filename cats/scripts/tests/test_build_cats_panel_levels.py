"""build_cats_panel.py: the main and upper level bindings and the committed desk (wiki/pipelines/cats-panels.md)."""

from __future__ import annotations

import json
import unittest
import xml.etree.ElementTree as ET
from unittest import mock

from cats_bindings_fixture import B, block, facts, node, plugin_cats, strand
import cats_panel_facts  # noqa: E402  template_by_type looks appearance_templates up here


def level_band():
    """A main level band: a balloon loop from Switch 107 (legs B and C, one schematic track e33 drawn as two halves),
    Switch 109 joined to 107 by e19, crossover 119 (halves 119A and 119B joined C to C by e9), double crossover 225."""

    def s(src, dst, edge, cm=100.0, **kw):
        return dict(strand(src, dst), edge=edge, cm=cm, **kw)

    nodes = {
        "S107": node("107", "T1", {"A": "e19"}, {"B": "e33.0", "C": "e33.1"}),
        "S109": node("109", "T2", {"A": "e18"}, {"B": "e19", "C": "e20"}),
        "X1": node("119A", "T3", {"A": "e16"}, {"B": "e17", "C": "e9"}),
        "X2": node("119B", "T4", {"A": "e7", "C": "e9"}, {"B": "e8"}),
        "D": node("225", "T5", {"A": "e66", "B": "e80"}, {"C": "e71", "D": "e62"}, kind="dx"),
        "turn:e33": node("", "", {}, {0: "e33.0", 1: "e33.1"}, kind="turnR"),
    }
    strands = {
        "e33.0": s(("turn:e33", 0), ("S107", "B"), "e33", loop_half=1, trial="Track 107B-107C #1"),
        "e33.1": s(("turn:e33", 1), ("S107", "C"), "e33", loop_half=2, trial="Track 107B-107C #2"),
        "e19": s(("S107", "A"), ("S109", "B"), "e19", trial="Track 107A-109B"),
        "e9": s(("X1", "C"), ("X2", "C"), "e9", trial="Track 119AC-119BC"),
    }
    return {"nodes": nodes, "strands": strands}


def level_facts(**kw):
    f = facts(
        device=B.DeviceMap(
            blocks={
                "Track 107 Loop 1": block("Track 107B-107C #1"),
                "Track 107 Loop 2": block("Track 107B-107C #2"),
                "Track 107-109": block("Track 107A-109B"),
            }
        )
    )
    f.turnouts = {f"Switch {n}": f"IT:HART:C3:{n}" for n in (107, 109, 119, 225)}
    f.templates = {"Mast 2L": "double", "Mast 4RA": "single"}
    f.mast_system = {
        "Mast 2L": "IF$shsm:basic:two-searchlight(IH438)(IH439)",
        "Mast 4RA": "IF$shsm:basic:one-low(IH436)",
        "Mast 108LA": "IF$shsm:basic:one-low(IH:HART:C3:108LA)",
        "Mast 108LB": "IF$shsm:basic:one-low(IH:HART:C3:108LB)",
        "Mast 108R": "IF$shsm:basic:two-searchlight(IH:HART:C3:108R_Top)(IH:HART:C3:108R_Bottom)",
    }
    row = lambda mast, facing, system, heads: {
        "mast": mast,
        "switch": "107",
        "facing": facing,
        "protects": "OS Switch 107",
        "system_name": system,
        "dir": "east" if mast.endswith("R") else "west",
        "heads": [(h, h) for h in heads],
    }
    f.level_masts = [
        row("Mast 108LA", "Track 107 Loop 1", f.mast_system["Mast 108LA"], ["IH:HART:C3:108LA"]),
        row("Mast 108LB", "Track 107 Loop 2", f.mast_system["Mast 108LB"], ["IH:HART:C3:108LB"]),
        row(
            "Mast 108R", "Track 107-109", f.mast_system["Mast 108R"], ["IH:HART:C3:108R_Top", "IH:HART:C3:108R_Bottom"]
        ),
    ]
    for k, v in kw.items():
        setattr(f, k, v)
    return f


def level_bands():
    return [("Staging level", {"nodes": {}, "strands": {}}, {}), ("Main level", level_band(), {"mast_prefix": "Mast "})]


class LevelSwitches(unittest.TestCase):
    def test_each_switch_and_half_commands_its_internal_turnout_closed_on_leg_b(self):
        out = B.level_switch_bindings(level_bands(), level_facts(), 0)
        self.assertEqual(sorted(out), ["107", "109", "119A", "119B", "225"])
        b = out["119B"]
        self.assertEqual(b["normal"], "B")
        self.assertEqual(
            b["routes"]["B"]["ROUTECOMMAND"],
            {"DECADDR": ":HART:C3:119", "JMRIPREFIX": "IT", "USER_NAME": "Switch 119", "command": "close"},
        )
        self.assertEqual(b["routes"]["C"]["SELECTEDREPORT"]["command"], "throw")
        # a double crossover: one turnout moves its four points, B along the through tracks, C into the X
        self.assertEqual(
            (out["225"]["normal"], out["225"]["routes"]["C"]["ROUTECOMMAND"]["USER_NAME"]), ("B", "Switch 225")
        )

    def test_a_double_crossover_takes_a_block_per_corner_named_by_its_legs(self):
        # corners keyed by band leg, named by the Layout Editor corner each leg reaches
        legs = {"A": "C", "B": "D", "C": "A", "D": "B"}
        out = B.level_switch_bindings(level_bands(), level_facts(), 0, {"225": legs})
        self.assertEqual(
            out["225"]["corners"],
            {
                "A": "OS Switch 225c",
                "B": "OS Switch 225d",
                "C": "OS Switch 225a",
                "D": "OS Switch 225b",
                "X": "OS Switch 225",
            },
        )
        self.assertNotIn("corners", out["109"])
        self.assertNotIn("corners", B.level_switch_bindings(level_bands(), level_facts(), 0)["225"])
        with self.assertRaisesRegex(B.CatsPanelError, "double crossover 225: no corners found"):
            B.level_switch_bindings(level_bands(), level_facts(), 0, {})

    def test_a_switch_binds_the_turnout_tables_xml_holds_and_stops_on_none(self):
        """The desk takes the turnout tables.xml holds for Switch <n>, its device-master row's bean (naming-layers
        step 11): a row swapped to a physical turnout (ADR-028) binds that one; no turnout stops."""
        f = level_facts()
        f.turnouts = dict(f.turnouts, **{"Switch 109": "M2T1300"})
        cmd = B.level_switch_bindings(level_bands(), f, 0)["109"]["routes"]["B"]["ROUTECOMMAND"]
        self.assertEqual(("M2T", "1300"), (cmd["JMRIPREFIX"], cmd["DECADDR"]))
        f.turnouts = {k: v for k, v in f.turnouts.items() if k != "Switch 109"}
        with self.assertRaisesRegex(B.CatsPanelError, "tables.xml has no turnout Switch 109"):
            B.level_switch_bindings(level_bands(), f, 0)

    def test_a_crossover_half_whose_thrown_leg_goes_elsewhere_stops(self):
        bands = level_bands()
        bands[1][1]["strands"]["e9"]["dst"] = ("S109", "C")
        with self.assertRaisesRegex(
            B.CatsPanelError, "switch 119A: a crossover half the plugin pairs with no other half"
        ):
            B.level_switch_bindings(bands, level_facts(), 0)

    def test_a_half_with_an_added_branch_is_still_a_half(self):
        # "119A*": a half with a branch added (the * mark) is checked as a half all the same
        bands = level_bands()
        bands[1][1]["nodes"]["X1"]["label"] = "119A*"
        bands[1][1]["strands"]["e9"]["dst"] = ("S109", "C")
        with self.assertRaisesRegex(
            B.CatsPanelError, r"switch 119A\*: a crossover half the plugin pairs with no other half"
        ):
            B.level_switch_bindings(bands, level_facts(), 0)

    def test_a_half_joined_by_its_leg_b_is_closed_on_leg_c(self):
        # the plan joins 121 and 125's halves leg C to leg B (AnyRail's leg B of T1 and T14 is the diagonal): the
        # half joined by leg B is thrown on B, so one turnout puts both halves on their through tracks closed
        bands = level_bands()
        band = bands[1][1]
        band["nodes"]["X2"] = node("119B", "T4", {"A": "e7", "B": "e9"}, {"C": "e8"})
        band["strands"]["e9"] = dict(strand(("X1", "C"), ("X2", "B")), edge="e9", cm=10.7)
        out = B.level_switch_bindings(bands, level_facts(), 0)
        self.assertEqual((out["119A"]["normal"], out["119B"]["normal"]), ("B", "C"))
        self.assertEqual(out["119B"]["routes"]["C"]["ROUTECOMMAND"]["command"], "close")
        self.assertEqual(out["119B"]["routes"]["B"]["ROUTECOMMAND"]["command"], "throw")

    def test_halves_joined_by_two_tracks_stop_with_the_plugins_reason(self):
        # a run-around between two lettered halves: the plugin pairs them as no crossover, so the build says why
        bands = level_bands()
        band = bands[1][1]
        band["nodes"]["X2"] = node("119B", "T4", {"A": "e7", "B": "e10"}, {"C": "e9"})
        band["strands"]["e10"] = dict(strand(("X1", "B"), ("X2", "B")), edge="e10", cm=10.0)
        with self.assertRaisesRegex(
            B.CatsPanelError, "switch 119A: a crossover half the plugin pairs with no other half.*joined by 2 tracks"
        ):
            B.level_switch_bindings(bands, level_facts(), 0)


class LevelMasts(unittest.TestCase):
    def test_masts_stand_on_their_facing_leg_at_their_switch(self):
        bands = level_bands()
        B.level_signals(bands, level_facts(), 0)
        sig = {s["mast"]: s for s in bands[1][2]["signals"]}
        self.assertEqual(sorted(sig), ["108LA", "108LB", "108R"])
        # the loop halves get their own edges, so each loop mast finds its own half (the plugin's mast_piece)
        self.assertEqual((sig["108LA"]["_edge"], sig["108LB"]["_edge"]), ("e33~1", "e33~2"))
        self.assertEqual(B.placeholder(bands[1][1]["strands"]["e33.1"]), "Track 107B-107C #2")
        self.assertEqual(
            (sig["108R"]["_edge"], sig["108R"]["_toward_node"], sig["108R"]["toward"]), ("e19", "S107", "107")
        )
        self.assertEqual((sig["108LA"]["dir"], sig["108R"]["dir"], sig["108R"]["heads"]), ("west", "east", 2))

    def test_the_direction_is_the_rows_dir_not_the_name(self):
        # 108LA is an L mast (westbound by ADR-005) and 108R an R mast: the row's dir wins over both
        f = level_facts()
        f.level_masts = [dict(r, dir={"west": "east", "east": "west"}[r["dir"]]) for r in f.level_masts]
        bands = level_bands()
        B.level_signals(bands, f, 0)
        sig = {s["mast"]: s["dir"] for s in bands[1][2]["signals"]}
        self.assertEqual(sig, {"108LA": "east", "108LB": "east", "108R": "west"})

    def test_a_loop_whose_edge_is_a_cut_piece_keeps_its_halves_apart(self):
        # a loop drawn from a connector's or helix's piece (e33x): its halves are not read as x/y pieces again
        bands = level_bands()
        for k in ("e33.0", "e33.1"):
            bands[1][1]["strands"][k]["edge"] = "e33x"
        B.level_signals(bands, level_facts(), 0)
        sig = {s["mast"]: s for s in bands[1][2]["signals"]}
        self.assertEqual((sig["108LA"]["_edge"], sig["108LB"]["_edge"]), ("e33x~1", "e33x~2"))
        strands = bands[1][1]["strands"]
        self.assertEqual(
            (B.placeholder(strands["e33.0"]), B.placeholder(strands["e33.1"])),
            ("Track 107B-107C #1", "Track 107B-107C #2"),
        )
        # the plugin's mast_piece takes the pieces whose edge is the mast's, or it plus x or y: one half each
        for mast, half in (("108LA", "e33.0"), ("108LB", "e33.1")):
            e = sig[mast]["_edge"]
            self.assertEqual([k for k, t in strands.items() if t["edge"] in (e, e + "x", e + "y")], [half])

    def test_a_mast_at_no_leg_or_two_stops(self):
        f = level_facts()
        f.level_masts[2] = dict(f.level_masts[2], facing="Track 105-109")
        with self.assertRaisesRegex(B.CatsPanelError, "Mast 108R: Switch 107 has 0 legs on track Track 105-109"):
            B.level_signals(level_bands(), f, 0)

    def test_templates_by_appearance_type_and_the_tables_mast(self):
        bands, f = level_bands(), level_facts()
        B.level_signals(bands, f, 0)
        self.assertEqual(
            B.level_mast_bindings(bands, f, 0),
            {
                "108LA": {"name": "Mast 108LA", "template": "single"},
                "108LB": {"name": "Mast 108LB", "template": "single"},
                "108R": {"name": "Mast 108R", "template": "double"},
            },
        )
        f.mast_system["Mast 108R"] = "IF$shsm:basic:one-low(IH1)"
        with self.assertRaisesRegex(B.CatsPanelError, "Mast 108R: tables.xml has IF.shsm:basic:one-low.IH1."):
            B.level_mast_bindings(bands, f, 0)
        # signal_head_plan.csv's templates win; the stock basic types fall back by head count (one single, two double)
        with mock.patch.object(cats_panel_facts, "appearance_templates", return_value={"one-low": "double"}):
            self.assertEqual(
                B.template_by_type(),
                {"one-low": "double", "one-searchlight": "single", "two-searchlight": "double", "two-low": "double"},
            )
        clash = ValueError("signal_head_plan.csv gives one-low masts two templates, single and double")
        with mock.patch.object(cats_panel_facts, "appearance_templates", side_effect=clash):
            with self.assertRaisesRegex(B.CatsPanelError, "gives one-low masts two templates"):
                B.template_by_type()

    def test_a_level_mast_with_its_own_plan_row_takes_that_template(self):
        """One rule for every level (cats_panel.mast_template): a main or upper mast's own signal_head_plan.csv row
        wins over the template of its appearance type; with neither, the build stops naming the mast and its band."""
        bands, f = level_bands(), level_facts()
        B.level_signals(bands, f, 0)
        f.templates = dict(f.templates, **{"Mast 108R": "triple"})
        got = B.level_mast_bindings(bands, f, 0)
        self.assertEqual(got["108R"], {"name": "Mast 108R", "template": "triple"})
        self.assertEqual(got["108LA"]["template"], "single")  # no row of its own: by its type
        # a type no template covers, and no row of its own
        odd = "IF$shsm:basic:three-odd(IH:HART:C3:108R_Top)"
        f.templates, f.mast_system["Mast 108R"] = {}, odd
        next(r for r in f.level_masts if r["mast"] == "Mast 108R")["system_name"] = odd
        with self.assertRaisesRegex(
            B.CatsPanelError,
            "Mast 108R on Main level: no row of its own and no template for its type three-odd in signal_head_plan.csv",
        ):
            B.level_mast_bindings(bands, f, 0)

    def test_a_row_not_drawn_stops(self):
        bands, f = level_bands(), level_facts()
        B.level_signals(bands, f, 0)
        bands[1][2]["signals"] = [s for s in bands[1][2]["signals"] if s["mast"] != "108LB"]
        with self.assertRaisesRegex(B.CatsPanelError, "main and upper masts not on the desk: Mast 108LB"):
            B.level_mast_bindings(bands, f, 0)


def intermediate_bands(order=None):
    """level_bands with a second balloon loop (e44 at Switch 111) on the same band, its strands in `order`."""
    bands = level_bands()
    band = bands[1][1]
    band["nodes"]["S111"] = node("111", "T6", {"A": "e21"}, {"B": "e44.0", "C": "e44.1"})
    band["nodes"]["turn:e44"] = node("", "", {}, {0: "e44.0", 1: "e44.1"}, kind="turnR")
    band["strands"]["e44.0"] = dict(
        strand(("turn:e44", 0), ("S111", "B"), trial="Track 111B-111C #1"), edge="e44", cm=90.0, loop_half=1
    )
    band["strands"]["e44.1"] = dict(
        strand(("turn:e44", 1), ("S111", "C"), trial="Track 111B-111C #2"), edge="e44", cm=90.0, loop_half=2
    )
    if order is not None:
        band["strands"] = {k: band["strands"][k] for k in order}
    return bands


def intermediate_facts(blocks=None):
    """Facts whose only level masts are APB intermediates A83 and A84 at the e33 loop's turnback (masts.csv
    rows with no switch), as CP 107's are."""
    f = level_facts(
        device=B.DeviceMap(
            blocks=blocks
            or {
                "Track 107 Loop 1": block("Track 107B-107C #1"),
                "Track 107 Loop 2": block("Track 107B-107C #2"),
                "Track 111 Loop 1": block("Track 111B-111C #1"),
                "Track 111 Loop 2": block("Track 111B-111C #2"),
                "Track 107-109": block("Track 107A-109B"),
            }
        )
    )
    row = lambda mast, facing, protects: {
        "mast": mast,
        "switch": "",
        "facing": facing,
        "protects": protects,
        "dir": "west" if int(mast[6:]) % 2 else "east",
        "system_name": f"IF$shsm:basic:one-searchlight(IH:HART:C3:{mast[5:]})",
        "heads": [("h", "h")],
    }
    f.level_masts = [
        row("Mast A83", "Track 107 Loop 2", "Track 107 Loop 1"),
        row("Mast A84", "Track 107 Loop 1", "Track 107 Loop 2"),
    ]
    return f


class IntermediateMasts(unittest.TestCase):
    """APB intermediates (a main or upper masts.csv row with no switch) stand at the turnback where the half they face
    meets the half they protect."""

    def test_they_stand_at_their_turnback_on_their_own_half(self):
        bands = intermediate_bands()
        B.level_signals(bands, intermediate_facts(), 0)
        sig = {s["mast"]: s for s in bands[1][2]["signals"]}
        self.assertEqual(
            {m: (s["_edge"], s["_toward_node"], s["dir"]) for m, s in sig.items()},
            {"A83": ("e33~2", "turn:e33", "west"), "A84": ("e33~1", "turn:e33", "east")},
        )

    def test_the_direction_is_the_rows_dir_not_the_number(self):
        # A83 has an odd number (westbound by the name) and A84 an even one: the rows say the other way
        f = intermediate_facts()
        f.level_masts = [dict(r, dir={"west": "east", "east": "west"}[r["dir"]]) for r in f.level_masts]
        bands = intermediate_bands()
        B.level_signals(bands, f, 0)
        self.assertEqual({s["mast"]: s["dir"] for s in bands[1][2]["signals"]}, {"A83": "east", "A84": "west"})

    def test_only_the_loop_they_stand_on_gets_half_edges(self):
        # the e44 loop at Switch 111 has no mast of its own: its halves keep the plan edge
        bands = intermediate_bands()
        B.level_signals(bands, intermediate_facts(), 0)
        strands = bands[1][1]["strands"]
        self.assertEqual(
            {k: t["edge"] for k, t in strands.items() if t.get("loop_half")},
            {"e33.0": "e33~1", "e33.1": "e33~2", "e44.0": "e44", "e44.1": "e44"},
        )
        self.assertNotIn("plan_edge", strands["e44.0"])

    def test_the_strand_order_does_not_matter(self):
        # the facing block also holds a track away from the turnback (e19): whichever comes first, the mast stands on
        # the piece that meets the half it protects
        blocks = {
            "Track 107 Loop 1": block("Track 107B-107C #1"),
            "Track 107 Loop 2": block("Track 107A-109B", "Track 107B-107C #2"),
            "Track 111 Loop 1": block("Track 111B-111C #1"),
            "Track 111 Loop 2": block("Track 111B-111C #2"),
        }
        keys = list(intermediate_bands()[1][1]["strands"])
        results = []
        for order in (keys, keys[::-1], sorted(keys, key=lambda k: k != "e19")):
            with self.subTest(order=order):
                bands = intermediate_bands(order)
                B.level_signals(bands, intermediate_facts(blocks), 0)
                results.append(
                    (
                        sorted(
                            (s["mast"], s["_edge"], s["_toward_node"], s["edge_cm"]) for s in bands[1][2]["signals"]
                        ),
                        {k: t["edge"] for k, t in bands[1][1]["strands"].items()},
                    )
                )
        self.assertEqual(results[0][0], [("A83", "e33~2", "turn:e33", 100.0), ("A84", "e33~1", "turn:e33", 100.0)])
        for got in results[1:]:
            self.assertEqual(got, results[0])

    def test_a_half_that_meets_the_protected_half_at_no_turnback_stops(self):
        f = intermediate_facts()
        f.level_masts = [dict(f.level_masts[0], protects="Track 111 Loop 1")]
        with self.assertRaisesRegex(
            B.CatsPanelError, "Mast A83: Track 107 Loop 2 meets Track 111 Loop 1 at no turnback"
        ):
            B.level_signals(intermediate_bands(), f, 0)

    def test_a_facing_piece_at_a_level_link_is_passed_over(self):
        # a level link's end (LINK:...) is no node of the band: the piece ending there is not read as a turnback
        bands = intermediate_bands()
        bands[1][1]["strands"]["e50"] = dict(
            strand(("S111", "A"), ("LINK:A1", 0), trial="Track 111A-201A"), edge="e50", cm=40.0
        )
        blocks = {
            "Track 107 Loop 1": block("Track 107B-107C #1"),
            "Track 107 Loop 2": block("Track 111A-201A", "Track 107B-107C #2"),
            "Track 111 Loop 1": block("Track 111B-111C #1"),
            "Track 111 Loop 2": block("Track 111B-111C #2"),
        }
        B.level_signals(bands, intermediate_facts(blocks), 0)
        sig = {s["mast"]: s for s in bands[1][2]["signals"]}
        self.assertEqual((sig["A83"]["_edge"], sig["A83"]["_toward_node"]), ("e33~2", "turn:e33"))

    def test_a_facing_block_on_two_bands_stands_where_it_meets_the_protected_half(self):
        # the facing block is drawn on the main band away from any turnback and on the upper band at the loop's
        # turnback: the main band's piece does not stop the build before the upper band is read
        bands = intermediate_bands()
        main = {
            "nodes": {"S1": node("1", "T1", {}, {}), "END:z": node("", "", {}, {}, kind="end")},
            "strands": {"e50": dict(strand(("S1", "B"), ("END:z", "E"), trial="Track 111A-201A"), edge="e50", cm=40.0)},
        }
        bands = [
            bands[0],
            ("Main level", main, {"mast_prefix": "Mast "}),
            ("Upper level", bands[1][1], {"mast_prefix": "Mast "}),
        ]
        blocks = {
            "Track 107 Loop 1": block("Track 107B-107C #1"),
            "Track 107 Loop 2": block("Track 111A-201A", "Track 107B-107C #2"),
            "Track 111 Loop 1": block("Track 111B-111C #1"),
            "Track 111 Loop 2": block("Track 111B-111C #2"),
        }
        B.level_signals(bands, intermediate_facts(blocks), 0)
        self.assertNotIn("signals", bands[1][2])
        sig = {s["mast"]: s for s in bands[2][2]["signals"]}
        self.assertEqual((sig["A83"]["_edge"], sig["A84"]["_edge"]), ("e33~2", "e33~1"))
        # met at two turnbacks, one per band: ambiguous, so it stops
        two = intermediate_bands()
        bands[1] = ("Main level", two[1][1], {"mast_prefix": "Mast "})
        with self.assertRaisesRegex(B.CatsPanelError, "Mast A83: .* at 2 turnbacks on the desk"):
            B.level_signals(bands, intermediate_facts(blocks), 0)

    def test_a_track_no_band_draws_stops(self):
        f = intermediate_facts()
        f.level_masts = [dict(f.level_masts[0], facing="Track 999")]
        with self.assertRaisesRegex(B.CatsPanelError, "Mast A83: no desk band draws Track 999"):
            B.level_signals(intermediate_bands(), f, 0)


class CommittedMainAndUpper(unittest.TestCase):
    """The committed bindings and desk against the committed tables.xml (every name bound must be in it)."""

    @classmethod
    def setUpClass(cls):
        from hartlib.layout import paths
        from hartlib.layout import tables

        root = tables.read(paths.REPO_TABLES_XML)
        cls.turnouts = {tables.system_name(t): tables.user_name(t) for t in tables.turnouts(root)}
        cls.sensors = {tables.system_name(s): tables.user_name(s) for s in tables.sensors(root)}
        cls.masts = {tables.user_name(m) for m in tables.masts(root)}
        cls.bound = json.loads(B.BINDINGS.read_text(encoding="utf-8"))

    def test_every_bound_name_is_in_the_tables(self):
        for key, e in self.bound["switches"].items():
            for leg in e["routes"].values():
                for pin in leg.values():
                    with self.subTest(switch=key):
                        system = pin["JMRIPREFIX"] + pin["DECADDR"]
                        self.assertEqual(self.turnouts.get(system), pin["USER_NAME"])
        for key, e in self.bound["blocks"].items():
            if "occupied" in e:
                with self.subTest(block=key):
                    pin = e["occupied"]
                    self.assertEqual(self.sensors.get(pin["JMRIPREFIX"] + pin["DECADDR"]), pin["USER_NAME"])
        self.assertLessEqual({e["name"] for e in self.bound["masts"].values()}, self.masts)

    def test_main_and_upper_turnouts_and_masts_are_bound(self):
        level = {
            k: e for k, e in self.bound["switches"].items() if e["routes"]["B"]["ROUTECOMMAND"]["JMRIPREFIX"] == "IT"
        }
        numbers = {B.bdm.base(k) for k in level}
        internal = {
            u.removeprefix("Switch ") for s, u in self.turnouts.items() if s.startswith(B.level_devices.TURNOUT_PREFIX)
        }
        self.assertEqual(numbers, internal)  # double crossover 225 too
        self.assertEqual(len(numbers), 39)  # 121 and 125: one crossover each
        # closed on leg B, but for the crossover halves the plan joins by their leg B: closed on leg C
        self.assertEqual({k for k, e in level.items() if e["normal"] != "B"}, {"121B", "125B"})
        self.assertEqual({e["normal"] for e in level.values()}, {"B", "C"})
        names = {e["name"] for e in self.bound["masts"].values()}
        self.assertLessEqual(B.level_masts.visible_names(levels=(2, 3)), names)
        self.assertEqual(
            len(B.level_masts.visible_names(levels=(2, 3))), 44
        )  # masts.csv main and upper rows, APB intermediates too
        hidden = B.level_masts.names(levels=(2, 3)) - B.level_masts.visible_names(levels=(2, 3))
        self.assertEqual(len(hidden), 24)  # buffer-stop destinations, never on a desk
        self.assertFalse(hidden & names)

    def test_each_helix_track_is_one_block_on_the_desk(self):
        """The plugin joins each helix track drawn on staging and on main or upper logically (SHARED), so a train runs
        from staging to the main and upper levels on the desk, and the join parts no blocks: each
        helix track is one desk block, bound once, to the virtual sensor of its helix block, with its planned
        detector on helix node 41."""
        root = ET.parse(B.OUT).getroot()
        self.assertEqual(len(list(root.iter("SHARED"))), 8)  # two helix tracks and two links, both ends
        at_join = [
            se.find("BLOCK").get("NAME")
            for se in root.iter("SEC_EDGE")
            if se.find("SHARED") is not None and se.find("BLOCK") is not None
        ]
        self.assertEqual(at_join, [])  # no block boundary at the joins
        for name, planned in (("Track Helix Outer", "3101"), ("Track Helix Inner", "3100")):
            with self.subTest(block=name):
                bound = [e for k, e in self.bound["blocks"].items() if e.get("name", k) == name]
                self.assertEqual(len(bound), 1)
                self.assertEqual(bound[0]["occupied"]["USER_NAME"], "BS " + name.removeprefix("Track "))
                self.assertEqual(bound[0]["_planned_occupied"]["DECADDR"], planned)
                self.assertNotIn(name, self.bound["_main_upper_not_on_desk"])
        names = {e.get("name", k) for k, e in self.bound["blocks"].items()}
        self.assertFalse(names & {"Track 131-H1", "Track 131-H2", "Track McKees Rocks", "Track McKeesport"})
        helix = {e.get("name", k) for k, e in self.bound["blocks"].items() if e.get("station") == "Helix"}
        self.assertEqual(helix, {"Track Helix Outer", "Track Helix Inner"})  # "Track <plan name>", the ordinary rule


class LevelSensorsFromTheDeviceMap(unittest.TestCase):
    def test_the_bindings_need_no_level_sensor_in_tables_xml(self):
        """make panels builds the desks before build_layout_le.py adds a new block's sensor to the tables, so the
        desk binds each main and upper block from the device map alone (check_layout_facts.py checks it against
        tables.xml afterwards): the bindings are the same with no main or upper sensor in the tables."""
        import contextlib
        import io

        cats = plugin_cats()
        sheet = B.pd.solved_sheet(B.plugin_modules(B.pd.plugin())[1])
        bands = B.name_loop_halves(sheet.bands)
        F = B.load_facts()
        B.level_signals(bands, F, B.bound_index(bands))
        F.sensors = {u: sn for u, sn in F.sensors.items() if not B.level_devices.is_block_sensor(sn)}
        with contextlib.redirect_stdout(io.StringIO()):
            got = B.bindings(bands, cats, F, B.desk_options(cats, sheet.opts, bands), sheet.opts)
        self.assertEqual(json.dumps(got, indent=1, sort_keys=True) + "\n", B.BINDINGS.read_text(encoding="utf-8"))


if __name__ == "__main__":
    unittest.main()
