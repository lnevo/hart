"""jmri/build/schematic/build_cats_panel.py: how the staging bindings come from the facts, on a tiny made-up band.

The band: Switch 1 (one OS) leads by an unnamed short track to Switch 2's half 2a; Switch 2 is a crossover of two
nodes (2a and 2b, its halves told apart by the named tracks they touch or by elimination); 2b leads through a
turnback to the named half Loop.
"""

from __future__ import annotations

import contextlib
import io
import json
import os
import shutil
import tempfile
import unittest
import xml.etree.ElementTree as ET
from unittest import mock
from pathlib import Path

from cats_bindings_fixture import CHAINS, B, Leg, Switch, block, desk_options, device, facts, fit, named, node
from cats_bindings_fixture import band, plugin_cats, strand


class OsBlocks(unittest.TestCase):
    def test_by_named_track_then_by_elimination(self):
        b = band()
        self.assertEqual(
            B.os_blocks(b, facts(), named(b)), {"N1": "OS Switch 1", "N2a": "OS Switch 2a", "N2b": "OS Switch 2b"}
        )
        b["strands"]["e"]["name"] = ""  # 2b touches no named track of its row: the row left over
        b["strands"]["e"]["dst"] = ("END:e", "E")
        self.assertEqual(B.os_blocks(b, facts(), named(b))["N2b"], "OS Switch 2b")

    def test_two_nodes_on_one_row_stop(self):
        b = band()
        b["strands"]["e"]["name"] = "Main"  # both halves touch Track Main
        with self.assertRaisesRegex(B.CatsPanelError, "would both be OS Switch 2a"):
            B.os_blocks(b, facts(), named(b))

    def test_a_switch_not_in_the_facts_stops(self):
        b = band()
        b["nodes"]["N1"]["label"] = "9"
        with self.assertRaisesRegex(B.CatsPanelError, "not in switches.csv"):
            B.os_blocks(b, facts(), named(b))


class Dest(unittest.TestCase):
    def test_named_track_next_switch_and_through_a_turnback(self):
        b = band()
        os_of = B.os_blocks(b, facts(), named(b))
        self.assertEqual(B.dest(b, os_of, "N1", "C", None, named(b)), "Track Yard")
        self.assertEqual(B.dest(b, os_of, "N1", "B", None, named(b)), "OS Switch 2a")
        self.assertEqual(B.dest(b, os_of, "N2b", "A", None, named(b)), "Track Loop")

    def test_a_track_to_nowhere_stops(self):
        b = band()
        os_of = B.os_blocks(b, facts(), named(b))
        b["strands"]["loop1"]["name"] = ""
        with self.assertRaisesRegex(B.CatsPanelError, "reaches no named track or switch"):
            B.dest(b, os_of, "N2b", "A", None, named(b))

    def test_a_turnback_loop_stops_instead_of_hanging(self):
        b = band()
        os_of = B.os_blocks(b, facts(), named(b))
        b["strands"]["loop1"] = strand(("turn", 1), ("turn", 0))
        b["nodes"]["turn"]["outs"] = {0: "loop0", 1: "loop1"}
        with self.assertRaises(B.CatsPanelError):
            B.dest(b, os_of, "N2b", "A", None, named(b))


