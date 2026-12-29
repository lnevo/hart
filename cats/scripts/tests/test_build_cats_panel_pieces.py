"""jmri/build/schematic/build_cats_panel.py: the small helpers the facts, staging, level and dress steps share.

The bigger steps are tested in test_build_cats_panel_bindings.py; these are the functions it leaves alone, so a
move of the code into sibling modules is held to the same behaviour.
"""

from __future__ import annotations

import sys
import types
import unittest
from pathlib import Path

sys.path[:0] = [
    str(p / "tools/hartlib/src") for p in Path(__file__).resolve().parents if (p / "tools/hartlib/src").is_dir()
][:1] or sys.exit(f"no tools/hartlib/src above {__file__}")
from hartlib import root  # noqa: E402

ROOT = root.REPO_ROOT
root.use("cats/scripts/tests", "jmri/build/schematic")

import build_cats_panel as B  # noqa: E402
import cats_panel_look as LOOK  # noqa: E402
from cats_panel_dress import Label  # noqa: E402
from cats_panel_look import Spot  # noqa: E402
from cats_bindings_fixture import block, device, facts, node  # noqa: E402


class Facts(unittest.TestCase):
    def test_load_facts_reads_the_repo(self):
        f = B.load_facts()
        self.assertIsInstance(f, B.Facts)
        self.assertIsInstance(f.layout, B.LowerLevelTracks)
        self.assertTrue(f.switches and f.occupancy and f.masts and f.level_masts and f.helix)
        self.assertTrue(f.masts <= set(f.mast_system))

    def test_mast_type_from_the_system_name(self):
        self.assertEqual(B.mast_type("IF$shsm:basic:one-low(IH1)"), "one-low")
        self.assertEqual(B.mast_type("IF$vsm:basic:two-searchlight(IH1)"), "two-searchlight")
        self.assertIsNone(B.mast_type("IF$xyz:basic:one-low"))
        self.assertIsNone(B.mast_type(None))

    def test_facts_take_keywords_only(self):
        """A Facts is built by field name: fourteen fields in a row would take a swapped pair silently."""
        with self.assertRaises(TypeError):
            B.Facts({}, {}, {}, {}, B.LowerLevelTracks([]), {}, set())  # type: ignore[misc]
        f = B.Facts(
            switches={},
            turnout_io={},
            occupancy={},
            discipline={},
            layout=B.LowerLevelTracks([]),
            templates={},
            masts=set(),
        )
        self.assertEqual((f.sensors, f.level_masts, f.half_letters), ({}, [], {}))

    def test_a_facts_error_reaches_the_caller_as_a_desk_error(self):
        """load_facts turns the railroad's FactsError into a CatsPanelError naming the script, chained."""
        from hartlib.layout import railroad

        class Broken:
            @property
            def tables(self):
                raise railroad.FactsError("tables.xml: two turnouts named Switch 1")

        with self.assertRaisesRegex(B.CatsPanelError, "^build_cats_panel.py: tables.xml: two turnouts") as got:
            B.load_facts(Broken())  # type: ignore[arg-type]
        self.assertIsInstance(got.exception.__cause__, railroad.FactsError)

    def test_device_map_errors_name_the_script(self):
        with self.assertRaisesRegex(B.CatsPanelError, "^build_cats_panel.py: "):
            B.load_device_map(ROOT / "no/such/device_map.csv")


class Staging(unittest.TestCase):
    def test_track_block_helix_else_track_name(self):
        self.assertEqual(B.track_block("Yard", {}), "Track Yard")
        self.assertEqual(B.track_block("H1", {"H1": "Track Helix Outer"}), "Track Helix Outer")

    def test_legs_and_switch_lookup(self):
        d = node("1", "T1", {"A": "w"}, {"B": "s12", "C": "y"})
        self.assertEqual(B.legs_of(d), {"A": "w", "B": "s12", "C": "y"})
        self.assertEqual(B.switch_of(facts(), d).number, 1)
        with self.assertRaisesRegex(B.CatsPanelError, "not in switches.csv"):
            B.switch_of(facts(), node("77", "", {}, {}))
        with self.assertRaisesRegex(B.CatsPanelError, "not in switches.csv"):
            B.switch_of(facts(), node("x", "", {}, {}))


