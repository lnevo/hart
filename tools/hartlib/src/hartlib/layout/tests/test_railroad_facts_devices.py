from __future__ import annotations

import json
import sys
import unittest
from dataclasses import replace
from pathlib import Path

sys.path[:0] = [
    str(p / "tools/hartlib/src") for p in Path(__file__).resolve().parents if (p / "tools/hartlib/src").is_dir()
][:1] or sys.exit(f"no tools/hartlib/src above {__file__}")
from hartlib.layout import devices  # noqa: E402
from hartlib.layout import railroad_facts as rf  # noqa: E402
from railroad_facts_tmp import Tmp  # noqa: E402


class Stations(Tmp):
    COLUMNS = rf.STATION_COLUMNS + rf.STATION_OPTIONAL
    ROWS = [
        dict(level=1, station="Brick", switches="1;3", desk_code="BK", desk_plate="yes"),
        dict(level=1, station="West Yard", switches="3", tracks="block:3B-end; block:3C-end", desk_code="BK"),
        dict(level=1, station="Plane", switches="5, 7", tracks="none", desk_code="PL", notes="n"),
    ]

    def path(self, *extra: dict, columns=COLUMNS) -> Path:
        return self.write_rows(
            "stations.csv", columns, self.ROWS + list(extra), dropped=set(self.COLUMNS) - set(columns)
        )

    def test_stations_and_their_tracks_cells(self) -> None:
        brick, west, plane = rf.read_stations(self.path())
        self.assertEqual(
            (brick.line, brick.level, brick.name, brick.switches, brick.desk_code, brick.desk_plate),
            (2, 1, "Brick", ("1", "3"), "BK", True),
        )
        self.assertEqual(
            (brick.track_ids, west.track_ids, plane.track_ids), (None, ("block:3B-end", "block:3C-end"), ())
        )
        self.assertEqual((plane.switches, plane.notes, west.desk_plate), (("5", "7"), "n", False))

    def test_no_desk_plate_column_puts_no_plate(self) -> None:
        p = self.path(columns=rf.STATION_COLUMNS)
        self.assertEqual([s.desk_plate for s in rf.read_stations(p)], [False] * 3)

    def test_a_bad_row_stops(self) -> None:
        ok = dict(level=1, switches="9", desk_code="BN")
        cases = (
            (ok | dict(station=""), r"line 5: the station has no name"),
            (ok | dict(station="Plane"), r"line 5: station 'Plane' is also on line 4"),
            (ok | dict(station="X", level=0), r"line 5 \(X\): level is 1, 2 or 3"),
            (ok | dict(station="X", switches=" ; "), r"line 5 \(X\): no switches"),
            (ok | dict(station="X", switches="9,9b"), r"switches is a list of switch numbers, not '9,9b'"),
            (ok | dict(station="X", switches="9;9"), r"lists switch 9 twice"),
            (ok | dict(station="X", desk_code=""), r"no desk code"),
            (ok | dict(station="X", desk_code="BN EH"), r"two desk codes in 'BN EH'"),
            (ok | dict(station="X", desk_code="Bn"), r"desk code 'Bn' is not capital letters"),
            (ok | dict(station="X", desk_plate="no"), r"desk_plate is yes or empty, not 'no'"),
            (ok | dict(station="X", tracks="block:a;"), r"has an empty entry"),
            (ok | dict(station="X", tracks="Track W-1"), r"not 'Track W-1'"),
            (ok | dict(station="X", tracks="block:a;block:a"), r"tracks lists a block twice"),
        )
        for row, pattern in cases:
            with self.subTest(row):
                self.fails(lambda: rf.read_stations(self.path(row)), pattern)


def os_row(switch: int, os_block: str, os_id: str, line: int = 4) -> rf.SwitchRow:
    return rf.SwitchRow(
        line=line,
        level=1,
        switch=switch,
        half="",
        os_block=os_block,
        closed_leg="",
        thrown_leg="",
        hand="",
        hand_source="",
        area="",
        le_ident="",
        cats_inverted="",
        ctc_is="",
        ctc_signals="",
        notes="",
        os_id=os_id,
    )


