"""Tests of make drift (ops/hart-ops/docs/drift.md)."""

import json
import shlex
import shutil
import subprocess
import sys
import tempfile
import unittest
from contextlib import redirect_stderr, redirect_stdout
from io import StringIO
from pathlib import Path
from typing import cast
from unittest import mock

sys.path[:0] = [
    str(p / "tools/hartlib/src") for p in Path(__file__).resolve().parents if (p / "tools/hartlib/src").is_dir()
][:1] or sys.exit(f"no tools/hartlib/src above {__file__}")
from hartlib.root import use  # noqa: E402

use("ops/lib")

use("ops/hart-ops/card_pipeline")

import car_compare  # noqa: E402
import drift  # noqa: E402
from drift_kinds import registry  # noqa: E402
from drift_kinds.core import Kind  # noqa: E402
from car_records import CarRow  # noqa: E402
from hartops import operations  # noqa: E402

LOCOS = [
    {"roster_id": "BO 2235", "road_name": "BO", "road_number": "2235", "dcc_address": "2235", "loco_type": "Diesel"},
    {"roster_id": "NWR 06", "road_name": "NWR", "road_number": "06", "dcc_address": "06", "loco_type": "Diesel"},
    {"roster_id": "CR 1993", "road_name": "CR", "road_number": "1993", "dcc_address": "1993", "loco_type": "Diesel"},
]
OPS_HEADER = '<?xml version="1.0" encoding="UTF-8"?>\n<operations-config>\n'


def write_locos(path: Path) -> None:
    lines = [",".join(operations.LOCO_COLUMNS)]
    lines += [",".join(row.get(c, "") for c in operations.LOCO_COLUMNS) for row in LOCOS]
    path.write_text("\n".join(lines) + "\n", encoding="utf-8")


def engines_xml(path: Path, *engines: str) -> Path:
    path.write_text(OPS_HEADER + "<engines>" + "".join(engines) + "</engines></operations-config>\n", encoding="utf-8")
    return path


def cars_xml(path: Path, *cars: str) -> Path:
    path.write_text(OPS_HEADER + "<cars>" + "".join(cars) + "</cars></operations-config>\n", encoding="utf-8")
    return path


def car_row(roster_id: str, road: str, number: str, car_type: str = "Boxcar") -> CarRow:
    return cast(CarRow, {"roster_id": roster_id, "roster_road": road, "road_number": number, "car_type": car_type})


