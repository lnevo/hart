"""hartlib.layout.hand_lists, the one reader of block_overrides.csv, main_lines.csv, mast_cells.csv and the USS board's grid
(naming-layers step 6): each reads the committed file as its old reader did, stops on a bad row naming the file and
line, and the old readers (block_override_rows, build_main_route, layout_facts) are its wrappers."""

from __future__ import annotations

import shutil
import sys
import tempfile
import unittest
from pathlib import Path

sys.path[:0] = [
    str(p / "tools/hartlib/src") for p in Path(__file__).resolve().parents if (p / "tools/hartlib/src").is_dir()
][:1] or sys.exit(f"no tools/hartlib/src above {__file__}")
import hartlib.root  # noqa: E402
from hartlib.layout import hand_lists, layer_files, railroad  # noqa: E402
from hartlib.layout import paths  # noqa: E402
from hartlib.core import paths as core_paths  # noqa: E402

hartlib.root.use("jmri/build/schematic", core_paths.rel(paths.LAYOUT_SCRIPTS))

OVERRIDES = paths.LAYOUT_DATA / "schematic" / hand_lists.OVERRIDES_NAME


class Temp(unittest.TestCase):
    def setUp(self) -> None:
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.tmp = Path(tmp.name)

    def copy(self, source: Path, edit=None) -> Path:
        out = self.tmp / source.name
        text = source.read_text(encoding="utf-8")
        out.write_text(edit(text) if edit else text, encoding="utf-8")
        return out


