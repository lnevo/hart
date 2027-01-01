"""mast_plan: home, intermediate and virtual masts, names, the committed plan: wiki/pipelines/schematic-panels.md"""

from __future__ import annotations

import sys
import tempfile
import unittest
import unittest.mock
from pathlib import Path

sys.path[:0] = [
    str(p / "tools/hartlib/src") for p in Path(__file__).resolve().parents if (p / "tools/hartlib/src").is_dir()
][:1] or sys.exit(f"no tools/hartlib/src above {__file__}")
import hartlib.root  # noqa: E402

hartlib.root.use("jmri/build/schematic/tests", "jmri/build/schematic")
import mast_plan as mp  # noqa: E402
import mast_rule as mr  # noqa: E402
import block_override_rows  # noqa: E402
from map_error import MapError  # noqa: E402
from schematic import mast_routes  # noqa: E402
from schematic import plan_tracks  # noqa: E402
from schematic.block_overrides import split_edges  # noqa: E402
from plugin_needed import skip_or_fail  # noqa: E402
from repo_read_only import RepoReadOnly  # noqa: E402
from mast_plan_fixtures import end, link, node, track  # noqa: E402

CM_PER_SCALE_MILE = 63360 * 2.54 / 87.1


class HomeMasts(unittest.TestCase):
    """mast_plan.home_masts: two heads when a route still diverges inside the interlocking, high from running track."""

    def kinds(self, homes, facing=()):
        patch = unittest.mock.patch.object
        with (
            patch(mr, "masts", lambda *a, **k: [dict(m) for m in homes]),
            patch(mr, "signalled_spurs", lambda found, cp_of: set()),
            patch(mast_routes, "facing_on_route", lambda band, n, p, cps, cm: ["9"] if (n, p) in facing else []),
        ):
            got = mp.home_masts(
                mp.Drawn([("Staging level", {}, {})], {}, [], {"Staging level": 1}, {0: {}}), mp.HomeRules({}), set()
            )
        return [(m["name"], m["kind"], m["heads"]) for m in got]

    def test_kind_from_heads_and_running_track(self):
        homes = [
            dict(name="2L", band=0, node="N1", leg="A", heads=1, running=True),
            dict(name="2R", band=0, node="N1", leg="B", heads=1, running=False),
        ]
        self.assertEqual(self.kinds(homes), [("2L", "one-searchlight", 1), ("2R", "one-low", 1)])
        self.assertEqual(
            self.kinds(homes, facing={("N1", "A"), ("N1", "B")}), [("2L", "two-searchlight", 2), ("2R", "two-low", 2)]
        )
        # two heads from the home rule (facing the points) stay two
        self.assertEqual(self.kinds([dict(homes[1], heads=2)]), [("2R", "two-low", 2)])


# ---------------------------------------------------------------- intermediates