class Levels(unittest.TestCase):
    def test_loop_halves_and_plan_edges(self):
        self.assertEqual(B.loop_half_edge("e33", 1), "e33~1")
        self.assertEqual(B.plan_edge({"edge": "e34x"}), "e34")
        self.assertEqual(B.plan_edge({"edge": "e33~1", "plan_edge": "e33"}), "e33")
        self.assertEqual(B.plan_edge({"edge": "e5"}), "e5")

    def test_placeholder_is_the_strands_trial_key(self):
        """name_loop_halves keys each main and upper strand by switch and leg (device_map_as_built_reader.band_refs, one grammar
        for every level); placeholder reads that key and stops on a strand that has none."""
        self.assertEqual(
            B.placeholder({"edge": "e33", "loop_half": 1, "trial": "Track 107B-107C #1"}), "Track 107B-107C #1"
        )
        with self.assertRaisesRegex(B.CatsPanelError, "strand e34y has no trial key"):
            B.placeholder({"edge": "e34y"})

    def test_name_loop_halves_keys_every_main_level_strand(self):
        import build_layout_le as bl

        sheet, _le_mod, _core = bl.plugin()
        bands = B.name_loop_halves(B.pd.solved_sheet(sheet).bands)
        main = next(b for t, b, _o in bands if B.bdm.band_level(t) == 2)
        self.assertLessEqual({"Track 107B-109A", "Track 103B-end"}, {s["trial"] for s in main["strands"].values()})
        self.assertFalse(
            [s for t, b, _o in bands if B.bdm.band_level(t) for s in b["strands"].values() if "trial" not in s]
        )

    def test_xover_corners_only_those_the_device_map_has(self):
        rows = {f"OS Switch 225{c}": block(f"OS Switch 225{c}") for c in "abc"}
        f = facts(device=B.DeviceMap(blocks=rows))
        self.assertEqual(B.xover_corners("OS Switch 225", f), ["OS Switch 225a", "OS Switch 225b", "OS Switch 225c"])
        self.assertEqual(B.xover_corners("OS Switch 9", f), [])

    def test_spec_by_sensor_prefix(self):
        self.assertEqual(
            B.spec("M2S3300", "BS 1")["occupied"],
            {"DECADDR": "3300", "JMRIPREFIX": "M2S", "USER_NAME": "BS 1", "command": "close"},
        )
        got = B.spec("IS:HART:C3:B:OS101", "BS Switch 101")
        self.assertEqual((got["occupied"]["JMRIPREFIX"], got["occupied"]["DECADDR"]), ("IS", ":HART:C3:B:OS101"))
        self.assertEqual(got["unoccupied"], {"DECADDR": ":HART:C3:B:OS101", "JMRIPREFIX": "IS", "command": "throw"})
        with self.assertRaisesRegex(B.CatsPanelError, "neither M2S nor internal"):
            B.spec("LS5", "x")

    def test_level_bands_skips_the_bound_band(self):
        bands = [("Staging level", {}, {"a": 1}), ("Main level", {}, {"b": 2}), ("Coke Works", {}, {"c": 3})]
        self.assertEqual([bi for bi, _b, _o in B.level_bands(bands, 0)], [1, 2])

    def test_virtual_and_planned_sensors(self):
        f = facts(device=device())
        self.assertEqual(B.virtual_sensor("OS Switch 101", f)["occupied"]["USER_NAME"], "BS Switch 101")
        self.assertIsNone(B.virtual_sensor("OS Switch 999", f))
        self.assertEqual(B.planned_sensor("OS Switch 101", f)["occupied"]["DECADDR"], "3300")
        self.assertIsNone(B.planned_sensor("OS Switch 103", f))

    def test_a_dark_block_takes_its_sensor_and_planned_detector(self):
        """dark_bindings' sensor step: the virtual sensor bound and the planned detector as _planned_*; a device map
        block with no occupancy row stops; a block the device map has no row for (the middle of an X) binds none."""
        import cats_panel_dark as CP

        f = facts(device=device())
        got = CP._dark_sensors("OS Switch 101", "OS Switch 101", f)
        self.assertEqual(sorted(got), ["_planned_occupied", "_planned_unoccupied", "occupied", "unoccupied"])
        self.assertEqual(got["_planned_occupied"]["DECADDR"], "3300")
        self.assertEqual(sorted(CP._dark_sensors("OS Switch 103", "OS Switch 103", f)), ["occupied", "unoccupied"])
        self.assertEqual(CP._dark_sensors("Part 101", "OS Switch 101", f)["occupied"]["USER_NAME"], "BS Switch 101")
        with self.assertRaisesRegex(B.CatsPanelError, "^Track 101-103: no occupancy row in "):
            CP._dark_sensors("Track 101-103", "Track 101-103", f)
        self.assertEqual(CP._dark_sensors("OS Switch 225", "OS Switch 225", f), {})

    def test_level_masts_replace_the_sheets_once_and_never_twice(self):
        """level_signals' last step: the sheet's masts.csv signals are dropped from a band's options and the desk's
        put in, sorted; a mast the band draws already from another source stops the build."""
        import cats_panel_signals as CP

        src = CP.level_masts.PATH.name
        opts = {"signals": [{"mast": "9L", "source": src}, {"mast": "1R", "source": "signals.json"}]}
        bands = [("Staging level", {}, {}), ("Main level", {}, opts)]
        sig = lambda m: {"mast": m, "source": src}  # noqa: E731
        CP._put_signals(bands, {1: [sig("5L"), sig("2L")]})
        self.assertEqual([s["mast"] for s in opts["signals"]], ["1R", "2L", "5L"])
        with self.assertRaisesRegex(B.CatsPanelError, "^Main level: masts 1R are drawn there already"):
            CP._put_signals(bands, {1: [sig("1R")]})