class Switches(unittest.TestCase):
    def test_routes_by_closed_and_thrown_leg(self):
        b = band()
        out = B.switch_bindings(b, facts(), B.os_blocks(b, facts(), named(b)), named(b))
        self.assertEqual(set(out), {"1", "2/2a", "2/2b"})
        one = out["1"]  # closed leg OS Switch 2a is leg B
        self.assertEqual((one["block"], one["normal"]), ("OS Switch 1", "B"))
        self.assertEqual(one["routes"]["B"]["ROUTECOMMAND"]["command"], "close")
        self.assertEqual(one["routes"]["C"]["SELECTEDREPORT"]["command"], "throw")
        self.assertEqual(out["2/2a"]["normal"], "C")  # CATS inverted: normal is the thrown leg
        self.assertEqual((out["2/2a"]["label"], out["2/2b"]["label"]), ("2A", "2B"))  # crossover halves lettered
        self.assertNotIn("label", out["1"])

    def test_a_crossover_half_is_lettered_by_its_id_not_its_name(self):
        # the letters are the crossover_half rows', by the half's OS block ID: an owner's name for
        # the half (OS Barn West, OS X) changes no label, and its plate is its number and letter
        letters = {("1", "os:7:A-13C"): "a", ("1", "os:7:A-5B"): "b"}
        for a, b in (
            ("OS Switch 7", "OS Switch 7b"),
            ("OS Barn West", "OS Switch 7b"),
            ("OS Switch 7", "OS X"),
            ("OS Switch 7b", "OS Switch 7a"),
        ):  # names swapped: label and plate still by the ID
            sw = Switch(
                7, "1", "TO7", False, 7, True, (Leg(a, "Track A", b, "os:7:A-13C"), Leg(b, "Track B", a, "os:7:A-5B"))
            )
            with self.subTest(names=(a, b)):
                self.assertEqual([B.half_label(sw, leg, letters) for leg in sw.legs], ["7A", "7B"])
                plates = B.os_plates(facts(switches={7: sw}, half_letters=letters))
                self.assertEqual((plates[a], plates[b]), ("7" if a == "OS Switch 7" else "7a", "7b"))
                self.assertEqual(
                    [plates[a][-1:].upper(), plates[b][-1:].upper()], ["7" if a == "OS Switch 7" else "A", "B"]
                )
        sw = Switch(
            7,
            "1",
            "TO7",
            False,
            7,
            True,
            (
                Leg("OS Barn West", "Track A", "OS Switch 7b", "os:7:A-13C"),
                Leg("OS Switch 7b", "Track B", "OS Barn West", "os:7:A-5B"),
            ),
        )
        self.assertEqual(
            B.os_plates(facts(switches={7: sw}, half_letters=letters)), {"OS Barn West": "7a", "OS Switch 7b": "7b"}
        )
        with self.assertRaisesRegex(B.CatsPanelError, "no crossover_half row"):
            B.half_label(sw, sw.legs[0], {("1", "os:7:A-5B"): "b"})
        one = Switch(19, "1", "TO19", False, 19, True, (Leg("OS South 19", "Track A", "Track B", "os:19"),))
        self.assertEqual(B.os_plates(facts(switches={19: one})), {"OS South 19": "19"})  # a renamed OS block

    def test_fit_comes_from_the_window(self):
        o = desk_options()
        self.assertEqual((o["window"], o["fit"]), ((1920, 1032), (63, 31)))  # (1920 - 20) // 30, (1032 - 100) // 30
        with self.assertRaisesRegex(B.CatsPanelError, "no cats_window"):
            B.desk_options(plugin_cats(), {}, [])
        with self.assertRaisesRegex(B.CatsPanelError, 'the desks need "one"'):
            B.desk_options(plugin_cats(), {"cats_window": [1920, 1032], "cats_helix_blocks": "apart"}, [])

    def test_legs_disagreeing_with_the_switch_facts_stop(self):
        f = facts()
        f.switches[1] = Switch(1, "1", "TO1", False, 1, True, (Leg("OS Switch 1", "Track Main", "Track Yard"),))
        b = band()
        with self.assertRaisesRegex(B.CatsPanelError, "switches.csv says"):
            B.switch_bindings(b, f, B.os_blocks(b, f, named(b)), named(b))