class Intermediates(unittest.TestCase):
    """mast_plan.intermediates: an APB pair at a block boundary inside a running track with at least one end in an
    interlocking, where both blocks hold a train."""

    OS = {"N39": "OS Switch 39", "N37": "OS Switch 37", "N9": "OS Switch 9"}
    SEQ = ["OS Switch 39", "Track K-1", "Track K-2", "OS Switch 37"]
    CM = {"OS Switch 39": 20.0, "Track K-1": 300.0, "Track K-2": 250.0, "OS Switch 37": 30.0, "OS Switch 9": 20.0}
    CPS = {"37": "Princess", "39": "Princess"}

    def bands(self, start_mp=6.5, end_mp=None, on_count=("N39", "N37"), title="Staging level"):
        length = 600.0 / CM_PER_SCALE_MILE
        at = {"N39": start_mp, "N37": start_mp + length if end_mp is None else end_mp}
        band = {
            "nodes": {
                "N39": node("39", {}),
                "N37": node("37", {}),
                "N9": node("9", {}),
                "END": node("", {}, kind="end", sub="bumper"),
            },
            "mp": {n: (n, at[n], 0.0, n) for n in on_count},
        }
        return [(title, band, {})]

    def pairs(self, bands=None, run=None, cm=None, cps=None, main=True, levels=None, running=frozenset()):
        run = run or (("N39", "B"), self.SEQ, ("N37", "A"))
        found = [track("Track K", [run[0], run[2]], (("sw", "39"), ("sw", "37")), main=main)]
        return mp.intermediates(
            mp.Drawn(bands or self.bands(), {}, found, levels or {"Staging level": 1}),
            {0: [run]},
            mp.Blocks({0: {"os": self.OS}}, self.CM if cm is None else cm),
            self.CPS if cps is None else cps,
            set(running),
        )

    def test_a_pair_at_the_boundary_named_from_its_milepost(self):
        west, east = self.pairs()
        m = round(6.5 + 320.0 / CM_PER_SCALE_MILE, 3)
        self.assertEqual(m, 6.673)
        self.assertEqual(
            west,
            dict(
                name="67",
                level=1,
                band=0,
                dir="west",
                protects="Track K-1",
                facing="Track K-2",
                milepost=m,
                start=("N39", "B"),
                end=("N37", "A"),
                to=("N39", "B"),
                toward="39",
                other="37",
                dist=320.0,
                total=600.0,
                cp="Princess",
            ),
        )
        self.assertEqual(
            (east["name"], east["dir"], east["facing"], east["protects"], east["toward"], east["dist"]),
            ("66", "east", "Track K-1", "Track K-2", "37", 280.0),
        )

    def test_west_is_toward_the_lower_milepost_whichever_end_that_is(self):
        west, east = self.pairs(self.bands(start_mp=7.0, end_mp=6.5))
        self.assertEqual(
            (west["name"], west["toward"], west["facing"], west["protects"], west["dist"]),
            ("67", "37", "Track K-1", "Track K-2", 280.0),
        )
        self.assertEqual((east["name"], east["toward"]), ("66", "39"))

    def test_both_blocks_must_hold_a_train(self):
        self.assertEqual(mp.mr.LONG_CM, 150.0)
        self.assertEqual(self.pairs(cm=dict(self.CM, **{"Track K-2": 150.0})), [])
        self.assertEqual(len(self.pairs(cm=dict(self.CM, **{"Track K-2": 150.1}))), 2)

    def test_a_block_with_no_length_stops(self):
        with self.assertRaisesRegex(
            MapError,
            r"no length for block\(s\) \['OS Switch 37', 'OS Switch 39', "
            r"'Track K-2'\]",
        ):
            self.pairs(cm={"Track K-1": 300.0})

    def test_one_interlocking_end_is_enough(self):
        west, east = self.pairs(cps={"39": "Princess"}, main=True)
        self.assertEqual((west["cp"], east["cp"]), ("Princess", "Princess"))  # 37 in none: the other end's
        self.assertEqual(self.pairs(cps={}), [])

    def test_only_on_running_track(self):
        self.assertEqual(self.pairs(cps={"39": "Princess"}, main=False), [])  # a yard track
        self.assertEqual(len(self.pairs(main=False)), 2)  # a long track inside one interlocking
        self.assertEqual(len(self.pairs(cps={"39": "A", "37": "B"}, main=False, running={"Track K"})), 2)

    def test_a_bumper_end_or_a_single_block_has_none(self):
        self.assertEqual(self.pairs(run=(("N39", "B"), self.SEQ[:3], ("END", "x"))), [])
        self.assertEqual(
            self.pairs(run=(("N39", "B"), ["OS Switch 39", "Track K-1", "OS Switch 37"], ("N37", "A"))), []
        )

    def test_a_switch_off_the_milepost_count_stops(self):
        with self.assertRaisesRegex(MapError, r"Track K-1\|Track K-2 cannot be numbered: switch 37 is not on"):
            self.pairs(self.bands(on_count=("N39",)))

    def test_the_line_code_comes_first(self):
        west, east = self.pairs(self.bands(title="Main level"), levels={"Main level": 2})
        self.assertEqual((west["name"], east["name"], west["level"]), ("A67", "A66", 2))

    def test_a_balloon_loop_is_read_from_its_half_1(self):
        # the run from leg C (Loop 2) is turned round: the eastbound mast faces Loop 1, the westbound Loop 2
        cm = {"OS Switch 107": 0.0, "Track 107 Loop 1": 388.0, "Track 107 Loop 2": 388.0}
        band = {"nodes": {"N1": node("107", {})}, "mp": {"N1": ("N1", 8.185, 0.0, "N1")}}
        run = (("N1", "C"), ["Track 107 Loop 2", "Track 107 Loop 1"], ("N1", "B"))
        found = [
            track(
                "Track 107 Loop",
                [("N1", "C"), ("N1", "B")],
                (("sw", "107"), ("sw", "107")),
                main=True,
                loop=True,
                level=2,
            )
        ]
        got = mp.intermediates(
            mp.Drawn([("Main level", band, {})], {}, found, {"Main level": 2}),
            {0: [run]},
            mp.Blocks({0: {"os": {"N1": "OS Switch 107"}}}, cm),
            {"107": "CP 107"},
            set(),
        )
        self.assertEqual(
            {(m["name"], m["dir"], m["facing"], m["protects"]) for m in got},
            {
                ("A83", "west", "Track 107 Loop 2", "Track 107 Loop 1"),
                ("A84", "east", "Track 107 Loop 1", "Track 107 Loop 2"),
            },
        )