class BlockOverrides(Temp):
    def test_the_committed_file(self):
        rows = hand_lists.read_block_overrides(OVERRIDES)
        self.assertEqual({r["kind"] for r in rows}, set(hand_lists.OVERRIDE_KINDS))
        track = next(r for r in rows if r["kind"] == "track" and r["id"] == "os:15")
        self.assertEqual((track["block"], track["switch_a"], track["switch_b"]), ("OS Switch 15", "13", "15"))
        self.assertEqual(
            hand_lists.read_block_overrides(OVERRIDES, ("split",)), [r for r in rows if r["kind"] == "split"]
        )

    def test_a_bad_row_stops_naming_the_file_and_line(self):
        path = self.copy(OVERRIDES, lambda t: t + "1,track,13,15,,,OS Switch 15,,,\n")
        with self.assertRaisesRegex(
            hand_lists.HandListError,
            r"block_overrides.csv: line \d+ \(level 1, kind track\): "
            "block 'OS Switch 15' is no OS block ID",
        ):
            hand_lists.read_block_overrides(path)
        with self.assertRaisesRegex(ValueError, "no kind nope"):
            hand_lists.read_block_overrides(OVERRIDES, ("nope",))

    def rows(self, *rows: str) -> Path:
        path = self.tmp / hand_lists.OVERRIDES_NAME
        path.write_text(",".join(hand_lists.OVERRIDE_COLUMNS) + "\n" + "".join(r + "\n" for r in rows), "utf-8")
        return path

    def test_each_kind_of_row_comes_back_in_its_shape(self):
        got = hand_lists.read_block_overrides(
            self.rows(
                "1,split,1,3,,,,,,",
                "1,crossover_half,7,13,2,,os:7:A-13C,,,",
                "2,crossover_half,119,,1,,os:119:A,,,",
                "1,track,5,7,,7,os:7:A-13C,12.5,yes,",
                "1,track,13,15,,,os:15",
            )
        )
        self.assertEqual([r["line"] for r in got], [2, 3, 4, 5, 6])
        self.assertEqual(
            [(r["id"], r["half"], r["block"]) for r in got[1:3]],
            [
                ("os:7:A-13C", "b", "OS Switch 7b"),
                ("os:119:A", "a", "OS Switch 119a"),
            ],
        )
        self.assertEqual(
            (got[3]["id"], got[3]["block"], got[3]["cm"], got[3]["inside"]), ("os:7:A-13C", "OS Switch 7b", 12.5, "yes")
        )
        self.assertEqual((got[4]["block"], got[4]["cm"], got[4]["notes"]), ("OS Switch 15", None, ""))
        self.assertEqual(got[0]["cm"], None)

    def test_a_row_not_in_its_kinds_shape_stops(self):
        for row, msg in (
            ("4,track,1,3,,,os:1,,,", r"line 2 \(level 4, kind track\): level is 1, 2 or 3 and kind one of"),
            ("1,lamp,1,3,,,,,,", "level is 1, 2 or 3 and kind one of split, track, crossover_half, running"),
            ("1,split,1,3,,,os:1,,,", "a split row is a track's switch_a, switch_b and parallel, with no end"),
            ("1,running,1,3,,1,,,,", "a running row is a track's switch_a, switch_b and parallel, with no end"),
            ("1,split,x,1,,,,,,", "switch_a '1' and switch_b 'x' are switch numbers"),
            ("1,split,1,3,5,,,,,", "parallel '5' is blank or the track's place"),
            ("1,track,1,3,,,os:1,0,,", "cm '0' is a length in cm, more than 0"),
            ("1,track,1,3,,,os:1,long,,", "cm 'long' is a length in cm"),
            ("1,track,1,3,,,os:1,,no,", "inside is yes or empty, not 'no'"),
            ("1,track,1,,,,os:1,,,", "a track between two switches, its end empty or one of them"),
            ("1,track,1,3,,5,os:1,,,", "a track between two switches, its end empty or one of them"),
            ("1,crossover_half,7,13,1,,os:7,,,", "block 'os:7' is no crossover half's OS block ID"),
            ("1,crossover_half,7,5,1,,os:7:A-13C,,,", "a crossover half is switch_a .* and switch_b"),
            ("1,crossover_half,7,13,3,,os:7:A-13C,,,", "and parallel 1 or 2 .its letter a or b."),
            ("1,crossover_half,7,13,1,,os:7:A-13C,,yes,", "with no end, cm or inside"),
            ("2,crossover_half,119,,1,,os:119:B,,,", "a main or upper crossover half is switch_a"),
            ("2,crossover_half,119,121,1,,os:119:A,,,", "a main or upper crossover half is switch_a"),
            ("3,crossover_half,119,,x,,os:119:A,,,", "a main or upper crossover half is switch_a"),
            ("1,split,1,3,,,,,,,extra", "line 2: more fields than the header's 10"),
        ):
            with self.subTest(row), self.assertRaisesRegex(hand_lists.HandListError, "block_overrides.csv: .*" + msg):
                hand_lists.read_block_overrides(self.rows(row))

    def test_every_bad_row_is_named_and_a_half_letter_is_given_once(self):
        half = "1,crossover_half,7,{},1,,os:7:A-{},,,"
        with self.assertRaisesRegex(
            hand_lists.HandListError,
            r"csv: line 2 \(level 1, kind lamp\): level .*; line 4: Switch 7's half a is given on line 3 too$",
        ):
            hand_lists.read_block_overrides(self.rows("1,lamp,,,,,,,,", half.format(13, "13C"), half.format(5, "5B")))

    def test_a_track_row_is_named_only_when_every_row_is_in_shape(self):
        track = "1,track,5,7,,,os:7:A-13C,,,"
        with self.assertRaisesRegex(hand_lists.HandListError, "csv: line 2: block os:7:A-13C: no crossover_half row"):
            hand_lists.read_block_overrides(self.rows(track))
        with self.assertRaisesRegex(hand_lists.HandListError, r"csv: line 3 \(level 1, kind lamp\): level [^;]*$"):
            hand_lists.read_block_overrides(self.rows(track, "1,lamp,,,,,,,,"))
        with self.assertRaisesRegex(hand_lists.HandListError, "line 2: block os:225:D: no level 2 OS block"):
            hand_lists.read_block_overrides(self.rows("2,track,225,227,,,os:225:D,,,"), names={})
        self.assertEqual(
            hand_lists.read_block_overrides(self.rows(track, "1,split,1,3,,,,,,"), ("split",))[0]["line"], 3
        )

    def test_block_override_rows_wraps_it_with_its_own_error(self):
        import block_override_rows as bor

        self.assertEqual(bor.read_block_overrides(OVERRIDES), hand_lists.read_block_overrides(OVERRIDES))
        path = self.copy(OVERRIDES, lambda t: t.replace("level,kind", "lvl,kind", 1))
        with self.assertRaisesRegex(bor.MapError, "block_overrides.csv: columns"):
            bor.read_block_overrides(path)
        with self.assertRaisesRegex(bor.MapError, "no OS block ID"):
            bor.os_block_name("1", "OS Switch 7", {})