class OsLabel(unittest.TestCase):
    WHERE = Path("switches.csv")

    def test_a_switchs_one_os_block(self) -> None:
        self.assertEqual(rf.os_label(os_row(19, "OS Switch 19", "os:19"), self.WHERE), "19")
        self.assertEqual(rf.os_label(os_row(19, "Track Coal", "os:19"), self.WHERE), "19")  # renamed
        self.assertEqual(rf.os_label(os_row(19, "OS Switch 3", "os:19"), self.WHERE), "19")  # another number
        with self.assertRaisesRegex(
            rf.FactsError,
            r"switches.csv line 4 \(Switch 19\): os:19:B is named "
            r"'Track Coal', which gives no label",
        ):
            rf.os_label(os_row(19, "Track Coal", "os:19:B"), self.WHERE)

    def test_a_crossover_half_by_its_letter(self) -> None:
        letters = {("1", "os:7:A-13C"): "a", ("1", "os:7:A-5B"): "b", ("1", "os:23:A-1C"): "a"}
        self.assertEqual(rf.os_label(os_row(7, "OS Switch 7", "os:7:A-13C"), self.WHERE, letters), "7")
        self.assertEqual(rf.os_label(os_row(7, "OS Switch 7b", "os:7:A-5B"), self.WHERE, letters), "7b")
        self.assertEqual(rf.os_label(os_row(23, "OS Switch 23a", "os:23:A-1C"), self.WHERE, letters), "23a")
        # the letter is the ID's, never the name's
        self.assertEqual(rf.os_label(os_row(7, "OS Switch 7", "os:7:A-5B"), self.WHERE, letters), "7b")
        calls = []
        self.assertEqual(
            rf.os_label(os_row(7, "OS Switch 7b", "os:7:A-5B"), self.WHERE, lambda: calls.append(1) or letters), "7b"
        )
        self.assertEqual(calls, [1])

    def test_a_half_with_no_letter_stops(self) -> None:
        for letters in (None, {}):
            with self.assertRaisesRegex(
                rf.FactsError,
                r"line 4 \(Switch 7\): os:7:A-5B \(OS Switch 7b\) is a "
                "crossover half with no crossover_half row",
            ):
                rf.os_label(os_row(7, "OS Switch 7b", "os:7:A-5B"), self.WHERE, letters)

    def test_half_text(self) -> None:
        self.assertEqual(rf.half_text(7, "OS Switch 7", "a"), "7")
        self.assertEqual(rf.half_text(7, "OS Switch 7", "b"), "7b")
        self.assertEqual(rf.half_text(7, "Track Scale", "a"), "7a")


# ---------------------------------------------------------------- plan overrides and block lengths


class PlanOverrides(Tmp):
    def path(self, main_upper: dict) -> Path:
        node = {"kind": "switch", "label": "T7", "xy": [12.0, 24.0], "z": 0.0}
        self.write("inputs/main.json", json.dumps({"nodes": {"N7": node}, "edges": []}))
        return self.write(
            "plan_overrides.json", json.dumps({"_sections": True, "staging": {}, "main_upper": main_upper})
        )

    def test_the_section_and_its_relabel_map(self) -> None:
        place = {"cm": [2.5, 5.1], "z": 0.0, "label": "107"}
        edits = [{"op": "relabel", "places": [place]}, {"op": "end", "ends": []}]
        got = rf.read_plan_overrides(self.path({"edits": edits, "other": 1}))
        self.assertEqual(
            (got.relabel, got.edits, got.data["other"], got.sheet, got.name),
            ({"T7": "107"}, tuple(edits), 1, "main_upper", "plan_overrides.json[main_upper]"),
        )

    def test_edits_need_one_relabel_with_places(self) -> None:
        cases = (
            ({"edits": {}}, "`edits` is a list of objects with an `op`"),
            ({"edits": [{"op": 3}]}, "`edits` is a list of objects with an `op`"),
            ({"edits": [{"op": "end"}]}, r"0 relabel edits; it needs exactly one"),
            ({"edits": [{"op": "relabel", "map": {"T7": "107"}}]}, r"a relabel edit needs `places`"),
        )
        for section, pattern in cases:
            with self.subTest(section):
                self.fails(lambda: rf.read_plan_overrides(self.path(section)), pattern)


