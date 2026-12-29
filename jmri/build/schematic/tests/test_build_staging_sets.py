"""build_staging_sets.py: stations.csv and sheets.csv give staging's control points (desk areas), stations and sheets in every place they are
read, drift is caught by --check, and a bad master row stops with the file and line."""

import contextlib
import io
import json
import shutil
import sys
import tempfile
import unittest
from pathlib import Path
from unittest import mock

sys.path[:0] = [
    str(p / "tools/hartlib/src") for p in Path(__file__).resolve().parents if (p / "tools/hartlib/src").is_dir()
][:1] or sys.exit(f"no tools/hartlib/src above {__file__}")
import hartlib.root  # noqa: E402

hartlib.root.use("jmri/build/schematic")
import build_staging_sets as S  # noqa: E402
from hartlib.layout import devices  # noqa: E402  (build_staging_sets put hartlib on the path)

HEAD = "level,station,switches,tracks,desk_code,notes\n"
ID_HEAD = "station_id," + HEAD  # a stations.csv a sheet can name its stations from
SHEET_HEAD = "sheet_id,level,sheet,stations,notes\n"
SWITCHES = {n: (n,) for n in ("1", "3", "5")}
KINDS = ("plan_overrides", "plan_generated", "preferences", "preferences_generated")  # the layer files it reads


class Tmp(unittest.TestCase):
    def setUp(self):
        self.tmp = Path(tempfile.mkdtemp())
        self.addCleanup(shutil.rmtree, self.tmp)

    def write(self, name, text):
        p = self.tmp / name
        p.write_text(text, encoding="utf-8")
        return p


class RealFiles(unittest.TestCase):
    def test_a_sheet_is_the_sorted_union_of_its_stations(self):
        _cps, stations = S.read_masters()
        by = {s.name: s for s in S.read_sheets(stations)}
        self.assertEqual(S.sheet_switches(by["South Yard"], stations), ["7", "9", "11", "13", "15", "17", "19", "21"])
        self.assertEqual(len(S.sheet_switches(by["Staging level"], stations)), 20)

    def test_check_is_quiet_when_current_and_names_a_stale_file(self):
        with contextlib.redirect_stdout(io.StringIO()):
            self.assertEqual(S.main(["--check"]), 0)
        tmp = Path(tempfile.mkdtemp())
        self.addCleanup(shutil.rmtree, tmp)
        for kind in KINDS:
            shutil.copyfile(S.layer_files.path(kind, S.pd.DATA), S.layer_files.path(kind, tmp))
        over = S.layer_files.read("plan_generated", "staging", tmp)
        over["control_points"]["Brick"]["switches"] = ["1"]
        S.layer_files.write_generated({"staging": over}, tmp)
        err = io.StringIO()
        with mock.patch.object(S.pd, "DATA", tmp), contextlib.redirect_stderr(err):
            self.assertEqual(S.main(["--check"]), 1)
        self.assertIn("plan_generated.json is stale", err.getvalue())
        self.assertNotIn("preferences", err.getvalue())

    def test_writes_only_staging_sections_of_the_generated_files(self):
        got = S.wanted()
        self.assertEqual(sorted(p.name for p in got), ["plan_generated.json", "preferences_generated.json"])
        for p, text in got.items():
            whole = json.loads(text)
            self.assertEqual(
                whole.get("main_upper"), json.loads(p.read_text(encoding="utf-8")).get("main_upper"), p.name
            )

    def test_detail_sheets_reach_the_merged_preferences_and_not_the_hand_file(self):
        self.assertNotIn("detail_sheets", S.layer_files.read("preferences", "staging"))
        merged = S.layer_files.merged(kind="preferences")["staging"]["detail_sheets"]
        self.assertEqual(merged["South Yard"], ["7", "9", "11", "13", "15", "17", "19", "21"])
        self.assertNotIn("detail_sheets", S.layer_files.read("preferences", "main_upper"))
        upper = S.layer_files.merged(kind="preferences")["main_upper"]["detail_sheets"]
        self.assertEqual(sorted(upper), ["Coke Works", "Main level"])

    def test_a_hand_detail_sheets_in_staging_stops(self):
        tmp = Path(tempfile.mkdtemp())
        self.addCleanup(shutil.rmtree, tmp)
        for kind in KINDS:
            shutil.copyfile(S.layer_files.path(kind, S.pd.DATA), S.layer_files.path(kind, tmp))
        prefs = S.layer_files.read("preferences", "staging", tmp)
        prefs["detail_sheets"] = {"Barn": ["7"]}
        S.layer_files.write({("preferences", "staging"): prefs}, tmp)
        with self.assertRaisesRegex(S.SetsError, r"preferences.json\[staging\] holds detail_sheets: .*delete the hand"):
            S.wanted(tmp)

    def test_a_hand_note_alone_does_not_stop(self):
        tmp = Path(tempfile.mkdtemp())
        self.addCleanup(shutil.rmtree, tmp)
        for kind in KINDS:
            shutil.copyfile(S.layer_files.path(kind, S.pd.DATA), S.layer_files.path(kind, tmp))
        prefs = S.layer_files.read("preferences", "staging", tmp)
        prefs["_detail_sheets"] = "a hand note"
        S.layer_files.write({("preferences", "staging"): prefs}, tmp)
        S.wanted(tmp)  # no SetsError: a note hides no drawn value

    def test_a_missing_generated_preferences_file_stops_clearly(self):
        tmp = Path(tempfile.mkdtemp())
        self.addCleanup(shutil.rmtree, tmp)
        for kind in KINDS[:-1]:
            shutil.copyfile(S.layer_files.path(kind, S.pd.DATA), S.layer_files.path(kind, tmp))
        with self.assertRaisesRegex(S.SetsError, "preferences_generated.json: cannot be read"):
            S.wanted(tmp)

    def test_a_missing_section_stops_clearly(self):
        tmp = Path(tempfile.mkdtemp())
        self.addCleanup(shutil.rmtree, tmp)
        for kind in ("plan_generated", "preferences", "preferences_generated"):
            whole = S.layer_files.read_file(kind, S.pd.DATA)
            del whole["staging"]
            S.layer_files.path(kind, tmp).write_text(S.layer_files.dumps(whole), encoding="utf-8")
        with self.assertRaisesRegex(S.SetsError, "no section 'staging'"):
            S.wanted(tmp)