class MainLines(Temp):
    NAMES = {("1", "block:33A-35A"): "Track Princess Lead", ("1", "block:39B-helix"): "Track Helix Outer"}

    def lines(self, *rows: str) -> Path:
        path = self.tmp / hand_lists.MAIN_LINES_NAME
        path.write_text(
            ",".join(hand_lists.MAIN_LINE_COLUMNS) + "\n" + "".join(r + "\n" for r in rows), encoding="utf-8"
        )
        return path

    def test_the_committed_file(self):
        for sheet in layer_files.sheets("plan_overrides"):
            with self.subTest(sheet):
                rows = hand_lists.read_main_lines(sheet)
                self.assertTrue(rows)
                stops = [s for r in rows for c in hand_lists.STOP_CELLS for s in r[c].split(";")]
                self.assertFalse([s for s in stops if "@block:" in s])  # a track alone stays as written

    def test_stops_come_back_by_the_name_stores_names(self):
        path = self.lines("lower,A,1,35@block:33A-35A,block:39B-helix,,,yes,")
        (row,) = hand_lists.read_main_lines("lower", path, self.NAMES)
        self.assertEqual((row["via"], row["to"]), ("35@Princess Lead", "Helix Outer"))

    def test_a_track_by_name_or_an_unknown_id_stops(self):
        for stop, msg in (("35@East Lead", "names a track by its name"), ("35@block:9X-9Y", "no block of the device")):
            with self.subTest(stop), self.assertRaisesRegex(hand_lists.HandListError, msg):
                hand_lists.read_main_lines("lower", self.lines(f"lower,A,1,{stop},5,,,,"), self.NAMES)

    def test_a_track_alone_in_via_stays_as_written(self):
        """It is read against the plan graph, so a new plan's track needs no row in the device master first."""
        path = self.lines("lower,A,1,7;block:9X-9Y,5,,,,")
        (row,) = hand_lists.read_main_lines("lower", path, self.NAMES)
        self.assertEqual("7;block:9X-9Y", row["via"])

    def test_a_line_not_in_its_shape_stops_naming_the_file_and_line(self):
        for rows, msg in (
            (["lower,A,1,,5,,,"], r"main_lines.csv line 2: expected 9 cells \(sheet, line, from"),
            (["lower,A,1,,5,,,,,x"], "main_lines.csv line 2: expected 9 cells"),
            (["yard,A,1,,5,,,,"], "main_lines.csv line 2: sheet 'yard' is not one of lower, main_upper"),
            (["lower,,1,,5,,,,"], "main_lines.csv line 2: line name '' is empty or repeated on sheet lower"),
            (["lower,A,1,,5,,,,", "lower,A,1,,5,,,,"], "line 3: line name 'A' is empty or repeated"),
            (["lower,A,,,5,,,,"], r"main_lines.csv line 2 \(A\): from and to are both needed"),
            (["lower,A,1,,5,,,no,"], r"line 2 \(A\): count is yes or blank, not 'no'"),
            (["lower,A,1,,5,7,,,"], r"line 2 \(A\): loop and double are only read on the main_upper sheet"),
            (["lower,A,1,,5,,yes,,"], r"line 2 \(A\): loop and double are only read on the main_upper sheet"),
            (["main_upper,A,1,,5,,,,"], "main_lines.csv has no main line on sheet lower"),
        ):
            with self.subTest(msg), self.assertRaisesRegex(hand_lists.HandListError, msg):
                hand_lists.read_main_lines("lower", self.lines(*rows), self.NAMES)
        with self.assertRaisesRegex(hand_lists.HandListError, "expected the columns sheet, line, .*, got"):
            hand_lists.read_main_lines("lower", self.copy(OVERRIDES))
        with self.assertRaisesRegex(hand_lists.HandListError, "cannot read main_lines.csv"):
            hand_lists.read_main_lines("lower", self.tmp / "none" / hand_lists.MAIN_LINES_NAME)

    def test_a_line_of_another_sheet_is_checked_and_left_as_written(self):
        path = self.lines("lower,A,1,7;9,5,,,yes,", "main_upper,A,1,,block:9X-9Y,3;4,yes,,")
        (row,) = hand_lists.read_main_lines("lower", path, self.NAMES)
        self.assertEqual((row["from"], row["via"], row["to"]), ("1", "7;9", "5"))
        with self.assertRaisesRegex(hand_lists.HandListError, r"line 3 \(A\), to: stop 'block:9X-9Y'"):
            hand_lists.read_main_lines("main_upper", path, self.NAMES)

    def test_build_main_route_wraps_it_with_its_own_error(self):
        import build_main_route

        self.assertEqual(build_main_route.read_lines("main_upper"), hand_lists.read_main_lines("main_upper"))
        with self.assertRaisesRegex(build_main_route.RouteError, "unknown sheet 'upper'"):
            build_main_route.read_lines("upper")