# ---------------------------------------------------------------- virtual masts


class Virtual(unittest.TestCase):
    """mast_plan.virtual_masts on Switch 119 (leg A from an open main, B to Switch 101, C a spur to a buffer stop) and
    Switch 101 (B and C spurs to buffer stops); a home mast 120RA enters Switch 119 at A."""

    def bands(self):
        n = {
            "N5": node("119", {"A": "m", "B": "s1", "C": "sp"}),
            "N1": node("101", {"A": "s1", "B": "b1", "C": "b2"}),
            "O": end("m", "open"),
            "E1": end("b1", "bumper"),
            "E2": end("b2", "bumper"),
            "E3": end("sp", "bumper"),
        }
        st = {
            "m": link(("N5", "A"), ("O", "E")),
            "s1": link(("N5", "B"), ("N1", "A")),
            "sp": link(("N5", "C"), ("E3", "E")),
            "b1": link(("N1", "B"), ("E1", "E")),
            "b2": link(("N1", "C"), ("E2", "E")),
        }
        band = {"nodes": n, "strands": st, "R": {"srow": {"b1": 1, "b2": 2, "sp": 3}}}
        return [("Main level", band, {})]

    def drawn(self, way=1):
        return mp.Drawn(self.bands(), {}, [], {"Main level": 2}, {0: {"N5": way, "N1": way}})

    RUNS = {
        0: [
            (("N1", "B"), ["Track 101 Spur 1"], ("E1", "E")),
            (("N1", "C"), ["Track 101 Spur 2"], ("E2", "E")),
            (("N5", "C"), ["Track 119 Spur"], ("E3", "E")),
            (("N5", "B"), ["Track 101-119"], ("N1", "A")),
        ]
    }
    CM = {"Track 101 Spur 1": 80.0, "Track 101 Spur 2": 90.0, "Track 119 Spur": 70.0, "Track 101-119": 50.0}
    HOME = [dict(name="120RA", band=0, node="N5", leg="A")]

    def virtual(self, runs=None, home=None, way=1):
        return mp.virtual_masts(self.drawn(way), self.HOME if home is None else home, runs or self.RUNS, self.CM)

    def test_a_bumper_masts_direction_comes_from_the_given_switch_directions(self):
        self.assertEqual({m["dir"] for m in self.virtual(way=-1)}, {"west"})

    def test_a_bumper_mast_where_a_route_reaches_a_buffer_stop_first(self):
        got = {m["name"]: (m["facing"], m["switch"], m["dir"], m["total"], m["needed_by"]) for m in self.virtual()}
        self.assertEqual(
            got,
            {
                "Bumper 101 Spur 1": ("Track 101 Spur 1", "101", "east", 80.0, ["120RA"]),
                "Bumper 101 Spur 2": ("Track 101 Spur 2", "101", "east", 90.0, ["120RA"]),
                "Bumper 119 Spur": ("Track 119 Spur", "119", "east", 70.0, ["120RA"]),
            },
        )

    def test_bumper_masts_keep_the_lever_plan_order(self):
        self.assertEqual(
            [m["name"] for m in self.virtual()], ["Bumper 101 Spur 1", "Bumper 101 Spur 2", "Bumper 119 Spur"]
        )

    def test_a_facing_block_that_is_not_a_track_stops(self):
        runs = {0: [(("N5", "C"), ["Spur X"], ("E3", "E"))] + self.RUNS[0][:2]}
        with self.assertRaisesRegex(MapError, "buffer stop E3 on 'Main level': .*'Spur X' is not one"):
            mp.virtual_masts(self.drawn(), self.HOME, runs, {**self.CM, "Spur X": 1.0})

    def test_two_buffer_stops_named_from_one_track_stop(self):
        runs = {0: [(("N5", "C"), ["Track 101 Spur 1"], ("E3", "E"))] + self.RUNS[0][:2]}
        with self.assertRaisesRegex(MapError, "two buffer stops would give one bumper mast name: Bumper 101 Spur 1"):
            self.virtual(runs=runs)

    def test_a_route_that_meets_a_visible_mast_needs_none_beyond_it(self):
        home = self.HOME + [dict(name="102L", band=0, node="N1", leg="A")]  # a mast at Switch 101 stops 120RA there
        got = {m["name"]: m["needed_by"] for m in self.virtual(home=home)}
        self.assertEqual(
            got, {"Bumper 101 Spur 1": ["102L"], "Bumper 101 Spur 2": ["102L"], "Bumper 119 Spur": ["120RA"]}
        )

    def test_a_buffer_stop_no_track_from_a_switch_reaches_stops(self):
        runs = {0: [r for r in self.RUNS[0] if r[2][0] != "E3"]}
        with self.assertRaisesRegex(MapError, "end at buffer stop E3 on 'Main level', which no track from a switch"):
            self.virtual(runs=runs)

    def test_a_block_with_no_length_stops(self):
        runs = {0: [(("N5", "C"), ["Track X"], ("E3", "E"))] + self.RUNS[0][:2]}
        with self.assertRaisesRegex(MapError, r"no length for block\(s\) \['Track X'\]"):
            self.virtual(runs=runs)