class Dress(unittest.TestCase):
    def test_plate_box_uses_plate_font_sizes_first(self):
        class C:
            TEXT_PX = {"FONT_LABEL": (7, 12)}
            seen = None

            @staticmethod
            def frill_box(cell, loc, w, h):
                C.seen = (cell, loc, w, h)
                return (0, 0, w, h)

        B.plate_box(C, (1, 2), "N", "abcd", "FONT_SUBTITLE")
        self.assertEqual(C.seen, ((1, 2), "N", 9 * 4 + 4, 15))
        B.plate_box(C, (1, 2), "N", "abcd", "FONT_OTHER")
        self.assertEqual(C.seen, ((1, 2), "N", 7 * 4 + 4, 12))

    def test_frozen_header_splits_plate_from_header(self):
        els, plate = B.frozen_header()
        self.assertTrue(all(el.tag != "TRACKPLAN" for el in els))
        self.assertTrue({"SIGNALTEMPLATE", "JMRINAME"} <= {el.tag for el in els})
        self.assertTrue(all(sec.find("SEC_NAME") is not None for sec in plate))

    def test_order_places_every_header_tag(self):
        self.assertEqual(len(set(B.ORDER)), len(B.ORDER))
        els, _plate = B.frozen_header()
        self.assertTrue({el.tag for el in els} <= set(B.ORDER))

    def test_label_clashes_picks_the_two_kinds(self):
        log = ["no room for label X", "label A crosses B", "label C fine", "other"]
        self.assertEqual(B.label_clashes(log), ["no room for label X", "label A crosses B"])


class FrozenPlate(unittest.TestCase):
    """dress's plate and restack steps: a plate cell holds its name alone and keeps inside the window; a cell held
    for a station plate must have its SECTION by the time the track plan is restacked."""

    def setUp(self):
        from cats_bindings_fixture import fit, plugin_cats

        self.cats, self.fit = plugin_cats(), fit()

    def plate(self, x, name="CTC DIGICON", extra=False):
        import xml.etree.ElementTree as ET

        sec = ET.Element("SECTION", X=str(x), Y="0")
        ET.SubElement(sec, "SEC_NAME", LOC_NAME="LOWCENT", NAME=name, FONT_NAME="FONT_LABEL")
        if extra:
            ET.SubElement(sec, "SEC_EDGE")
        return sec

    def test_a_plate_goes_in_with_the_abs_words_on_the_abs_desk(self):
        import cats_panel_dress as D

        where, boxes = {}, []
        sec = self.plate(1)
        D._place_plate(D.Grid(self.cats, self.fit), sec, "ABS", where, boxes)
        self.assertIs(where[(1, 0)], sec)
        self.assertEqual(sec.find("SEC_NAME").get("NAME"), "ABS DIGICON")
        self.assertEqual([b.cell for b in boxes], [(1, 0)])

    def test_a_plate_with_more_than_its_name_or_past_the_window_stops(self):
        import cats_panel_dress as D

        with self.assertRaisesRegex(B.CatsPanelError, r"plate cell \(1, 0\) holds one SEC_NAME and nothing else"):
            D._place_plate(D.Grid(self.cats, self.fit), self.plate(1, extra=True), "CTC", {}, [])
        with self.assertRaisesRegex(B.CatsPanelError, f"runs past column {self.fit[0]}"):
            D._place_plate(D.Grid(self.cats, self.fit), self.plate(self.fit[0], "A LONG PLATE"), "CTC", {}, [])

    def test_restack_puts_sections_row_by_row_and_stops_on_an_empty_cell(self):
        import xml.etree.ElementTree as ET
        import cats_panel_dress as D

        tp = ET.Element("TRACKPLAN")
        a, b = self.plate(3), self.plate(1)
        b.set("Y", "1")
        D._restack(tp, {(1, 1): b, (3, 0): a})
        self.assertEqual(list(tp), [a, b])
        with self.assertRaisesRegex(B.CatsPanelError, r"desk cell \(2, 0\) holds a station plate with no SECTION"):
            D._restack(tp, {(2, 0): None})