# ---------------------------------------------------------------- the device map's rows


def device(**cells) -> dict:
    return dict.fromkeys(rf.DEVICE_COLUMNS, "") | cells


class DeviceFacts(unittest.TestCase):
    def test_good_rows_have_no_problems(self) -> None:
        for r in (
            device(layer="occupancy", blocks="Track 1-3", detector="planned", system_name="M2S1"),
            device(layer="occupancy", blocks="Track 1-3", detector="none"),
            device(layer="block", stop="yes"),
            device(layer="block"),
            device(layer="mast", facing="Track 1-3", switch="7", dir="east", protects="Track 3-5"),
            device(layer="head"),
            device(layer="turnout"),
        ):
            with self.subTest(r["layer"]):
                self.assertEqual(rf.device_facts(r), [])

    def test_each_problem_is_named(self) -> None:
        cases = (
            (device(layer="block", facing="Track 1-3", detector="none"), ["a block row has detector, facing"]),
            (device(layer="occupancy", detector="none"), ["an occupancy row names no blocks"]),
            (
                device(layer="occupancy", blocks="T", detector="maybe"),
                ["detector 'maybe' is not one of wired, planned, not_wired, none"],
            ),
            (
                device(layer="occupancy", blocks="T", detector="wired"),
                ["a wired detector needs system name (it has '')"],
            ),
            (
                device(layer="occupancy", blocks="T", detector="not_wired", system_name="M2S1"),
                ["a not_wired detector has no system name (it has 'M2S1')"],
            ),
            (device(layer="block", stop="no"), ["stop 'no' is not yes or empty"]),
            (
                device(layer="mast", switch="7a", dir="north"),
                [
                    "a mast row names no facing block",
                    "switch '7a' is not a switch number",
                    "dir 'north' is not one of east, west",
                ],
            ),
        )
        for r, want in cases:
            with self.subTest(want):
                self.assertEqual(rf.device_facts(r), want)


def drow(layer: str, user: str, role: str, **cells) -> rf.DeviceRow:
    return rf.DeviceRow(level=2, layer=layer, user_name=user, role=role, **cells)


