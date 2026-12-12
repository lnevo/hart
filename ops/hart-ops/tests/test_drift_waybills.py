import csv
import importlib.util
import json
import sys
import tempfile
import unittest
from contextlib import redirect_stdout
from io import StringIO
from pathlib import Path
from unittest import mock

sys.path[:0] = [
    str(p / "tools/hartlib/src") for p in Path(__file__).resolve().parents if (p / "tools/hartlib/src").is_dir()
][:1] or sys.exit(f"no tools/hartlib/src above {__file__}")
from hartlib.root import REPO_ROOT, use  # noqa: E402

use("ops/hart-ops/card_pipeline")

import drift  # noqa: E402
from drift_kinds import registry, waybill  # noqa: E402
from drift_kinds.core import Kind  # noqa: E402

FIXTURES = Path(__file__).resolve().parent / "fixtures/drift_waybills"
MASTER = waybill.spot_waybills.PATH


def load_check_data():
    spec = importlib.util.spec_from_file_location("check_data", REPO_ROOT / "factory/repo/check_data.py")
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def rows(name: str) -> list[dict[str, object]]:
    with (FIXTURES / name).open(newline="", encoding="utf-8") as f:
        return list(csv.DictReader(f))


class WaybillDriftTests(unittest.TestCase):
    def setUp(self) -> None:
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.snapshot = Path(tmp.name) / "sts_snapshot"
        self.snapshot.mkdir()
        locations = [{"id": n, **row} for n, row in enumerate(rows("locations.csv"), start=1)]
        (self.snapshot / "locations.json").write_text(json.dumps(locations), encoding="utf-8")
        # why: the snapshot lacks COKE-USS, lists the first shipment twice and holds numbers and nulls as STS gives them
        ships = [dict(row, id=n, min_amount=1, remarks=None) for n, row in enumerate(rows("shipments.csv"), start=1)]
        ships = [s for s in ships if s["code"] != "COKE-USS"] + [ships[0]]
        (self.snapshot / "shipments.json").write_text(json.dumps(ships), encoding="utf-8")

    def sides(self, **paths: Path) -> list[drift.Side]:
        args = {
            "master": FIXTURES / "waybills.csv",
            "sts_shipments": FIXTURES / "shipments.csv",
            "sts_locations": FIXTURES / "locations.csv",
            "snapshot": self.snapshot,
            "inventory": FIXTURES / "inventory.csv",
            "car_codes": FIXTURES / "car_codes.csv",
        }
        return waybill.waybill_sides(waybill.WaybillPaths(**(args | paths)))

    def test_cards_match_shipments_on_shipper_receiver_and_commodity(self) -> None:
        side = self.sides()[0]
        self.assertEqual(side.name, "STS shipments master")
        self.assertEqual(side.count, 7)
        self.assertEqual(side.missing, ["6"])
        self.assertEqual(side.extra, ["COKE-USS", "IX-COILS-WEIRTON-RYERSON"])
        self.assertEqual(side.duplicates, [])

    def test_a_party_named_another_way_is_unmatched_not_guessed(self) -> None:
        side = self.sides()[0]
        self.assertIn("6", side.missing)
        self.assertIn("IX-COILS-WEIRTON-RYERSON", side.extra)

    def test_road_spots_party_text_and_car_type_are_compared(self) -> None:
        diffs = {(d["car_id"], d["field"]): (d["repo"], d["tool"]) for d in self.sides()[0].mismatches}
        self.assertEqual(
            diffs,
            {
                ("2", "spots"): ("6", "5"),
                ("2", "car_type"): ("Boxcar", "Covered Hopper"),
                ("7", "from"): (
                    "Standard Forged Products (McKees Rocks, PA)",
                    "Standard Forged Products (McKees Rocks-PA)",
                ),
            },
        )

    def test_card_7_on_fm_with_no_car_type_compares_only_its_party(self) -> None:
        fields = {d["field"] for d in self.sides()[0].mismatches if d["car_id"] == "7"}
        self.assertEqual(fields, {"from"})

    def test_two_shipments_on_one_route_pair_by_the_cards_road(self) -> None:
        diffs = [d for d in self.sides()[0].mismatches if d["field"] == "via"]
        self.assertEqual(diffs, [])

    def test_a_card_on_the_wrong_road_does_not_take_a_later_cards_shipment(self) -> None:
        card = {
            "traffic": "interchange",
            "card_kind": "interchange",
            "commodity": "Coal",
            "car_type": "Hopper",
            "route_from": "A",
        }
        cards = {"1": card | {"route_to": "B", "via": "POHC"}, "2": card | {"route_to": "B", "via": "CSX"}}
        locations = {"A": {"rpt_station": "A", "station_name": "Mckeesport-PA"}, "B": {"rpt_station": "B"}}
        ship = {"code": "S1", "commodity": "COAL", "loading_location": "A", "unloading_location": "B"}
        expected, found, missing, extra = waybill.match(cards, [ship], locations, {})
        self.assertEqual((list(found), missing, extra), (["2"], ["1"], []))

    SHENANGO = {
        "traffic": "industry",
        "card_kind": "loaded",
        "industry": "Shenango Inc.",
        "usage": "K-2",
        "spots": "2",
        "flow": "OUT",
        "commodity": "Coke",
        "car_type": "Hopper",
        "route_from": "",
        "route_to": "U.S. Steel",
        "via": "CSX",
    }
    USS = {"rpt_station": "U.S. Steel", "station_name": "Mckeesport-PA"}
    COKE_USS = {
        "code": "COKE-USS",
        "commodity": "COKE",
        "car_code": "HM",
        "loading_location": "SHEN",
        "unloading_location": "USS",
    }

    def test_a_card_whose_usage_has_no_sts_location_matches_at_industry_level(self) -> None:
        locations = {"SHEN": {"rpt_station": "Shenango Inc.", "spot": "OUT"}, "USS": self.USS}
        expected, found, missing, extra = waybill.match(
            {"89": self.SHENANGO}, [self.COKE_USS], locations, {"HM": "Hopper"}
        )
        self.assertEqual((missing, extra, list(found)), ([], [], ["89"]))
        self.assertEqual(sorted(expected["89"]), ["car_type", "to", "via"])
        diffs = waybill.field_diffs(expected, found, {f: f for f in waybill.FIELDS})
        self.assertEqual(diffs, [])

    def test_a_card_whose_usage_has_its_own_sts_location_compares_the_end_and_spots(self) -> None:
        locations = {"SHEN": {"rpt_station": "Shenango Inc., K-2", "spot": "3"}, "USS": self.USS}
        expected, found, missing, extra = waybill.match({"89": self.SHENANGO}, [self.COKE_USS], locations, {})
        self.assertEqual((missing, extra), ([], []))
        diffs = {
            (d.car_id, d.field): (d.repo, d.tool) for d in waybill.field_diffs(expected, found, {"spots": "spots"})
        }
        self.assertEqual(diffs, {("89", "spots"): ("2", "3")})
        self.assertEqual(expected["89"]["from"], "Shenango Inc., K-2")

    def test_a_card_with_its_own_location_does_not_match_the_industry_alone(self) -> None:
        locations = {
            "SHEN": {"rpt_station": "Shenango Inc.", "spot": "OUT"},
            "K2": {"rpt_station": "Shenango Inc., K-2", "spot": "2"},
            "USS": self.USS,
        }
        _, _, missing, extra = waybill.match({"89": self.SHENANGO}, [self.COKE_USS], locations, {})
        self.assertEqual((missing, extra), (["89"], ["COKE-USS"]))

    RELOAD = {
        "code": "COKE-RELOAD-SHEN",
        "commodity": "COKE",
        "loading_location": "SCALE",
        "unloading_location": "SHEN",
    }
    SCALE = {
        "SHEN": {"rpt_station": "Shenango Inc.", "spot": "OUT"},
        "SCALE": {"rpt_station": "", "station_name": "South Yard"},
    }

    def test_via_none_matches_a_shipment_with_no_offline_party(self) -> None:
        card = self.SHENANGO | {"via": "none", "flow": "IN", "route_from": "", "route_to": ""}
        expected, found, missing, extra = waybill.match({"95": card}, [self.RELOAD], self.SCALE, {})
        self.assertEqual((missing, extra), ([], []))
        self.assertEqual(waybill.field_diffs(expected, found, {f: f for f in waybill.FIELDS}), [])

    def test_a_road_on_a_card_whose_shipment_has_no_offline_party_is_a_difference(self) -> None:
        card = self.SHENANGO | {"via": "CSX", "flow": "IN", "route_from": "", "route_to": ""}
        expected, found, _, _ = waybill.match({"95": card}, [self.RELOAD], self.SCALE, {})
        diffs = [(d.field, d.repo, d.tool) for d in waybill.field_diffs(expected, found, {"via": "via"})]
        self.assertEqual(diffs, [("via", "CSX", "none")])

    def test_the_master_requires_via_on_every_card(self) -> None:
        check_data = load_check_data()
        sidecar = MASTER.with_name("HART_Spot_Waybills.columns.csv")
        self.assertEqual(check_data.Checker().check(sidecar), [])
        with tempfile.TemporaryDirectory() as tmp:
            copy = Path(tmp) / sidecar.name
            copy.write_text(sidecar.read_text(encoding="utf-8"), encoding="utf-8")
            with MASTER.open(newline="", encoding="utf-8") as fh:
                table = list(csv.DictReader(fh))
            for row in table:
                if row["card_id"] in ("41", "95"):
                    row["via"] = ""
            with (Path(tmp) / MASTER.name).open("w", newline="", encoding="utf-8") as fh:
                out = csv.DictWriter(fh, fieldnames=list(table[0]), lineterminator="\n")
                out.writeheader()
                out.writerows(table)
            problems = check_data.Checker().check(copy)
        self.assertEqual(len(problems), 1)
        self.assertIn("via is required: 41; 95", problems[0])

    def test_empty_car_cards_are_left_out(self) -> None:
        side = self.sides()[0]
        self.assertNotIn("3", side.missing)
        self.assertIn("the 1 empty-car cards have no shipment", side.note)

    def test_the_snapshot_side_reads_the_json_and_lists_a_repeated_code(self) -> None:
        side = self.sides()[1]
        self.assertEqual(side.path, str(self.snapshot / "shipments.json"))
        self.assertEqual(side.count, 7)
        self.assertEqual(side.duplicates, ["ARIS-PELLETS-IN-DOW"])
        self.assertEqual(side.missing, ["6"])
        self.assertEqual(side.extra, ["IX-COILS-WEIRTON-RYERSON"])
        self.assertEqual(len(side.mismatches), 3)

    def test_a_missing_snapshot_is_not_compared(self) -> None:
        (self.snapshot / "shipments.json").unlink()
        side = self.sides()[1]
        self.assertFalse(side.compared)
        self.assertEqual(side.note, "file is missing")

    def test_the_inventory_codes_against_the_sts_shipments(self) -> None:
        side = self.sides()[2]
        self.assertEqual(side.name, "CC waybill inventory")
        self.assertEqual(side.missing, ["COKE-USS"])
        self.assertEqual(side.extra, ["RETIRED-CODE"])

    def test_the_printed_description_counts_and_status_are_not_drift(self) -> None:
        side = self.sides()[2]
        self.assertEqual(side.mismatches, [])
        self.assertIn("the description is the text of labels already printed and is not compared", side.note)

    def test_a_missing_inventory_is_not_compared(self) -> None:
        side = self.sides(inventory=self.snapshot / "none.csv")[2]
        self.assertFalse(side.compared)

    def test_the_report_totals_the_waybills(self) -> None:
        with (
            mock.patch.object(registry, "KINDS", (Kind("waybill", self.sides),)),
            mock.patch.object(registry, "sts_sides", return_value=[]),
            redirect_stdout(StringIO()) as out,
        ):
            self.assertEqual(drift.main([]), 0)
        text = out.getvalue()
        self.assertIn("waybill: CC waybill inventory", text)
        self.assertIn("Total waybills: 3 missing, 4 not in the master, 6 field differences, 1 listed twice", text)


class SquashTests(unittest.TestCase):
    def test_squash_keeps_letters_and_digits(self) -> None:
        self.assertEqual(waybill.squash("McKees Rocks-PA"), waybill.squash("McKees Rocks, PA"))


class RealDataTests(unittest.TestCase):
    def test_the_committed_masters_compare(self) -> None:
        sides = waybill.waybill_sides()
        self.assertEqual([s.name for s in sides], [s.name for s in sides if s.kind == "waybill"])
        self.assertTrue(sides[0].compared)
        self.assertGreater(sides[0].count, 0)


if __name__ == "__main__":
    unittest.main()