class BadMasters(Tmp):
    def masters(self, body):
        return S.read_masters(self.write("stations.csv", HEAD + body), SWITCHES)

    def assertStops(self, call, *words):
        with self.assertRaises(S.SetsError) as ctx:
            call()
        for w in words:
            self.assertIn(w, str(ctx.exception))

    def test_a_good_file_reads(self):
        cps, stations = self.masters('1,A,"1,3",,AA,\n1,B,5,,BB,\n')
        self.assertEqual([(c.name, c.switches) for c in cps], [("A", ("1", "3")), ("B", ("5",))])
        self.assertEqual([s.name for s in stations], ["A", "B"])

    def test_a_nested_station_gives_its_switches_to_its_own_control_point(self):
        cps, stations = self.masters('1,A,"1,3,5",,AA,\n1,B,"3,5",,BB,\n')
        self.assertEqual([(c.name, c.switches) for c in cps], [("A", ("1",)), ("B", ("3", "5"))])
        self.assertEqual([s.switches for s in stations], [("1", "3", "5"), ("3", "5")])

    def test_an_unknown_switch_names_file_and_line(self):
        self.assertStops(
            lambda: self.masters('1,A,"1,3",,AA,\n1,B,"5,99",,BB,\n'),
            "stations.csv line 3 (B)",
            "switch 99 is no staging switch",
        )

    def test_overlapping_stations_name_both(self):
        self.assertStops(
            lambda: self.masters('1,A,"1,3",,AA,\n1,B,"3,5",,BB,\n'),
            "stations.csv lines 2 and 3",
            "A and B",
            "share switch 3",
        )

    def test_a_staging_switch_in_no_desk_area_stops(self):
        self.assertStops(lambda: self.masters('1,A,"1,3",,AA,\n'), "switch(es) 5 are in no desk area")

    def test_a_station_with_no_code_stops(self):
        self.assertStops(lambda: self.masters('1,A,"1,3",,,\n1,B,5,,BB,\n'), "stations.csv line 2 (A)", "no desk code")

    def test_station_tracks_blank_none_and_ids_named_by_the_store(self):
        # the tracks cell gives block IDs; their names are the name store's (the field file beside the schematic
        # folder, else the generated file), so a rename there renames the station's tracks with no row changed
        folder = self.tmp / "schematic"
        folder.mkdir()
        for name in (devices.FIELD_FILE, devices.GENERATED_FILE):
            shutil.copyfile(devices.field_path().parent / name, self.tmp / name)
        path = folder / "stations.csv"
        path.write_text(
            HEAD + '1,One,1,,AA,\n1,Two,3,none,AA,\n1,Three,5,"block:3B-end;block:3C-end",BB,\n', encoding="utf-8"
        )
        _cps, stations = S.read_masters(path, SWITCHES)
        self.assertEqual([s.tracks for s in stations], [None, (), ("W-1", "W-2")])
        field = self.tmp / devices.FIELD_FILE
        field.write_text(field.read_text(encoding="utf-8").replace(",Track W-1,", ",Track Brick 1,"), encoding="utf-8")
        _cps, stations = S.read_masters(path, SWITCHES)
        self.assertEqual(stations[2].tracks, ("Brick 1", "W-2"))

    def test_a_station_track_by_name_or_unknown_id_stops(self):
        self.assertStops(
            lambda: self.masters('1,One,"1,3",,AA,\n1,Three,5,"W-1;W-2",BB,\n'),
            "stations.csv line 3 (Three)",
            "block IDs",
            "'W-1'",
        )
        folder = self.tmp / "schematic"
        folder.mkdir()
        shutil.copyfile(devices.field_path(), self.tmp / devices.FIELD_FILE)
        shutil.copyfile(devices.field_path().parent / devices.GENERATED_FILE, self.tmp / devices.GENERATED_FILE)
        path = folder / "stations.csv"
        path.write_text(HEAD + '1,One,"1,3",,AA,\n1,Three,5,block:3X-end,BB,\n', encoding="utf-8")
        self.assertStops(
            lambda: S.read_masters(path, SWITCHES), "stations.csv line 3 (Three) tracks", "block:3X-end is no block"
        )

    def id_masters(self, body):
        return S.read_masters(self.write("stations.csv", ID_HEAD + body), SWITCHES)

    def test_a_sheet_naming_no_station_stops(self):
        _cps, stations = self.id_masters('st:one,1,One,"1,3,5",,AA,\n')
        path = self.write("sheets.csv", SHEET_HEAD + "sheet:s,1,S,st:one;st:nowhere,\n")
        self.assertStops(lambda: S.read_sheets(stations, path), "sheets.csv line 2", "st:nowhere is no station_id")
        path = self.write("sheets.csv", SHEET_HEAD + "sheet:s,1,S,One,\n")  # a name, not its id
        self.assertStops(lambda: S.read_sheets(stations, path), "sheets.csv line 2", "One is no station_id")

    def test_a_sheet_names_its_stations_by_station_id(self):
        _cps, stations = self.id_masters('st:one,1,One,"1,3",,AA,\nst:two,1,Two,5,,BB,\n')
        path = self.write("sheets.csv", SHEET_HEAD + "sheet:both,1,Both,st:two;st:one,\n")
        [sheet] = S.read_sheets(stations, path)
        self.assertEqual((sheet.sheet_id, sheet.name, sheet.stations), ("sheet:both", "Both", ("Two", "One")))
        self.assertEqual(S.sheet_switches(sheet, stations), ["1", "3", "5"])

    def test_a_bad_or_repeated_sheet_id_stops(self):
        _cps, stations = self.id_masters('st:one,1,One,"1,3,5",,AA,\n')
        for body in ("Sheet:S,1,S,st:one,\n", ",1,S,st:one,\n", "sheet:s,1,S,st:one,\nsheet:s,1,T,st:one,\n"):
            with self.subTest(body=body):
                path = self.write("sheets.csv", SHEET_HEAD + body)
                self.assertStops(lambda: S.read_sheets(stations, path), "sheet_id")

    def test_the_real_sheets_have_ids(self):
        _cps, stations = S.read_masters()
        ids = [s.sheet_id for s in S.read_sheets(stations)]
        self.assertEqual(len(ids), len(set(ids)))
        self.assertIn("sheet:south-yard", ids)

    def test_a_level_2_station_is_built_as_a_lower_level_one(self):
        """Stations, desk areas and sheets of main and upper go to the main_upper section, a crossover by its halves."""
        labels = {"107": ("107",), "119": ("119A", "119B")}
        path = self.write("stations.csv", ID_HEAD + 'st:one,1,One,"1,3,5",,AA,\nst:yard,2,Yard,"119,107",none,YD,\n')
        areas, stations = S.read_masters(path, labels, level=2)
        keys = S.generated_keys(areas, stations)
        self.assertEqual(keys["control_points"], {"Yard": {"switches": ["119A", "119B", "107"], "code": "YD"}})
        self.assertEqual(keys["stations"], {"Yard": ["119A", "119B", "107"]})
        sheets = self.write("sheets.csv", SHEET_HEAD + "sheet:one,1,One,st:one,\nsheet:yard,2,Yard,st:yard,\n")
        [sheet] = S.read_sheets(stations, sheets, level=2)
        self.assertEqual(S.sheet_switches(sheet, stations), ["107", "119A", "119B"])
        self.assertEqual(S.built_sections(path, sheets), ["staging", "main_upper"])
        self.assertStops(
            lambda: S.read_masters(path, {"107": ("107",)}, level=2), "line 3 (Yard): switch 119 is no main"
        )
        self.assertStops(
            lambda: S.read_masters(path, {**labels, "111": ("111",)}, level=2),
            "main switch(es) 111 are in no desk area",
        )

    def test_the_real_main_switches_are_labelled_by_their_numbers(self):
        """The main level has no crossover: each switch is its own one label."""
        self.assertEqual(S.switch_labels(level=2), {str(n): (str(n),) for n in range(101, 146, 2)})

    def test_a_section_with_no_row_is_not_built(self):
        stations = self.write("stations.csv", ID_HEAD + 'st:one,1,One,"1,3,5",,AA,\n')
        sheets = self.write("sheets.csv", SHEET_HEAD + "sheet:one,1,One,st:one,\n")
        self.assertEqual(S.built_sections(stations, sheets), ["staging"])
        self.assertEqual(S.built_sections(), ["staging", "main_upper"])  # the committed files name both levels

    def test_a_sheet_of_another_level_or_none_stops(self):
        _cps, stations = self.id_masters('st:one,1,One,"1,3,5",,AA,\n')
        path = self.write("sheets.csv", SHEET_HEAD + "sheet:upper,3,Upper level,st:one,\n")
        self.assertStops(lambda: S.read_sheets([], path, level=3), "sheets.csv line 2", "st:one is no station_id")
        self.assertEqual(S.read_sheets(stations, path), [])
        path = self.write("sheets.csv", SHEET_HEAD + "sheet:s,1.0,S,st:one,\n")
        self.assertStops(
            lambda: S.read_sheets(stations, path), "sheets.csv line 2 (S)", "level is a whole number, not '1.0'"
        )
        path = self.write("sheets.csv", SHEET_HEAD + "sheet:s,01,S,st:one,\n")
        self.assertEqual([x.name for x in S.read_sheets(stations, path)], ["S"])

    def test_a_missing_column_stops(self):
        path = self.write("stations.csv", 'level,station,switches,tracks,notes\n1,A,"1,3,5",,\n')
        self.assertStops(lambda: S.read_masters(path, SWITCHES), "no column desk_code")


if __name__ == "__main__":
    unittest.main()