class DeviceRows(unittest.TestCase):
    def test_a_rows_lists_and_assignment(self) -> None:
        r = drow(
            "mast",
            "Mast 2L",
            "home",
            protects="Track A; Track B",
            blocks="Track C;",
            trial_name="Track 1-3, ,Track 3-5",
        )
        self.assertEqual(
            (r.protected, r.served, r.trial),
            (["Track A", "Track B"], ["Track C"], frozenset({"Track 1-3", "Track 3-5"})),
        )
        self.assertFalse(r.swapped)
        self.assertTrue(replace(r, assignment="field").swapped)
        self.assertFalse(replace(r, assignment="virtual").swapped)

    def test_from_dict_reads_the_level_as_a_number_and_the_rest_as_text(self) -> None:
        r = rf.DeviceRow.from_dict(
            {"level": "3", "layer": "turnout", "user_name": "Switch 201", "role": "turnout", "dcc": 201, "line": 99},
            line=7,
        )
        self.assertEqual((r.level, r.dcc, r.line), (3, "201", 7))

    def test_two_rows_are_equal_by_every_field(self) -> None:
        r = drow("mast", "Mast 2L", "home", comment="built", line=5, written_by="build_masts.py")
        self.assertEqual(r, replace(r))
        self.assertEqual(hash(r), hash(replace(r)))
        self.assertNotEqual(r, replace(r, line=6))  # two rows also hold line and comment to each other
        self.assertNotEqual(r, replace(r, comment=""))
        self.assertNotEqual(r, r.cells())  # a row is not its cells

    def test_cells_are_the_row_as_the_master_holds_it(self) -> None:
        r = drow("mast", "Mast 2L", "home", comment="built", line=5, written_by="build_masts.py", dir="east")
        cells = r.cells()
        self.assertEqual(list(cells), list(devices.COLUMNS))  # every column, in file order
        self.assertEqual((cells["level"], cells["layer"], cells["dir"], cells["notes"]), ("2", "mast", "east", ""))
        self.assertNotIn("comment", cells)  # built text and the place are no columns
        self.assertNotIn("line", cells)
        self.assertTrue(all(isinstance(v, str) for v in cells.values()))
        self.assertEqual(r.level_cell, "2")
        cells["dir"] = "west"  # a new dict: the row stays as it was
        self.assertEqual((r.dir, r.cells()["dir"]), ("east", "east"))
        self.assertIsNot(r.cells(), r.cells())

    def test_cells_read_back_to_the_same_row(self) -> None:
        cells = dict.fromkeys(devices.COLUMNS, "") | dict(
            level="3", layer="block", role="track", id="block:7", user_name="Track 7", blocks="Track 7"
        )
        r = rf.MasterRow.from_master(cells, 9, "here")
        self.assertEqual(r.cells(), cells)
        self.assertEqual(rf.MasterRow.from_master(r.cells(), 9, "here"), r)
        store = cells | dict(level="", role="", id="", assignment="field", jmri_name="IS9", system_name="IS9")
        kept = rf.MasterRow.from_master(store, 5, "here")  # a Store's level-less row: level ""
        self.assertEqual((kept.level_cell, kept.cells()), ("", store))

    def test_from_master_reads_a_master_rows_text(self) -> None:
        cells = dict.fromkeys(devices.COLUMNS, "") | dict(
            level="1", layer="block", role="os", id="os:1", user_name="OS Switch 1"
        )
        r = rf.MasterRow.from_master(cells, 4, "here")
        self.assertIsInstance(r, rf.DeviceRow)
        self.assertEqual((r.level, r.line, r.id, r.cells()), (1, 4, "os:1", cells))
        store = cells | dict(level="", role="", id="", assignment="field", jmri_name="IS9", system_name="IS9")
        kept = rf.MasterRow.from_master(store, 5, "here")  # a Store's level-less row: no level, no role
        self.assertNotIsInstance(kept, rf.DeviceRow)
        self.assertEqual((kept.level, kept.level_cell, kept.role), (None, "", ""))
        with self.assertRaisesRegex(rf.FactsError, "here: level is 1, 2 or 3"):
            rf.MasterRow.from_master(cells | {"level": "4"}, 6, "here")
        with self.assertRaisesRegex(rf.FactsError, "here: a device master row has no jmri_bean"):
            rf.MasterRow.from_master({k: v for k, v in cells.items() if k != "jmri_bean"}, 7, "here")
        with self.assertRaisesRegex(rf.FactsError, "has role ''"):
            rf.MasterRow.from_master(cells | {"role": ""}, 8, "here")

    def test_the_merged_view_is_device_rows(self) -> None:
        rows = devices.load()
        self.assertTrue(rows and all(isinstance(r, rf.DeviceRow) for r in rows))
        self.assertEqual([r.line for r in rows[:3]], [2, 3, 4])
        self.assertEqual(devices.index().lines[0], (2, rows[0]))

    def test_the_maps_views(self) -> None:
        t5 = drow("turnout", "Switch 5", "turnout")
        alias = drow("turnout", "DCC Switch 5", "lcc_alias")
        coal = drow("turnout", "Switch Coal", "turnout", id="switch:9")
        head = drow("head", "Head 2L", "head", system_name="IH402")
        dm = rf.DeviceMap(rows=[t5, alias, coal, head])
        self.assertEqual(dm.turnouts, {"5": t5, "9": coal})
        self.assertEqual(dm.heads_by_system, {"IH402": head})
        self.assertEqual((dm.of("turnout"), dm.of("mast")), ([t5, alias, coal], []))
        self.assertEqual(dm.by_user("head"), {"Head 2L": head})

    def test_turnout_switch_reads_the_id_else_the_name(self) -> None:
        for cells, want in (
            (dict(id="switch:12"), "12"),
            (dict(id="dcc:12"), "12"),
            (dict(id="block:12"), None),
            (dict(id="switch:12", user_name="Switch 4"), "12"),
            (dict(user_name="Switch 4"), "4"),
            (dict(user_name="DCC Switch 4"), "4"),
            (dict(user_name="Coal"), None),
            (dict(user_name="Switch 4a"), None),
        ):
            with self.subTest(cells):
                cells = dict(cells)
                r = drow("turnout", cells.pop("user_name", "Switch Coal"), "turnout", **cells)
                self.assertEqual(rf.turnout_switch(r), want)