class StagingTracks(unittest.TestCase):
    def test_a_track_of_one_block_is_that_block(self):
        self.assertEqual(B.StagingTracks(CHAINS).block_between("TO3", "TO2", "t"), "Track Main")

    def test_no_track_two_tracks_or_a_bumper_stop(self):
        tracks = B.StagingTracks(CHAINS)
        with self.assertRaisesRegex(B.CatsPanelError, "no staging tracks join TO2 and TO9"):
            tracks.block_between("TO2", "TO9", "t")
        with self.assertRaisesRegex(B.CatsPanelError, "no staging tracks join"):
            tracks.block_between("TO1", "END", "t")  # a track to a bumper joins no two switches
        twice = B.StagingTracks(CHAINS + [{"ends": [("TO2", "C"), ("TO1", "D")], "blocks": ["X"]}])
        with self.assertRaisesRegex(B.CatsPanelError, "2 staging tracks join"):
            twice.block_between("TO1", "TO2", "t")

    def test_a_track_of_several_blocks_stops(self):
        # one desk cell takes one block: the device map must give the track to the block its gap leaves it in
        with self.assertRaisesRegex(B.CatsPanelError, "holds blocks OS Switch 1, OS Switch 2a; give it to the one"):
            B.StagingTracks(CHAINS).block_between("TO1", "TO2", "t")

    def test_the_35_37_track_is_its_own_part_block_on_the_staging_track(self):
        # the gap is at Switch 37's points: the whole track is Track 35-37, a part of OS Switch
        # 35a and a JMRI block of its own
        try:  # the staging tracks need the plugin's solve: skipped without it, as the --check scripts
            B.pd.plugin()
        except B.pd.PluginMissing as exc:
            if os.environ.get("SCHEMATIC_REQUIRED") == "1":
                raise
            self.skipTest(f"schematic-maps plugin not available: {exc}")
        tracks = B.StagingTracks(B.staging_tracks())
        self.assertEqual(tracks.block_between("TOR36", "TO113", "t"), "Track 35-37")


class Blocks(unittest.TestCase):
    def test_jmri_blocks_and_the_short_track_rule(self):
        b = band()
        names = {("os", "b0:N1"): "OS Switch 1", ("track", "b0:w"): "West", ("track", "b0:s12"): "1-2"}
        with self.assertRaisesRegex(B.CatsPanelError, "block 1-2: .* holds blocks OS Switch 1, OS Switch 2a"):
            B.block_bindings(b, facts(), names, named(b))  # the staging track holds two blocks
        F = facts()
        F.layout = B.StagingTracks([{"ends": [("TO1", "C"), ("TO2", "A")], "blocks": ["OS Switch 1"]}])
        out = B.block_bindings(b, F, names, named(b))
        self.assertNotIn("name", out["OS Switch 1"])
        self.assertEqual(out["OS Switch 1"]["occupied"]["USER_NAME"], "BS OS Switch 1")
        self.assertEqual(out["West"]["name"], "Track West")
        self.assertEqual(out["1-2"], {"name": "OS Switch 1"})

    def test_a_jmri_block_with_no_detector_stops(self):
        """No staging block is bound by name alone any more (the helix tracks have their detectors): a
        block JMRI holds with no sensor stops the build rather than draw a block that never shows occupied."""
        F = facts()
        F.occupancy.pop("Track West")
        with self.assertRaisesRegex(B.CatsPanelError, "block West: no JMRI block West or Track West"):
            B.block_bindings(band(), F, {("track", "b0:w"): "West"}, named(band()))

    def test_a_helix_track_takes_its_helix_block(self):
        helix = {"Helix Inner": "Track Helix Inner"}
        self.assertEqual(B.track_block("Helix Inner", helix), "Track Helix Inner")
        self.assertEqual(B.track_block("K-2", helix), "Track K-2")
        b = {"strands": {"h": {"name": "Helix Inner"}, "k": {"name": "K-2"}}}
        self.assertEqual(
            B.helix_block(("track", "b0:h"), {"Helix Inner": {"block": "Track Helix Inner"}}, named(b)),
            "Track Helix Inner",
        )
        self.assertIsNone(B.helix_block(("track", "b0:k"), {"Helix Inner": {"block": "Track Helix Inner"}}, named(b)))
        self.assertIsNone(B.helix_block(("os", "b0:N1"), {}, named(b)))

    def test_a_block_with_no_jmri_block_that_is_no_short_track_stops(self):
        b = band()
        for names in (
            {("track", "b0:m"): "Mainline"},  # named track, not in JMRI
            {("track", "b0:loop0"): "2-turn"},  # unnamed, but not between two switches
            {("os", "b0:N1"): "OS 1"},
        ):  # an OS block JMRI does not have
            with self.subTest(names=names):
                b["strands"]["m"]["name"] = "Mainline"
                with self.assertRaisesRegex(B.CatsPanelError, "not a short unnamed track between two switches"):
                    B.block_bindings(b, facts(), names, named(b))