class StationPlates(unittest.TestCase):
    """The station names, the sheet's own (cats_panel_look.station_spots), each in capitals in FONT_CP in the free
    cell nearest its spot, on both desks; the desk never grows."""

    def setUp(self):
        from cats_bindings_fixture import fit, plugin_cats

        self.cats, self.fit = plugin_cats(), fit()

    def root(self, desk="HART_CTC.xml"):
        import xml.etree.ElementTree as ET

        return ET.parse(ROOT / "cats/panels" / desk).getroot()

    def test_both_desks_carry_every_station_of_the_sheet(self):
        from hartlib.layout import railroad_facts

        want = sorted(s.name.upper() for s in railroad_facts.read_stations(B.pd.DATA / "stations.csv"))
        for desk in ("HART_CTC.xml", "HART_ABS.xml"):
            plates = [n for n in self.root(desk).iter("SEC_NAME") if n.get("FONT_NAME") == "FONT_CP"]
            self.assertEqual(sorted(n.get("NAME") for n in plates), want, desk)
            self.assertEqual({n.get("LOC_NAME") for n in plates}, {"LOWCENT"})

    def test_the_names_stand_in_the_row_under_their_level(self):
        """The lower level's and Main's names in one row each, but West Yard's inside the loop; no HELIX TO label."""
        for desk in ("HART_CTC.xml", "HART_ABS.xml"):
            cells = {n.get("NAME"): s for s in self.root(desk).iter("SECTION") for n in s.findall("SEC_NAME")}
            row = {name: int(s.get("Y")) for name, s in cells.items()}
            lower = {"BRICK", "PLANE", "BARN", "ENGINE HOUSE", "SOUTH YARD", "EAST END", "PRINCESS"}
            main = {
                "KOSMOS CEMENT",
                "CALGON CARBON",
                "MCKEES ROCKS",
                "ARISTECH CHEMICAL",
                "A. STUCKI CO. + FERRELL GAS",
            }
            self.assertEqual([len({row[n] for n in names}) for names in (lower, main)], [1, 1], desk)
            self.assertLess(row["WEST YARD"], row["BRICK"])
            self.assertEqual([n for n in cells if n.startswith("HELIX TO")], [])

    def test_each_coil_has_its_tag_on_the_outside(self):
        """H1 west of Main's west coil; the other tags east of theirs, in the next cell of the coil's row."""
        for desk in ("HART_CTC.xml", "HART_ABS.xml"):
            sections = list(self.root(desk).iter("SECTION"))
            at = lambda s: (int(s.get("X")), int(s.get("Y")))
            coils = sorted((at(s) for s in sections if s.find("IMAGE") is not None), key=lambda c: (c[1], c[0]))
            tags = {at(s): n.get("NAME") for s in sections for n in s.findall("SEC_NAME")}
            self.assertEqual(len(coils), 4, desk)
            past = [(1, 0), (1, 0), (-1, 0), (1, 0)]
            self.assertEqual([tags.get((x + dx, y)) for (x, y), (dx, _) in zip(coils, past)], ["H1", "H2", "H1", "H2"])

    def test_a_name_with_no_free_cell_stops(self):
        with self.assertRaisesRegex(B.CatsPanelError, "no free cell on the desk for Brick's plate 'BRICK'"):
            B.station_plates(B.Grid(self.cats, (0, 0)), [Spot("Brick", 5, 9, 1)], {}, [])

    def test_a_station_with_no_switch_on_the_desk_stops(self):
        entry = {"switches": ["999"], "tracks": [], "side": "top", "at": "band"}
        plugin = types.SimpleNamespace(entries=lambda opts: {"Nowhere": entry})
        panel = types.SimpleNamespace(points={}, cells={})
        with self.assertRaisesRegex(B.CatsPanelError, "none of the switches of Nowhere is on the desk"):
            B.station_spots(self.cats, plugin, panel, [("Main", {"nodes": {}}, {})])

    def test_a_plate_may_reach_as_far_right_as_the_frozen_plate_may(self):
        """station_plates keeps a plate inside the same right edge as dress keeps the frozen plate,
        (fit columns + 1) cells: PRINCESS at (52, 2) spans to x 1609, inside 54 cells (1620) though past 53 (1590)."""
        root = self.root()
        tp = root.find("TRACKPLAN")
        for sec in [
            s
            for s in tp.findall("SECTION")
            if s.find("SEC_NAME") is not None and s.find("SEC_NAME").get("FONT_NAME") == "FONT_CP"
        ]:
            tp.remove(sec)
        used = {(int(s.get("X")), int(s.get("Y"))): s for s in tp.findall("SECTION")}
        boxes = [
            Label(
                (int(s.get("X")), int(s.get("Y"))),
                B.plate_box(
                    self.cats, (int(s.get("X")), int(s.get("Y"))), n.get("LOC_NAME"), n.get("NAME"), n.get("FONT_NAME")
                ),
            )
            for s in tp.findall("SECTION")
            for n in [s.find("SEC_NAME")]
            if n is not None
        ]
        got = B.station_plates(
            B.Grid(self.cats, (53, self.fit[1])), [Spot("Princess", 55, 2, -1)], dict(used), list(boxes)
        )
        self.assertEqual(got, [("PRINCESS", (52, 2))])
        self.assertEqual(B.right_edge(B.Grid(self.cats, (53, 30))), 54 * self.cats.GRID_PX)

    def test_a_plate_takes_the_free_cell_nearest_its_spot(self):
        grid = B.Grid(self.cats, self.fit)
        self.assertEqual(B.station_plates(grid, [Spot("Brick", 5, 9, 1)], {}, []), [("BRICK", (5, 9))])
        beside = {(4, 9): None, (5, 9): None, (6, 9): None}
        [(_, (_x, y))] = B.station_plates(grid, [Spot("Brick", 5, 9, 1)], dict(beside), [])
        self.assertEqual(y, 9)  # along the row before a row further out
        row = {(x, 9): None for x in range(self.fit[0])}
        self.assertEqual(B.station_plates(grid, [Spot("Brick", 5, 9, 1)], row, []), [("BRICK", (5, 10))])