class VirtualNames(unittest.TestCase):
    """check_virtual_names' head, mast and key rules (test_railroad.py holds the block, occupancy and turnout ones)."""

    def test_heads_by_their_user_names(self) -> None:
        self.assertEqual(
            rf.check_virtual_names([drow("head", "Head 108R Top", "head", jmri_name="IH:HART:C3:108R_Top")]), []
        )
        self.assertEqual(
            rf.check_virtual_names([drow("head", "Head 2L", "head", jmri_name="IH:HART:C3:2R")]),
            ["head Head 2L: jmri_name 'IH:HART:C3:2R', not IH:HART:C3:2L"],
        )
        bad = rf.check_virtual_names([drow("head", "Signal 2L", "head", jmri_name="IH:HART:C3:2L")])
        self.assertEqual(len(bad), 1)
        self.assertIn("head 'Signal 2L' is not named Head", bad[0])

    def test_an_owner_named_head_is_held_to_the_form_only(self) -> None:
        owner = {(2, "mast:1:B:west")}
        head = drow("head", "Head Coal", "head", jmri_name="IH:HART:C3:2L", id="mast:1:B:west:single")
        self.assertEqual(rf.check_virtual_names([head], owner), [])
        self.assertEqual(
            rf.check_virtual_names([replace(head, jmri_name="IH77")], owner),
            ["head Head Coal: jmri_name 'IH77' is no virtual head name"],
        )
        self.assertEqual(
            rf.check_virtual_names([replace(head, jmri_name="IH77")], owner, swapped={(2, "mast:1:B:west")}), []
        )

    def test_a_mast_with_no_virtual_name(self) -> None:
        self.assertEqual(
            rf.check_virtual_names([drow("mast", "Mast 2L", "home")]),
            ["mast rows: a virtual name is empty or given twice"],
        )

    def test_a_block_that_gives_no_sensor_key(self) -> None:
        rows = [drow("block", "Track 1/3", "track"), drow("occupancy", "BS 1/3", "track", jmri_name="IS:HART:C3:B:1/3")]
        bad = rf.check_virtual_names(rows)
        self.assertEqual(len(bad), 1)
        self.assertTrue(bad[0].startswith("block Track 1/3: block 'Track 1/3' gives no clean sensor key"), bad)


class JoinMainUpper(unittest.TestCase):
    def test_control_points_and_local_switches(self) -> None:
        cps = [rf.Interlocking(2, 2, "CP 101", ("101", "103"), "North")]
        local = [rf.LocalSwitch(7, "107", 2, "Yard", "a spur")]
        got = rf.join_main_upper(cps, local)
        self.assertEqual(
            got,
            {
                "101": rf.MainUpperSwitch("101", 2, "North", "CP 101"),
                "103": rf.MainUpperSwitch("103", 2, "North", "CP 101"),
                "107": rf.MainUpperSwitch("107", 2, "Yard", notes="a spur"),
            },
        )
        with self.assertRaisesRegex(
            rf.FactsError, r"switch 103 is in a control point and in mine.csv \(line 9, CP 101\)"
        ):
            rf.join_main_upper(cps, [rf.LocalSwitch(9, "103", 2, "Yard")], "mine.csv")


if __name__ == "__main__":
    unittest.main()