class Masts(unittest.TestCase):
    def test_drawn_masts_once_each(self):
        sig = {"mast": "1L", "kind": "field"}
        opts = {"mast_prefix": "Mast ", "signals": [sig, {"mast": "9V", "kind": "virtual"}]}
        self.assertEqual(B.mast_bindings(opts, facts()), {"1L": {"name": "Mast 1L", "template": "single"}})
        with self.assertRaisesRegex(B.CatsPanelError, "listed twice"):
            B.mast_bindings(dict(opts, signals=[sig, dict(sig)]), facts())
        with self.assertRaisesRegex(B.CatsPanelError, "not a JMRI mast"):
            B.mast_bindings(dict(opts, signals=[{"mast": "2R", "kind": "planned"}]), facts())


class StubCats:
    """The plugin's label_of, for the main and upper naming."""

    @staticmethod
    def label_of(bands, key):
        tag, n = key[1].split(":", 1)
        return bands[int(tag[1:])][1]["nodes"][n].get("label") or ""


def dark_bands():
    nodes = {
        "A": node("101A", "", {}, {}),
        "B": node("101B", "", {}, {}),
        "C": node("103A", "", {}, {}),
        "END": node("", "", {}, {}, kind="end"),
    }
    strands = {
        "e24": dict(strand(("B", "C"), ("END", "E"), trial="Track 101BC-end"), edge="e24"),
        "e34x": dict(strand(("A", "B"), ("END", "E"), trial="Track 101AB-end #1"), edge="e34x"),
        "e99": dict(strand(("A", "B"), ("END", "E"), trial="Track 101AB-end #3"), edge="e99"),
        "e77": dict(strand(("A", "C"), ("B", "C"), trial="Track 101AC-101BC"), edge="e77"),
    }
    return [
        ("Staging level", {"nodes": {}, "strands": {}}, {}),
        ("Main level", {"nodes": nodes, "strands": strands}, {}),
    ]