class UssBoard(Temp):
    def folder(self, edit_cells=None) -> Path:
        for name in (hand_lists.MAST_CELLS, hand_lists.USS_CELLS, hand_lists.USS_PLANTS):
            shutil.copyfile(paths.LAYOUT_DATA / name, self.tmp / name)
        if edit_cells:
            p = self.tmp / hand_lists.MAST_CELLS
            p.write_text(edit_cells(p.read_text(encoding="utf-8")), encoding="utf-8")
        return self.tmp

    def test_the_committed_files(self):
        cells = hand_lists.read_mast_cells()
        self.assertEqual(cells[0].mast, "Mast 4LA")
        self.assertEqual(len({c.mast for c in cells}), len(cells))
        plants = hand_lists.read_uss_plants()
        grid = hand_lists.read_uss_cells()
        self.assertTrue(all(grid[xy]["tracks"] for xy in plants))

    def test_a_bad_mast_cell_stops(self):
        data = self.folder(lambda t: t + "Mast 99L,1,1,LEFT,W,d1,,,,\n")
        with self.assertRaisesRegex(hand_lists.HandListError, r"mast_cells.csv line \d+ \(Mast 99L\): uss_head"):
            hand_lists.read_mast_cells(data)

    def test_a_bad_header_short_row_or_number_stops_naming_the_line(self):
        for edit, msg in (
            (lambda t: t.replace("mast,x,y", "mast,col,y", 1), r"mast_cells.csv: columns mast,x,y"),
            (lambda t: t + "Mast 99L,1,1,LEFT,W,h2\n", r"mast_cells.csv line \d+: 10 fields, not 6"),
            (lambda t: t + "Mast 99L,1,1,LEFT,W,h2,,,,,x\n", r"mast_cells.csv line \d+: 10 fields, not 11"),
            (
                lambda t: t + "Mast 99L,one,1,LEFT,W,h2,,,,\n",
                r"mast_cells.csv line \d+ \(Mast 99L\): x and y are whole numbers, not 'one'",
            ),
        ):
            with self.subTest(msg), self.assertRaisesRegex(hand_lists.HandListError, msg):
                hand_lists.read_mast_cells(self.folder(edit))

    def test_a_mast_cell_not_in_its_shape_stops(self):
        for row, msg in (
            ("Mast 4LA,1,1,LEFT,W,h2,,,,", r"mast_cells.csv lines 2 and \d+: same mast Mast 4LA"),
            ("Mast 99L,6,10,RIGHT,W,h2,,,,", r"mast_cells.csv lines 2 and \d+: same cell and edge \(6, 10, 'RIGHT'\)"),
            ("Mast 99L,1,1,SIDE,W,h2,,,,", r"\(Mast 99L\): edge .*, uss_facing E/W, uss_kind h2/d1"),
            ("Mast 99L,1,1,LEFT,N,h2,,,,", r"\(Mast 99L\): edge .*, uss_facing E/W, uss_kind h2/d1"),
            ("Mast 99L,1,1,LEFT,W,h3,,,,", r"\(Mast 99L\): edge .*, uss_facing E/W, uss_kind h2/d1"),
            ("Mast 99L,1,1,LEFT,W,h2,IH1,,,", r"\(Mast 99L\): uss_head is the head for d1 and blank for h2"),
            ("Mast 99L,1,1,LEFT,W,h2,,LEFT,,", r"\(Mast 99L\): sig_location and sig_orient go together"),
            ("Mast 4LA,1,1,SIDE,W,h2,,,,", "same mast Mast 4LA"),
        ):
            with self.subTest(row), self.assertRaisesRegex(hand_lists.HandListError, msg):
                hand_lists.read_mast_cells(self.folder(lambda t, row=row: t + row + "\n"))
        cell = hand_lists.read_mast_cells(self.folder(lambda t: t + "Mast 99L, 1 ,1,LEFT,W,d1,IH1,L,R,\n"))[-1]
        self.assertEqual((cell.x, cell.y, cell.uss_head, cell.sig_location, cell.sig_orient), (1, 1, "IH1", "L", "R"))

    def test_layout_facts_reads_through_it(self):
        import layout_facts

        self.assertIs(layout_facts.MastCell, hand_lists.MastCell)
        self.assertEqual(layout_facts.load_mast_cells(), hand_lists.read_mast_cells())
        self.assertEqual(layout_facts.load_uss_plants(), hand_lists.read_uss_plants())