class LocoDriftTests(unittest.TestCase):
    def setUp(self) -> None:
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.dir = Path(tmp.name)
        self.master = self.dir / "locos.csv"
        write_locos(self.master)
        self.roster = self.dir / "roster.xml"
        self.roster.write_text(
            "<roster-config><roster>"
            '<locomotive id="BO 2235" roadName="BO" roadNumber="2235" dccAddress="2235"/>'
            '<locomotive id="NWR 06" roadName="NWR" roadNumber="06" dccAddress="6"/>'
            '<locomotive id="CR 1993" roadName="CR" roadNumber="1993" dccAddress="1939"/>'
            "</roster></roster-config>\n",
            encoding="utf-8",
        )

    def test_a_dcc_address_with_a_leading_zero_matches_the_number_and_a_wrong_one_is_reported(self) -> None:
        roster = drift.loco_sides(self.master, self.roster, ())[0]
        self.assertEqual((roster.missing, roster.extra), ([], []))
        self.assertEqual(
            roster.mismatches, [{"car_id": "CR 1993", "field": "dccAddress", "repo": "1993", "tool": "1939"}]
        )

    def test_engine_roster_ids_are_road_and_number_without_a_space(self) -> None:
        ops = engines_xml(
            self.dir / "eng.xml",
            '<engine id="BO2235" roadName="BO" roadNumber="2235" type="Engine"/>',
            '<engine id="CWRY2091" roadName="CWRY" roadNumber="2091" type="Diesel"/>',
        )
        side = drift.loco_sides(self.master, self.roster, (ops,))[1]
        self.assertEqual(side.missing, ["CR1993", "NWR06"])
        self.assertEqual(side.extra, ["CWRY2091"])
        self.assertEqual(side.mismatches, [{"car_id": "BO2235", "field": "type", "repo": "Diesel", "tool": "Engine"}])

    def test_an_engine_listed_twice_is_drift(self) -> None:
        ops = engines_xml(
            self.dir / "eng.xml",
            '<engine id="BO2235" roadName="BO" roadNumber="2235" type="Diesel"/>',
            '<engine id="BO2235" roadName="BO" roadNumber="2236" type="Diesel"/>',
            '<engine roadName="X" roadNumber="1"/>',
        )
        side = drift.loco_sides(self.master, self.roster, (ops,))[1]
        self.assertEqual(side.duplicates, ["(no id)", "BO2235"])
        self.assertEqual(side.count, 3)

    def test_a_padded_roster_address_matches_the_number(self) -> None:
        self.roster.write_text(
            '<roster-config><locomotive id="NWR 06" roadName="NWR" roadNumber="06" dccAddress=" 06"/></roster-config>',
            encoding="utf-8",
        )
        self.assertEqual(drift.loco_sides(self.master, self.roster, ())[0].mismatches, [])

    def test_location_and_moves_of_an_engine_are_not_drift(self) -> None:
        ops = engines_xml(
            self.dir / "eng.xml",
            '<engine id="BO2235" roadName="BO" roadNumber="2235" type="Diesel" locationId="9" moves="40"/>',
        )
        self.assertEqual(drift.loco_sides(self.master, self.roster, (ops,))[1].mismatches, [])

    def test_type_is_the_engine_type_attribute_and_the_model_is_not_compared(self) -> None:
        ops = engines_xml(
            self.dir / "eng.xml",
            '<engine id="BO2235" roadName="BO" roadNumber="2235" type="Diesel" model="AS-16"/>',
            '<engine id="CR1993" roadName="CR" roadNumber="1993" type="Engine" model="Diesel"/>',
        )
        side = drift.loco_sides(self.master, self.roster, (ops,))[1]
        self.assertEqual(side.mismatches, [{"car_id": "CR1993", "field": "type", "repo": "Diesel", "tool": "Engine"}])

    def test_a_copy_with_a_note_prints_it_above_its_counts(self) -> None:
        ops = engines_xml(self.dir / "eng.xml", '<engine id="BO2235" roadName="BO" roadNumber="2235" type="Diesel"/>')
        with mock.patch.dict(drift.COPY_NOTES, {drift.rel(ops): "a snapshot no step writes"}):
            side = drift.loco_sides(self.master, self.roster, (ops,))[1]
        self.assertEqual(side.note, "a snapshot no step writes")
        lines = drift.report([side])
        self.assertEqual(lines[2:4], ["  About this copy: a snapshot no step writes", "  Records there: 1"])

    def test_the_car_snapshot_has_a_note(self) -> None:
        self.assertIn(drift.rel(drift.CAR_ROSTERS[1]), drift.COPY_NOTES)

    def test_the_retired_engine_snapshot_is_not_a_copy(self) -> None:
        self.assertEqual(drift.ENGINE_ROSTERS, (drift.operations.ROSTERS["engines"],))
        self.assertFalse((drift.operations.HART_OPS_DATA / "OperationsEngineRoster.xml").exists())

    def test_the_writer_each_snapshot_note_names_writes_that_copy(self) -> None:
        writers = {
            "ops/hart-ops/data/OperationsCarRoster.xml": "ops/hart-ops/card_pipeline/export_operations_roster.py"
        }
        named = {path for path, note in drift.COPY_NOTES.items() if "no step writes" not in note}
        self.assertEqual(named, set(writers), "a COPY_NOTES entry that names a writer is listed in writers")
        for path, script in writers.items():
            self.assertIn(Path(script).name, drift.COPY_NOTES[path], f"update the COPY_NOTES entry of {path}")
            self.assertIn(Path(path).name, (drift.HART_ROOT / script).read_text(encoding="utf-8"), script)

    def test_a_missing_copy_is_listed_as_not_compared(self) -> None:
        side = drift.loco_sides(self.master, self.dir / "none.xml", ())[0]
        self.assertFalse(side.compared)
        self.assertEqual(side.drift, 0)


class CarDriftTests(unittest.TestCase):
    def setUp(self) -> None:
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.dir = Path(tmp.name)
        self.rows = [
            car_row("NW123", "NW", "123"),
            car_row("PRR5", "PRR", "5", "Gondola"),
            car_row("BO 2235", "BO", "2235", "Locomotive"),
        ]

    def test_missing_extra_and_road_number_differences(self) -> None:
        ops = cars_xml(
            self.dir / "cars.xml",
            '<car id="NW123" roadName="NW" roadNumber="124" type="Boxcar" locationId="3" load="L"/>',
            '<car id="WM9" roadName="WM" roadNumber="9" type="Boxcar"/>',
        )
        merged, live = drift.car_sides(self.rows, ops, (ops,))
        self.assertEqual(live.missing, ["PRR5"])
        self.assertEqual(live.extra, ["WM9"])
        self.assertEqual(live.mismatches, [{"car_id": "NW123", "field": "roadNumber", "repo": "123", "tool": "124"}])
        self.assertEqual(merged.missing, live.missing)

    def test_operations_pro_car_type_is_left_out_and_the_merged_roster_type_is_compared(self) -> None:
        ops = cars_xml(
            self.dir / "cars.xml",
            '<car id="NW123" roadName="NW" roadNumber="123" type="XM"/>',
            '<car id="PRR5" roadName="PRR" roadNumber="5" type="Gondola"/>',
        )
        merged, live = drift.car_sides(self.rows, ops, (ops,))
        self.assertEqual(live.drift, 0)
        self.assertEqual([d["field"] for d in merged.mismatches], ["type"])

    def test_locomotive_rows_of_the_car_master_are_not_cars(self) -> None:
        ops = cars_xml(self.dir / "cars.xml")
        self.assertNotIn("BO 2235", drift.car_sides(self.rows, ops, (ops,))[1].missing)