class MainAndUpper(unittest.TestCase):
    def test_os_blocks_take_the_switch_number_and_a_merge_the_lowest(self):
        f, log = facts(device=device()), []
        self.assertEqual(
            B.device_name(dark_bands(), StubCats, [("os", "b1:A"), ("os", "b1:B")], f, log), "OS Switch 101"
        )
        self.assertEqual(log, [])
        self.assertEqual(
            B.device_name(dark_bands(), StubCats, [("os", "b1:C"), ("os", "b1:A")], f, log), "OS Switch 101"
        )
        self.assertIn("switches 101, 103 share one OS block", log[0])

    def test_tracks_take_the_device_map_row_holding_their_schematic_tracks(self):
        f = facts(device=device())
        self.assertEqual(B.device_name(dark_bands(), StubCats, [("track", "b1:e24")], f, []), "Track 101-111")
        self.assertEqual(B.device_name(dark_bands(), StubCats, [("track", "b1:e34x")], f, []), "Track 135-H1")
        with self.assertRaisesRegex(B.CatsPanelError, "in no device map block rows"):
            B.device_name(dark_bands(), StubCats, [("track", "b1:e99")], f, [])

    def test_the_track_between_crossover_halves_is_the_crossovers_os_block(self):
        f = facts(device=device())  # e77 joins 101A and 101B and is in no device map row
        self.assertEqual(B.device_name(dark_bands(), StubCats, [("track", "b1:e77")], f, []), "OS Switch 101")

    def test_virtual_and_planned_detectors(self):
        f = facts(device=device())
        self.assertEqual(
            B.virtual_sensor("OS Switch 101", f)["occupied"],
            {"DECADDR": ":HART:C3:B:OS101", "JMRIPREFIX": "IS", "USER_NAME": "BS Switch 101", "command": "close"},
        )
        self.assertEqual(
            B.virtual_sensor("Track 101-111", f)["unoccupied"],
            {"DECADDR": ":HART:C3:B:101-111", "JMRIPREFIX": "IS", "command": "throw"},
        )
        self.assertEqual(
            B.planned_sensor("OS Switch 101", f)["occupied"],
            {"DECADDR": "3300", "JMRIPREFIX": "M2S", "USER_NAME": "BS Switch 101", "command": "close"},
        )
        self.assertEqual(
            B.planned_sensor("Track 101-111", f)["unoccupied"],
            {"DECADDR": "3306", "JMRIPREFIX": "M2S", "command": "throw"},
        )
        self.assertIsNotNone(B.virtual_sensor("OS Switch 103", f))  # a virtual sensor, no detector planned
        self.assertIsNone(B.planned_sensor("OS Switch 103", f))
        self.assertIsNone(B.virtual_sensor("OS Switch 225", f))  # not a device map block

    def test_the_device_map_reads_blocks_and_detectors(self):
        dm = B.load_device_map()
        occ = dm.occupancy
        self.assertEqual(set(occ), set(dm.blocks))  # one per block
        self.assertEqual(
            len(occ), 103
        )  # Track 227-241 two blocks (APB B92/B93); six crossover halves b; the 25 links are parts
        self.assertTrue(all(occ[b].user_name == B.bdm.occupancy_user(b) for b in dm.blocks))
        self.assertTrue(all(occ[b].jmri_name == B.bdm.block_sensor(b) for b in dm.blocks))
        planned = {r.user_name: r.system_name for r in occ.values() if r.system_name}
        self.assertEqual(len(planned), 50)  # 227-241 2 on Block 41-4; 14 planned for LCOS slots
        self.assertTrue(all(v.startswith("M2S") for v in planned.values()))
        # Loop 2 and 225's corners b to d are planned detectors (lcos-standard-build)
        self.assertLessEqual({"BS 107 Loop 2", "BS Switch 225b", "BS Switch 225c", "BS Switch 225d"}, set(planned))
        self.assertEqual(dm.blocks["Track 107-109"].trial, {"Track 107A-109B"})

    def test_a_block_missing_from_the_desk_is_checked_on_the_drawing(self):
        class FakeP:
            def __init__(self, blocks):
                self.blocks = blocks

            def find(self, k):
                return ("os", "b1:A") if k == ("track", "b1:e24") else k

        bands = dark_bands()
        bands[1][1]["strands"]["e28"] = dict(
            strand(("A", "C"), ("C", "A"), trial="Track 101AC-103AA"), edge="e28", cm=3.4
        )
        bands[1][1]["strands"]["e24"]["cm"] = 398.1
        row = block
        self.assertEqual(
            B.inside_os(bands, FakeP({}), 0, "Track 101-103", row("Track 101AC-103AA").trial),
            "inside its switches' OS blocks on the desk (3.4 cm, too short at one cell per grid unit for a block)",
        )
        # a track key joined to an OS block counts as inside it; a long one says why it has no block
        bands[1][1]["strands"]["e24"] = dict(
            strand(("B", "C"), ("C", "B"), trial="Track 101BC-103AB"), edge="e24", cm=398.1
        )
        self.assertIn(
            "398.1 cm, too short at one cell per grid unit",
            B.inside_os(bands, FakeP({("track", "b1:e24"): None}), 0, "Track 101-111", row("Track 101BC-103AB").trial),
        )
        with self.assertRaisesRegex(B.CatsPanelError, "Track X: its schematic track e28 is a desk block"):
            B.inside_os(bands, FakeP({("track", "b1:e28"): None}), 0, "Track X", row("Track 101AC-103AA").trial)
        with self.assertRaisesRegex(
            B.CatsPanelError, "Track Y: its schematic track e99 has no desk block and does not run between switches"
        ):
            B.inside_os(bands, FakeP({}), 0, "Track Y", row("Track 101AB-end #3").trial)  # e99 ends at a bumper
        with self.assertRaisesRegex(B.CatsPanelError, "Track Z: the device map's tracks .* are not all drawn"):
            B.inside_os(bands, FakeP({}), 0, "Track Z", row("Track 101AC-103AA", "Track 500A-501A").trial)

    def test_staging_and_dark_blocks_never_take_one_name(self):
        B.check_apart({"West": {"name": "Track West"}}, {"OS 101": {"name": "OS Switch 101"}})
        with self.assertRaisesRegex(B.CatsPanelError, "share panel names West"):
            B.check_apart({"West": {}}, {"West": {"name": "Track 1-2"}})
        with self.assertRaisesRegex(B.CatsPanelError, "would both be Track West"):
            B.check_apart({"West": {"name": "Track West"}}, {"1-2": {"name": "Track West"}})

    def test_the_loop_halves_and_225s_corners_on_the_desk(self):
        """The committed bindings: the 107 Loop is two dark desk blocks, each on a planned detector; double crossover
        225 is a desk block per corner on its corner's detector, as in the Layout Editor, and the
        middle of its X, OS Switch 225, has no detector."""
        got = json.loads(B.BINDINGS.read_text(encoding="utf-8"))
        loop = {e["name"]: e for e in got["blocks"].values() if "107 Loop" in e.get("name", "")}
        self.assertEqual(
            {
                k: (
                    v["occupied"]["JMRIPREFIX"] + v["occupied"]["DECADDR"],
                    v["occupied"]["USER_NAME"],
                    v.get("_planned_occupied", {}).get("JMRIPREFIX"),
                )
                for k, v in loop.items()
            },
            {
                "Track 107 Loop 1": ("IS:HART:C3:B:107_Loop_1", "BS 107 Loop 1", "M2S"),
                "Track 107 Loop 2": ("IS:HART:C3:B:107_Loop_2", "BS 107 Loop 2", "M2S"),
            },
        )
        x225 = {e.get("name", k): e for k, e in got["blocks"].items() if e.get("name", k).startswith("OS Switch 225")}
        self.assertEqual(
            {k: e.get("occupied", {}).get("USER_NAME") for k, e in x225.items()},
            {"OS Switch 225": None, **{f"OS Switch 225{c}": f"BS Switch 225{c}" for c in "abcd"}},
        )
        self.assertEqual(
            {k: "_planned_occupied" in e for k, e in x225.items()},
            {"OS Switch 225": False, **{f"OS Switch 225{c}": True for c in "abcd"}},
        )
        self.assertFalse([k for k in got["_main_upper_not_on_desk"] if k.startswith("OS Switch 225")])

    def test_main_and_upper_are_ctc(self):
        # CTC: CATS holds their signals and releases them
        self.assertEqual(B.MAIN_UPPER_DISCIPLINE, "CTC")

    def test_label_clashes_stop_the_desk(self):
        log = [
            "label 'S-1' at (4, 5) UPCENT crosses 1 track lines, signals or labels",
            "no room for label 'K-2'",
            "Main level: grid column -9 is not widened (a one-row slope from switch to switch crosses it), so ...",
            "mast 130LB: its gap moved 1 cell(s) along track e75",
        ]
        self.assertEqual(B.label_clashes(log), log[:2])

    def test_desk_preferences(self):
        """The desks' window (the layout hosts' 1920 x 1080 screen less a 48 px taskbar, derived
        from host_screen as the Layout Editor panel's is), one cell per grid unit, each helix track one block over
        both bands and the tighter rows between bands are the page's CATS
        preferences, which the plugin reads."""
        page = B.pd.page_prefs().read()
        keys = ("cats_cells_per_unit", "cats_helix_blocks", "cats_band_gap", "cats_title_gap")
        self.assertEqual(
            {k: page[k] for k in keys},
            {"cats_cells_per_unit": 1, "cats_helix_blocks": "one", "cats_band_gap": 1, "cats_title_gap": 0},
        )
        self.assertEqual(page["host_screen"], {"size": [1920, 1080], "taskbar": 48})
        self.assertNotIn("cats_window", page)  # derived, never written: host_screen is the one source
        s = B.pd.solved_sheet(B.plugin_modules(B.pd.plugin())[1])
        self.assertEqual((s.opts["cats_window"], s.opts["le_window"]), ([1920, 1032], [1920, 1032]))

    def test_every_main_and_upper_desk_block_reports_its_virtual_sensor(self):
        """Every desk block of main and upper is bound to its block's virtual sensor, which tables.xml holds under
        that name; only the middle of 225's X, a desk-only block, stays dark."""
        got = json.loads(B.BINDINGS.read_text(encoding="utf-8"))
        dm = B.load_device_map()
        sensors = B.railroad.read_tables(B.paths.TABLES_XML).sensors
        level = {
            e.get("name", k): e
            for k, e in got["blocks"].items()
            if e.get("name", k) in dm.blocks or e.get("name", k) == "OS Switch 225"
        }
        self.assertGreater(len(level), 90)  # the links are parts since step 5 part 2: not device map blocks
        for name, e in sorted(level.items()):
            with self.subTest(block=name):
                if name == "OS Switch 225":
                    self.assertNotIn("occupied", e)
                    continue
                occ = e["occupied"]
                self.assertEqual(occ["JMRIPREFIX"] + occ["DECADDR"], B.bdm.block_sensor(name))
                self.assertEqual(sensors.get(occ["USER_NAME"]), B.bdm.block_sensor(name))