class RetiredMasts(Temp):
    """read_retired_masts (step 13): the committed file reads, a bad row stops, and virtual_mast_names.read_retired wraps it."""

    def test_the_committed_file(self):
        retired = hand_lists.read_retired_masts()
        self.assertTrue(retired)
        self.assertTrue(all(m.startswith("Mast ") for m in retired))
        import virtual_mast_names
        from map_error import MapError

        self.assertEqual(virtual_mast_names.read_retired(), retired)
        self.assertEqual(virtual_mast_names.RETIRED, hand_lists.RETIRED_MASTS)
        path = self.copy(hand_lists.RETIRED_MASTS, lambda t: t.replace("system_name", "sysname", 1))
        with self.assertRaisesRegex(hand_lists.HandListError, f"{hand_lists.RETIRED_MASTS.name}: columns"):
            hand_lists.read_retired_masts(path)
        with self.assertRaisesRegex(MapError, f"{hand_lists.RETIRED_MASTS.name}: columns"):
            virtual_mast_names.read_retired(path)

    def test_an_ordinal_given_twice_stops_naming_the_line(self):
        first = next(iter(hand_lists.read_retired_masts().items()))
        path = self.copy(hand_lists.RETIRED_MASTS, lambda t: t + f"Mast 999X,{first[1]},,\n")
        with self.assertRaisesRegex(hand_lists.HandListError, r"line \d+: 'Mast 999X' .* reuses an ordinal"):
            hand_lists.read_retired_masts(path)


class SheetRows(Temp):
    def test_the_committed_file_and_build_staging_sets(self):
        rows = hand_lists.read_sheet_rows()
        self.assertTrue(rows)
        self.assertTrue(all(set(hand_lists.SHEET_COLUMNS) <= set(r) for _line, r in rows))
        import build_station_sets

        _areas, stations = build_station_sets.read_masters()
        named = []
        for level in (1, 2):
            mine = build_station_sets.read_masters(level=level)[1]
            named += [s.name for s in build_station_sets.read_sheets(mine, level=level)]
        self.assertEqual(named, [r["sheet"] for _l, r in rows])
        path = self.copy(hand_lists.SHEETS_FILE, lambda t: t.replace("stations", "stops", 1))
        with self.assertRaisesRegex(railroad.FactsError, "no column stations"):
            hand_lists.read_sheet_rows(path)
        with self.assertRaisesRegex(build_station_sets.SetsError, "no column stations"):
            build_station_sets.read_sheets(stations, path)