class ReportTests(unittest.TestCase):
    def sides(self) -> list[drift.Side]:
        side = drift.Side("car", "Operations Pro cars", "x.xml", count=2, missing=[f"C{n}" for n in range(25)])
        return [side, drift.Side("loco", "STS", "snap", compared=False, note="no locos")]

    def test_summary_totals_count_only_compared_sides(self) -> None:
        data = drift.summary(self.sides())
        zero = {"not_compared": 0, "duplicates": 0, "missing": 0, "extra": 0, "mismatches": 0}
        self.assertEqual(data["car"], zero | {"missing": 25})
        self.assertEqual(data["loco"], zero | {"not_compared": 1})
        json.dumps(data)

    def test_long_lists_are_cut_unless_all(self) -> None:
        self.assertIn("+5 more (--all)", "\n".join(drift.report(self.sides())))
        self.assertNotIn("more", "\n".join(drift.report(self.sides(), show_all=True)))
        self.assertIn("Not compared: no locos", "\n".join(drift.report(self.sides())))

    def test_json_dash_prints_only_the_summary(self) -> None:
        with (
            mock.patch.object(drift, "collect", return_value=self.sides()),
            redirect_stdout(StringIO()) as out,
        ):
            self.assertEqual(drift.main(["--json", "-"]), 0)
        self.assertEqual(json.loads(out.getvalue())["car"]["missing"], 25)

    def test_an_unwritable_json_file_exits_2(self) -> None:
        with (
            mock.patch.object(drift, "collect", return_value=self.sides()),
            redirect_stdout(StringIO()) as out,
            redirect_stderr(StringIO()),
        ):
            self.assertEqual(drift.main(["--json", "/nonexistent-dir/x/out.json"]), 2)
        self.assertEqual(out.getvalue(), "")

    def test_id_drift_leaves_locos_out_of_missing(self) -> None:
        self.assertEqual(car_compare.id_drift({"A", "L"}, {"L"}, {"B"}), (["A"], ["B"]))


class RegistryTests(unittest.TestCase):
    def test_the_registry_lists_every_kind_in_report_order(self) -> None:
        self.assertEqual(registry.names(), ("loco", "car", "train", "industry", "spot", "waybill"))

    def test_a_stub_kind_plugs_in_with_one_registry_line(self) -> None:
        stub = Kind("stub", lambda: [drift.Side("stub", "Stub copy", "stub.xml", count=1, missing=["S1"])])
        with mock.patch.object(registry, "KINDS", (stub,)), mock.patch.object(registry, "sts_sides", return_value=[]):
            with redirect_stdout(StringIO()) as out:
                self.assertEqual(drift.main(["--json", "-"]), 0)
            summary = json.loads(out.getvalue())
            with redirect_stdout(StringIO()) as out:
                self.assertEqual(drift.main([]), 0)
            text = out.getvalue()
        self.assertEqual(list(summary), ["stub", "sides"])
        self.assertEqual(summary["stub"]["missing"], 1)
        self.assertIn("stub: Stub copy (stub.xml)", text)
        self.assertIn("Total stubs: 1 missing", text)


class MakeTargetTests(unittest.TestCase):
    def test_recipe_is_silent_so_json_on_stdout_parses(self) -> None:
        root = next(p for p in Path(__file__).resolve().parents if (p / "Makefile").is_file())
        top = (root / "Makefile").read_text(encoding="utf-8").splitlines()
        makefiles = [root / "Makefile"] + [
            root / name for line in top if line.startswith("include ") for name in line.split()[1:]
        ]
        found = [
            lines
            for lines in (p.read_text(encoding="utf-8").splitlines() for p in makefiles)
            if any(line.startswith("drift:") for line in lines)
        ]
        self.assertEqual(len(found), 1, "exactly one makefile defines drift:")
        lines = found[0]
        start = next(i for i, line in enumerate(lines) if line.startswith("drift:"))
        recipe = []
        for line in lines[start + 1 :]:
            if not line.startswith("\t"):
                break
            recipe.append(line)
        self.assertTrue(recipe)
        for line in recipe:
            self.assertTrue(line.startswith("\t@"), line)

    @unittest.skipUnless(shutil.which("make"), "make is not installed")
    def test_a_json_path_reaches_drift_py_as_one_argument(self) -> None:
        root = next(p for p in Path(__file__).resolve().parents if (p / "Makefile").is_file())
        for path in ("out.json", "-", "it's here.json", "a $(shell echo X) b.json"):
            with self.subTest(path=path):
                out = subprocess.run(
                    ["make", "--no-print-directory", "-n", "-C", str(root), "drift", f"JSON={path}"],
                    capture_output=True,
                    text=True,
                    check=True,
                ).stdout
                self.assertEqual(shlex.split(out)[-2:], ["--json", path])


if __name__ == "__main__":
    unittest.main()