class HelixCoils(unittest.TestCase):
    """cats_panel_look: a helix track run on, its name kept off the coil, the labels past track ends, and a band
    stood left."""

    BAND = {"nodes": {"H": {"sub": "helix"}, "S": {}}, "strands": {"e1": {"src": ("S", "B"), "dst": ("H", "A")}}}

    def setUp(self):
        from cats_bindings_fixture import plugin_cats

        self.cats = plugin_cats()
        self.key = ("track", "b0:e1")

    def panel(self, end=9):
        P = self.cats.Panel()
        for x in range(3, end + 1):
            P.cells[(x, 4)] = {"HORIZONTAL": self.key}
        P.shared = {((end, 4), "RIGHT"): ((2, 16), "LEFT"), ((2, 16), "LEFT"): ((end, 4), "RIGHT")}
        return P

    def test_a_helix_track_runs_on_and_its_name_moves_off_the_coil(self):
        P = self.panel()
        P.labels[(8, 4)] = ("HELIX OUTER", "UPLEFT", "FONT_LABEL")
        self.assertEqual(LOOK.helix_coils(self.cats, P, 0, self.BAND, {"": 1}), [(11, 4)])
        self.assertEqual(P.cells[(10, 4)], {"HORIZONTAL": self.key})
        self.assertEqual(P.shared, {((10, 4), "RIGHT"): ((2, 16), "LEFT"), ((2, 16), "LEFT"): ((10, 4), "RIGHT")})
        self.assertEqual(P.labels, {(7, 4): ("HELIX OUTER", "UPLEFT", "FONT_LABEL")})

    def test_no_room_to_run_on_or_for_the_name_stops(self):
        P = self.panel()
        P.cells[(10, 4)] = {"VERTICAL": self.key}
        with self.assertRaisesRegex(B.CatsPanelError, "cannot run on"):
            LOOK.helix_coils(self.cats, P, 0, self.BAND, {"": 1})
        P = self.panel()
        P.labels = {(9, 4): ("HELIX OUTER", "UPLEFT", "FONT_LABEL"), (6, 4): ("K-1 AND K-2", "UPLEFT", "FONT_LABEL")}
        with self.assertRaisesRegex(B.CatsPanelError, "runs into the helix coil"):
            LOOK.helix_coils(self.cats, P, 0, self.BAND)

    def test_the_sheets_tag_stands_past_the_coil_on_either_side(self):
        band = {**self.BAND, "nodes": {"H": {"sub": "helix", "helix_tag": "H1"}, "S": {}}}
        P = self.panel()
        self.assertEqual(LOOK.helix_coils(self.cats, P, 0, band), [(10, 4)])
        self.assertEqual(P.labels, {(11, 4): ("H1", "CENT", "FONT_LABEL")})
        P = self.panel()
        P.shared = {((3, 4), "LEFT"): ((40, 16), "RIGHT")}
        self.assertEqual(LOOK.helix_coils(self.cats, P, 0, band), [(2, 4)])
        self.assertEqual(P.labels, {(1, 4): ("H1", "CENT", "FONT_LABEL")})
        P = self.panel()
        LOOK.shift_band(P, set(P.cells), -2)
        P.shared = {((1, 4), "LEFT"): ((40, 16), "RIGHT")}
        with self.assertRaisesRegex(B.CatsPanelError, "no clear spot on the desk for the label 'H1'"):
            LOOK.helix_coils(self.cats, P, 0, band)

    def test_a_connector_track_runs_on_and_its_label_stands_clear_of_its_end(self):
        band = {"nodes": {}, "strands": {}}
        label = ("A: TO MAIN", "LEFTCENT", "FONT_LABEL")
        P = self.panel()
        P.titles = ["MAIN LEVEL"]
        P.labels[(10, 4)] = label
        LOOK.link_ends(self.cats, P, 0, band, 2)
        self.assertEqual(P.cells[(11, 4)], {"HORIZONTAL": self.key})
        self.assertIn(((11, 4), "RIGHT"), P.shared)
        [(at, (text, loc, font))] = P.labels.items()
        self.assertEqual((text, at[1], font), ("A: TO MAIN", 4, "FONT_LABEL"))
        self.assertGreaterEqual(self.cats.text_box(at, loc, text, font)[0], 12 * self.cats.GRID_PX + LOOK.END_GAP_PX)

    def test_a_band_stands_left_as_far_as_the_margin(self):
        P = self.panel()
        LOOK.shift_band(P, set(P.cells), -2)
        self.assertEqual((min(P.cells), max(P.cells)), ((1, 4), (7, 4)))
        with self.assertRaisesRegex(B.CatsPanelError, "past the left margin"):
            LOOK.shift_band(P, set(P.cells), -1)