class SystemNames(unittest.TestCase):
    """mast_plan.virtual_system_names and read_retired: ordinals fixed once given, from each level's thousand."""

    def test_old_names_stay_and_new_ones_take_the_next_ordinal_of_the_level(self):
        old = {"Mast 4LA": "IF$vsm:basic:one-low($1001)", "Mast 12L": "IF$vsm:basic:one-low($1026)"}
        retired = {"Mast 40RB": "IF$vsm:basic:one-low($1030)", "Mast 12L": "IF$vsm:basic:one-low($1026)"}
        got = mp.virtual_system_names(["4LA", "99L"], 1, old, retired)
        self.assertEqual(got, {"4LA": "IF$vsm:basic:one-low($1001)", "99L": "IF$vsm:basic:one-low($1031)"})

    def test_each_level_starts_in_its_own_thousand(self):
        self.assertEqual(
            mp.virtual_system_names(["102RA", "102RB"], 2, {}, {"Mast 4LA": "IF$vsm:basic:one-low($1001)"}),
            {"102RA": "IF$vsm:basic:one-low($2001)", "102RB": "IF$vsm:basic:one-low($2002)"},
        )
        self.assertEqual(mp.virtual_system_names(["206L"], 3, {}, {}), {"206L": "IF$vsm:basic:one-low($3001)"})

    def test_a_mast_being_dropped_may_still_be_in_the_master(self):
        old = {"Mast 10RA": "IF$vsm:basic:one-low($1021)"}
        self.assertEqual(mp.virtual_system_names([], 1, old, {"Mast 10RA": "IF$vsm:basic:one-low($1021)"}), {})

    def test_errors(self):
        r = {"Mast 10RA": "IF$vsm:basic:one-low($1021)"}
        with self.assertRaisesRegex(MapError, "lists Mast 10RA, which the rule places again"):
            mp.virtual_system_names(["10RA"], 1, {}, r)
        with self.assertRaisesRegex(MapError, "gives Mast 10RA another system name"):
            mp.virtual_system_names([], 1, {"Mast 10RA": "IF$vsm:basic:one-low($1030)"}, r)
        with self.assertRaisesRegex(MapError, r"Mast 102RA of level 2 have ordinals outside 2001 to 2999"):
            mp.virtual_system_names(["102RA"], 2, {"Mast 102RA": "IF$vsm:basic:one-low($1040)"}, {})
        with self.assertRaisesRegex(MapError, "level 3 has no virtual mast ordinal left"):
            mp.virtual_system_names(
                ["X"], 3, {"Mast Y": "IF$vsm:basic:one-low($3999)"}, {"Mast Y": "IF$vsm:basic:one-low($3999)"}
            )
        with self.assertRaisesRegex(MapError, "no longer places Mast 104R: add each to retired_virtual_masts.csv"):
            mp.virtual_system_names(
                ["102RA"],
                2,
                {"Mast 102RA": "IF$vsm:basic:one-low($2001)", "Mast 104R": "IF$vsm:basic:one-low($2003)"},
                {},
            )
        with self.assertRaisesRegex(MapError, "'IH:HART:C1:8LC' is not a virtual mast system name"):
            mp.virtual_system_names(["10RA"], 1, {}, {"Mast 8LC": "IH:HART:C1:8LC"})

    def test_read_retired(self):
        with tempfile.TemporaryDirectory() as d:
            path = Path(d) / "retired_virtual_masts.csv"
            path.write_text("mast,system_name,dropped,notes\nMast 8LC,IF$vsm:basic:one-low($1018),2026-11-20,x\n")
            self.assertEqual(mp.read_retired(path), {"Mast 8LC": "IF$vsm:basic:one-low($1018)"})
            for text in (
                "mast,system_name,dropped,notes\nMast 8LC,IF$vsm:basic:one-low($1018),,\n"
                "Mast 8LD,IF$vsm:basic:one-low($1018),,\n",
                "mast,system_name,dropped,notes\nMast 8LC,IH:HART:C1:8LC,,\n",
            ):
                path.write_text(text)
                with self.assertRaisesRegex(MapError, "line \\d+"):
                    mp.read_retired(path)
            path.write_text("mast,system_name\n")
            with self.assertRaisesRegex(MapError, "columns"):
                mp.read_retired(path)
        with self.assertRaisesRegex(MapError, "cannot read"):
            mp.read_retired(Path("/nonexistent/retired.csv"))