class Header(unittest.TestCase):
    def doc(self, *labels):
        root = ET.Element("DOCUMENT", VERSION="3.1")
        ET.SubElement(root, "FONTDEFINITION", FONTKEY="FONT_TITLE", FONTSIZE="13")
        ET.SubElement(root, "COMPRESSIONTAG")
        ET.SubElement(root, "ROWWRAPTAG")
        tp = ET.SubElement(root, "TRACKPLAN")
        for x, text in labels:
            sec = ET.SubElement(tp, "SECTION", X=str(x), Y="1")
            ET.SubElement(sec, "SEC_NAME", LOC_NAME="LOWLEFT", NAME=text, FONT_NAME="FONT_TITLE")
        ET.SubElement(ET.SubElement(tp, "SECTION", X="5", Y="3"), "SEC_EDGE", EDGE="LEFT").append(
            ET.Element("BLOCK", NAME="Track X", DISCIPLINE="CTC")
        )
        return root

    def test_the_frozen_header_in_the_live_order_and_the_abs_plate(self):
        grid, frozen = B.Grid(plugin_cats(), fit()), B.frozen_header()
        out = ET.fromstring(B.dress(grid, self.doc((2, "STAGING")), frozen, "ABS").split("\n", 1)[1])
        tags = [el.tag for el in out]
        self.assertEqual(sorted(set(tags), key=tags.index), [t for t in B.ORDER if t in tags])
        fonts = {el.get("FONTKEY"): el.get("FONTSIZE") for el in out.findall("FONTDEFINITION")}
        self.assertEqual((len(fonts), fonts["FONT_TITLE"]), (12, "13"))  # the plugin's own font kept
        words = {n.get("NAME") for n in out.iter("SEC_NAME")}
        self.assertIn("ABS DIGICON", words)
        self.assertTrue(any(w.startswith("DS-ABS ") for w in words))
        self.assertEqual({b.get("DISCIPLINE") for b in out.iter("BLOCK")}, {"ABS"})
        self.assertEqual(out.find("OPERATIONS").get("CONNECT"), "false")

    def test_header_tags_replace_the_plugins_only_when_the_header_has_them(self):
        grid = B.Grid(plugin_cats(), fit())
        header, plate = B.frozen_header()
        doc = self.doc((2, "STAGING"))
        doc.insert(1, ET.Element("COLORDEFINITION", COLORKEY="PLUGIN"))
        no_colours = [el for el in header if el.tag != "COLORDEFINITION"]
        out = ET.fromstring(B.dress(grid, doc, B.Frozen(no_colours, plate), "CTC").split("\n", 1)[1])
        self.assertEqual([c.get("COLORKEY") for c in out.findall("COLORDEFINITION")], ["PLUGIN"])
        out = ET.fromstring(B.dress(grid, self.doc((2, "S")), B.Frozen(header, plate), "CTC").split("\n", 1)[1])
        self.assertNotIn("PLUGIN", [c.get("COLORKEY") for c in out.findall("COLORDEFINITION")])
        odd = self.doc((2, "STAGING"))
        odd.insert(1, ET.Element("MYSTERY"))
        with self.assertRaisesRegex(B.CatsPanelError, "elements MYSTERY, which ORDER does not place"):
            B.dress(grid, odd, B.Frozen(header, plate), "CTC")

    def test_a_header_without_signal_templates_or_jmri_names_stops(self):
        tmp = Path(tempfile.mkdtemp())
        self.addCleanup(shutil.rmtree, tmp)
        for tag in ("SIGNALTEMPLATE", "JMRINAME"):
            root = ET.parse(B.HEADER).getroot()
            for el in root.findall(tag):
                root.remove(el)
            path = tmp / f"no_{tag}.xml"
            ET.ElementTree(root).write(path)
            with self.subTest(tag=tag), self.assertRaisesRegex(B.CatsPanelError, f"no {tag} elements"):
                B.frozen_header(path)

    def test_a_plate_label_on_a_used_cell_or_over_another_label_stops(self):
        cats = plugin_cats()
        frozen = B.frozen_header()
        with self.assertRaisesRegex(B.CatsPanelError, "a cell the desk uses"):
            B.dress(B.Grid(cats, fit()), self.doc((15, "X")), frozen, "CTC")
        with self.assertRaisesRegex(B.CatsPanelError, "runs into the label"):
            B.dress(B.Grid(cats, fit()), self.doc((2, "A VERY LONG TITLE THAT RUNS FAR TO THE RIGHT")), frozen, "CTC")