class DeskSchema(unittest.TestCase):
    """The CATS 3 rules the old desks check (validate_cats_panel.py) held, on the desks build_cats_panel.py writes
    (the panels check's cats --check keeps the committed files equal to a rebuild): a DOCUMENT root with a TRACKPLAN,
    no ROUTEFEEDBACK (not a CATS 3 element; SELECTEDREPORT is), a ROUTEINFO holding only SELECTEDREPORT and
    ROUTECOMMAND, and a SWITCHPOINTS holding only ROUTEINFO and POINTSMSG."""

    def test_both_desks_keep_the_cats_3_element_rules(self):
        import xml.etree.ElementTree as ET

        for desk in ("HART_CTC.xml", "HART_ABS.xml"):
            with self.subTest(desk):
                root = ET.parse(ROOT / "cats/panels" / desk).getroot()
                self.assertEqual(root.tag, "DOCUMENT")
                self.assertIsNotNone(root.find("TRACKPLAN"))
                self.assertEqual([], list(root.iter("ROUTEFEEDBACK")))
                points = list(root.iter("SWITCHPOINTS"))
                self.assertTrue(points, "no SWITCHPOINTS: the desk lost its plants")
                for sp in points:
                    self.assertEqual(set(), {c.tag for c in sp} - {"ROUTEINFO", "POINTSMSG"})
                    for ri in sp.findall("ROUTEINFO"):
                        self.assertEqual(set(), {c.tag for c in ri} - {"SELECTEDREPORT", "ROUTECOMMAND"})


if __name__ == "__main__":
    unittest.main()