class PanelItems(Temp):
    def test_the_committed_file_and_panel_items_load(self):
        data = hand_lists.read_panel_items()
        self.assertTrue(data["items"])
        import panel_items

        self.assertEqual(panel_items.ITEMS, hand_lists.PANEL_ITEMS)
        self.assertEqual(panel_items.load(), panel_items.load(hand_lists.PANEL_ITEMS))
        self.assertEqual(panel_items.load()["items"], data["items"])

    def test_a_file_that_does_not_parse_stops(self):
        path = self.copy(hand_lists.PANEL_ITEMS, lambda t: t[:-10])
        with self.assertRaisesRegex(hand_lists.HandListError, f"cannot read {hand_lists.PANEL_ITEMS.name}"):
            hand_lists.read_panel_items(path)
        import panel_items

        with self.assertRaisesRegex(panel_items.ItemsError, f"cannot read {hand_lists.PANEL_ITEMS.name}"):
            panel_items.load(path)
        with self.assertRaisesRegex(panel_items.ItemsError, "cannot read"):
            panel_items.load(self.tmp / "none.json")


class PanelLamps(Temp):
    def test_the_committed_file(self):
        lamps = hand_lists.read_panel_lamps()
        self.assertEqual([lamp.system_name for lamp in lamps], ["M2S1567", "IS:SML_MODE", "IS:TRACK_POWER", "IH9990"])
        self.assertEqual({(lamp.layer, lamp.icon) for lamp in lamps}, {("sensor", "sensor"), ("head", "signalhead")})

    def stops(self, edit, pattern: str) -> None:
        path = self.copy(hand_lists.PANEL_LAMPS, edit)
        with self.assertRaisesRegex(hand_lists.HandListError, pattern):
            hand_lists.read_panel_lamps(path)

    def test_a_missing_file_stops(self):
        with self.assertRaisesRegex(hand_lists.HandListError, "cannot read none.csv"):
            hand_lists.read_panel_lamps(self.tmp / "none.csv")

    def test_a_missing_column_stops(self):
        self.stops(lambda t: t.replace(",jmri_comment", "", 1), r"columns \[.*\], not \[")

    def test_a_short_row_stops(self):
        self.stops(lambda t: t.rstrip("\n") + "\nIS:X,sensor\n", r"line 6: not 7 fields")

    def test_an_empty_cell_stops(self):
        self.stops(lambda t: t.replace(",Bridge HBLOOP,", ",,", 1), r"line 2: user_name empty")

    def test_a_system_name_listed_twice_stops(self):
        self.stops(
            lambda t: t.replace("IS:TRACK_POWER", "IS:SML_MODE", 1),
            r"line 4: system_name 'IS:SML_MODE' is listed twice",
        )

    def test_a_user_name_listed_twice_stops(self):
        self.stops(
            lambda t: t.replace(",Track Power,", ",SML Mode,", 1), r"line 4: user_name 'SML Mode' is listed twice"
        )

    def test_an_unknown_layer_stops(self):
        self.stops(lambda t: t.replace("IH9990,head,", "IH9990,mast,", 1), r"line 5: layer 'mast' is not one of")

    def test_an_icon_not_its_layers_stops(self):
        self.stops(
            lambda t: t.replace(",field,signalhead,", ",field,sensor,", 1),
            r"line 5: icon 'sensor'; a head lamp's is signalhead",
        )

    def test_an_unknown_assignment_stops(self):
        self.stops(lambda t: t.replace(",virtual,", ",spare,", 1), r"line 3: assignment 'spare' is not one of")

    def test_a_file_with_no_lamps_stops(self):
        self.stops(lambda t: t.splitlines()[0] + "\n", "no lamps")


class SourcesStations(unittest.TestCase):
    def test_the_stations_file_is_a_source(self):
        self.assertEqual(railroad.Sources.under(Path("/x")).stations, Path("/x/schematic/stations.csv"))
        self.assertTrue(railroad.Sources.under().stations.is_file())


if __name__ == "__main__":
    unittest.main()