class Plan(unittest.TestCase):
    """mast_plan.plan's own checks."""

    BANDS = [("Staging level", {"nodes": {}, "strands": {}}, {})]

    def test_a_band_with_no_block_layer_stops(self):
        with self.assertRaisesRegex(MapError, r"no block layer for band\(s\) \['Staging level'\]"):
            mp.plan(mp.Drawn(self.BANDS, {}, [], {"Staging level": 1}), mp.HomeRules({}), mp.Blocks({}, {}))

    def test_a_name_given_twice_stops(self):
        patch = unittest.mock.patch.object
        with (
            patch(mp, "run_blocks", lambda band, names: []),
            patch(mr, "running_tracks", lambda *a: set()),
            patch(mp, "home_masts", lambda *a, **k: [dict(name="67")]),
            patch(mp, "intermediates", lambda *a: [dict(name="67")]),
            patch(mp, "virtual_masts", lambda *a: []),
            self.assertRaisesRegex(MapError, "mast names given twice: 67"),
        ):
            mp.plan(mp.Drawn(self.BANDS, {}, [], {"Staging level": 1}), mp.HomeRules({}), mp.Blocks({0: {}}, {}))


# ---------------------------------------------------------------- the committed plan


class CommittedPlan(RepoReadOnly, unittest.TestCase):
    """The rules over the committed plan give exactly what the hand lists they replaced held (running_tracks_,
    signalled_spurs_ and split_tracks_main_upper.csv, deleted 2026-11-20), and on the lower level Scale is running
    track."""

    @classmethod
    def setUpClass(cls):
        super().setUpClass()
        import build_device_map as bdm
        import build_layout_le as bl
        from hartlib.layout import railroad

        cls.levels = bdm.LEVELS
        try:
            bands, joined, _corners = bdm.solve()
        except bl.BuildError as exc:
            skip_or_fail(exc, "these data checks")
        rr = railroad.Railroad(bdm.sources(), upto="inputs")
        cls.bands = bands
        cls.found = bdm.named_tracks(bands, joined, rr.plan_overrides.data)
        cls.cp_of = {s: i.name for i in rr.level_control_points for s in i.switches}
        cls.lower_level = plan_tracks.tracks(bands, joined, {1: "H"}, levels={"Lower level": 1})
        plan_tracks.track_names(cls.lower_level)
        cls.lower_level_cp = {s: i.name for i in rr.interlockings if i.level == 1 for s in i.switches}
        cls.splits = block_override_rows.read_overrides(bdm.block_overrides())

    def test_running_track_on_main_and_upper_is_the_old_hand_list(self):
        self.assertEqual(
            mr.running_tracks(self.bands, self.found, self.cp_of),
            set(),
        )

    def test_running_track_on_staging_is_scale(self):
        # the lower level's own rule names its two 5-7 tracks in plan order (plan_tracks.plan_order): East Ext (5B-7A)
        # is 1, Scale (5C-7B) is 2
        self.assertEqual(mr.running_tracks(self.bands, self.lower_level, self.lower_level_cp), {"Track 5-7 2"})

    def test_exit_dwarfs_are_the_old_hand_list(self):
        self.assertEqual(mr.signalled_spurs(self.found, self.cp_of), set())
        self.assertEqual(mr.signalled_spurs(self.lower_level, self.lower_level_cp), set())

    def test_the_owners_block_splits(self):
        self.assertEqual(split_edges(self.found, self.levels, self.splits), {})
        # the lower level's: the Princess balloon, K-2 and K-1 (a level 1 row since step 5 part 1)
        self.assertEqual(set(split_edges(self.lower_level, {"Lower level": 1}, self.splits).values()), {"Track 37-39"})


if __name__ == "__main__":
    unittest.main()