class Arguments(unittest.TestCase):
    """Only --check is an option: --help and a typo stop before the plugin is loaded, and write no desk."""

    def run_main(self, argv):
        with tempfile.TemporaryDirectory() as tmp:
            outs = {n: Path(tmp) / n for n in ("OUT", "OUT_ABS", "BINDINGS")}
            out, err = io.StringIO(), io.StringIO()
            with (
                mock.patch.multiple(B, **outs),
                mock.patch.object(B, "generate") as generate,
                mock.patch.object(B.pd, "plugin") as plugin,
                contextlib.redirect_stdout(out),
                contextlib.redirect_stderr(err),
            ):
                status = B.main(argv)
            generate.assert_not_called()
            plugin.assert_not_called()
            self.assertEqual(os.listdir(tmp), [])
        return status, out.getvalue(), err.getvalue()

    def test_unknown_argument_is_refused(self):
        for argv in (["--chek"], ["--check", "--verbose"], ["staging"]):
            status, out, err = self.run_main(argv)
            self.assertEqual(status, 2, argv)
            self.assertIn(repr(argv[-1]), err)
            self.assertEqual(out, "")

    def test_help_prints_the_usage(self):
        for argv in (["--help"], ["-h"], ["--check", "--help"], ["--help", "--check"], ["--chek", "-h"]):
            status, out, err = self.run_main(argv)
            self.assertEqual(status, 0, argv)
            self.assertIn("build_cats_panel.py [--check]", out)
            self.assertEqual(err, "")

    def test_help_without_a_docstring(self):
        """python -OO strips the docstring; --help still prints the usage line, not 'None'."""
        with mock.patch.object(B, "__doc__", None):
            status, out, err = self.run_main(["--check", "--help"])
        self.assertEqual((status, out, err), (0, "build_cats_panel.py [--check]\n", ""))


if __name__ == "__main__":
    unittest.main()
