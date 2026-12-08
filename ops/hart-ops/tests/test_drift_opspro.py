"""Tests of make drift's train, industry and spot kinds against Operations Pro (docs/data/drift.md)."""

import sys
import tempfile
import unittest
from pathlib import Path

sys.path[:0] = [
    str(p / "tools/hartlib/src") for p in Path(__file__).resolve().parents if (p / "tools/hartlib/src").is_dir()
][:1] or sys.exit(f"no tools/hartlib/src above {__file__}")
from hartlib.root import use  # noqa: E402

use("ops/hart-ops/card_pipeline", "ops/hart-ops/publications", "cats/scripts")

import build_hart_trains  # noqa: E402
import industry_facts  # noqa: E402
from drift_kinds import registry  # noqa: E402
from drift_kinds.industry import industry_sides, staging_towns, town  # noqa: E402
from drift_kinds.output import report  # noqa: E402
from drift_kinds.spot import spot_sides  # noqa: E402
from drift_kinds.train import train_sides  # noqa: E402
from hartlib import operations  # noqa: E402

TRAINS = """train_symbol,train_name,road_name,card_number,engine,font,runs_job,on_desks,opspro,opspro_name,notes
D749,D749,CSX,D749,CR 1993,East,true,yes,yes,,CSX turn
D749R,D749 Return,CSX,,CR 1993,West,true,yes,yes,D749 Return,return leg
CK1,CK1,HART,CK1,BO 2235,FONT_TRAIN,true,yes,yes,,coke
R23A,Route 23 AM,PRC,Route 23,,East,true,yes,no,,CATS only
STG-X,,,,,,,no,yes,,staging
"""
LOCOS = {"CR 1993": ("CR", "1993", "B23-7"), "BO 2235": ("BO", "2235", "SW1200")}
OPS_HEADER = '<?xml version="1.0" encoding="UTF-8"?>\n<operations-config>\n'
OPS_TRAINS = (
    '<train id="1" name="D749" engineRoad="CR" engineModel="B23-7" status="Train reset" departHour="07"/>'
    '<train id="2" name="D749 Return" engineRoad="CR" engineModel="B23-7" status="Built" departHour="15"/>'
    '<train id="3" name="CK1" engineRoad="" engineModel=""/>'
    '<train id="4" name="STG-X" engineRoad="" engineModel=""/>'
    '<train id="5" name="X99" engineRoad="CSX" engineModel="ES44AH"/>'
)
INDUSTRIES = """industry_id,name,public_name,slug,blurb,sheet_order,waybill_order,logo,logo_width
aristech,Aristech Chemical Corp.,Aristech Chemical,aristech,,0,0,aristech.png,1
ferrellgas,Ferrellgas,Ferrellgas,ferrellgas,,1,1,ferrellgas.png,1
shenango,Shenango Inc.,Shenango Coke Works,shenango,,2,,shenango.png,1
"""
STS_LOCATIONS = """code,station_name,track,spot,rpt_station,color,remarks
ARIS-PELLETS,Neville Island,INBOUND,1-2,"Aristech Chemical Corp., Pellet Unload",yellow,Aristech Chemical Corp.
FERR-LPG,Neville Island,INBOUND,1,"Ferrellgas, LPG Unload",red,Ferrellgas
FERR-STAGED,Mckeesport-PA,Staging,IN,Ferrellgas,mediumblue,Ferrellgas
"""
SPOTS = """industry_id,Industry,Spot #,Usage,Cars Applicable
aristech,Aristech Chemical Corp.,1,Pellet Unload,Covered Hopper
aristech,Aristech Chemical Corp.,2,Pellet Unload,Covered Hopper
aristech,Aristech Chemical Corp.,3,Off Spot,Covered Hopper
ferrellgas,Ferrellgas,1,LPG Unload,Tank Car
ferrellgas,Ferrellgas,2,Storage,Tank Car
ferrellgas,Ferrellgas,3,Loading,Tank Car
"""


def track(tid: str, name: str, kind: str = "Spur") -> str:
    return f'<track id="{tid}" name="{name}" trackType="{kind}" moves="12" usedLength="40"/>'


def location(lid: str, name: str, comment: str, *tracks: str) -> str:
    return f'<location id="{lid}" name="{name}" comment="{comment}">' + "".join(tracks) + "</location>"


LOCATIONS = (
    location("1", "West Yard", "STS Station West Yard", track("1s1", "W-1", "Yard")),
    location(
        "7",
        "Aristech Plastics",
        "YELLOW block: STS Aristech Plastics",
        track("7s1", "Off Spot"),
        track("7s2", "Pellet Unload"),
    ),
    location("8", "Ferrellgas", "RED block", track("8s1", "LPG Unload"), track("8s2", "Storage", "Yard")),
    location("6", "McKeesport", "STS Mckeesport-PA: offline CSX parties", track("6s1", "CSX Offline")),
    location("12", "Shenango Coke Works", "BLACK block", track("12s1", "K-1")),
)


class Fixture(unittest.TestCase):
    def setUp(self) -> None:
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.dir = Path(tmp.name)

    def write(self, name: str, text: str) -> Path:
        path = self.dir / name
        path.write_text(text, encoding="utf-8")
        return path

    def ops(self, name: str, section: str, *elements: str) -> Path:
        return self.write(name, OPS_HEADER + f"<{section}>" + "".join(elements) + f"</{section}></operations-config>\n")


class TrainDriftTests(Fixture):
    def setUp(self) -> None:
        super().setUp()
        self.master = self.write("trains.csv", TRAINS)
        rows = [",".join(operations.LOCO_COLUMNS)]
        for rid, (road, number, model) in LOCOS.items():
            cells = {"roster_id": rid, "road_name": road, "road_number": number, "model": model}
            rows.append(",".join(cells.get(c, "") for c in operations.LOCO_COLUMNS))
        self.locos = self.write("locos.csv", "\n".join(rows) + "\n")
        self.opspro = self.ops("OperationsTrainRoster.xml", "trains", OPS_TRAINS)
        self.cats = self.write("hart_trains.csv", build_hart_trains.build(self.master))

    def sides(self):
        return train_sides(self.master, self.locos, self.opspro, self.cats)

    def test_an_opspro_name_maps_to_its_symbol_and_engine_road_and_model_are_compared(self) -> None:
        renamed = OPS_TRAINS.replace('name="D749 Return" engineRoad="CR"', 'name="D749 Return" engineRoad="CSX"')
        self.opspro = self.ops("renamed.xml", "trains", renamed)
        ops = self.sides()[0]
        self.assertEqual((ops.count, ops.missing, ops.extra), (5, [], ["X99"]))
        self.assertEqual(
            [(d["car_id"], d["field"], d["repo"], d["tool"]) for d in ops.mismatches],
            [("D749R", "engineRoad", "CR", "CSX")],
        )

    def test_only_the_opspro_yes_trains_are_expected_in_operations_pro(self) -> None:
        # why: R23A is opspro no, so it is not missing while absent, and not the master's when Operations Pro has it
        self.assertEqual(self.sides()[0].missing, [])
        self.opspro = self.ops("r23a.xml", "trains", OPS_TRAINS, '<train id="6" name="R23A" engineRoad="PRC"/>')
        self.assertEqual(self.sides()[0].extra, ["R23A", "X99"])
        self.master = self.write("trains.csv", TRAINS.replace(",yes,no,,CATS only", ",yes,yes,,CATS only"))
        self.opspro = self.ops("yes.xml", "trains", OPS_TRAINS)
        self.assertEqual(self.sides()[0].missing, ["R23A"])

    def test_a_blank_engine_road_there_skips_engine_road_and_model(self) -> None:
        # why: the Yardmaster assigns CK1's power, so Operations Pro leaves it blank; the CATS list keeps its engine
        ops, cats = self.sides()
        self.assertNotIn("CK1", {d["car_id"] for d in ops.mismatches})
        self.assertIn("CK1,2235,FONT_TRAIN", self.cats.read_text(encoding="utf-8"))
        self.assertEqual(cats.drift, 0)
        road = OPS_TRAINS.replace('name="CK1" engineRoad=""', 'name="CK1" engineRoad="BO"')
        self.opspro = self.ops("road.xml", "trains", road)
        self.assertEqual(
            [(d["car_id"], d["field"], d["repo"], d["tool"]) for d in self.sides()[0].mismatches],
            [("CK1", "engineModel", "SW1200", "")],
        )

    def test_session_state_of_a_train_is_not_drift(self) -> None:
        fields = {d["field"] for d in self.sides()[0].mismatches}
        self.assertNotIn("status", fields)
        self.assertNotIn("departHour", fields)

    def test_the_cats_list_its_builder_writes_has_no_drift(self) -> None:
        cats = self.sides()[1]
        self.assertEqual((cats.count, cats.drift), (4, 0))

    def test_a_hand_edit_of_the_cats_list_is_drift(self) -> None:
        text = self.cats.read_text(encoding="utf-8").replace("CK1,2235,FONT_TRAIN", "CK1,9602,West")
        self.cats.write_text(text.replace("D749 Return,D749R,1993,West,true,return leg\n", ""), encoding="utf-8")
        cats = self.sides()[1]
        self.assertEqual(cats.missing, ["D749R"])
        self.assertEqual({(d["car_id"], d["field"]) for d in cats.mismatches}, {("CK1", "engine"), ("CK1", "font")})

    def test_a_stale_value_where_the_master_is_blank_is_drift(self) -> None:
        rows = self.cats.read_text(encoding="utf-8").splitlines(keepends=True)
        stale = [r.replace(",,East,", ",4678,East,") if r.startswith("Route 23 AM,R23A,") else r for r in rows]
        self.assertNotEqual(stale, rows)
        self.cats.write_text("".join(stale), encoding="utf-8")
        cats = self.sides()[1]
        self.assertEqual(
            [(d["car_id"], d["field"], d["repo"], d["tool"]) for d in cats.mismatches], [("R23A", "engine", "", "4678")]
        )

    def test_a_missing_copy_is_not_compared(self) -> None:
        sides = train_sides(self.master, self.locos, self.dir / "none.xml", self.dir / "none.csv")
        self.assertEqual([s.compared for s in sides], [False, False])


class IndustryDriftTests(Fixture):
    def setUp(self) -> None:
        super().setUp()
        self.master = self.write("industries.csv", INDUSTRIES)
        self.sts = self.write("sts_locations.csv", STS_LOCATIONS)
        self.spots = self.write("spot_assignments.csv", SPOTS)
        self.opspro = self.ops("OperationsLocationRoster.xml", "locations", *LOCATIONS)

    def test_a_location_matches_by_name_public_name_or_block_colour_and_its_name_is_compared(self) -> None:
        [side] = industry_sides(self.master, self.sts, self.opspro)
        self.assertEqual((side.count, side.missing, side.extra), (3, [], []))
        self.assertEqual(
            [(d["car_id"], d["field"], d["repo"], d["tool"]) for d in side.mismatches],
            [("aristech", "name", "Aristech Chemical", "Aristech Plastics")],
        )

    def test_a_staging_location_colour_does_not_hide_the_industry_colour(self) -> None:
        loc = location("8", "Ferrellgas Plant", "RED block", track("8s1", "LPG Unload"))
        opspro = self.ops("renamed.xml", "locations", loc)
        [side] = industry_sides(self.master, self.sts, opspro)
        self.assertEqual(side.extra, [])
        self.assertEqual([d["tool"] for d in side.mismatches], ["Ferrellgas Plant"])

    def test_a_colour_two_industries_share_matches_neither(self) -> None:
        sts = self.write("shared.csv", STS_LOCATIONS.replace(",yellow,Aristech", ",red,Aristech"))
        loc = location("8", "Ferrellgas Plant", "RED block", track("8s1", "LPG Unload"))
        [side] = industry_sides(self.master, sts, self.ops("shared.xml", "locations", loc))
        self.assertEqual(side.extra, ["Ferrellgas Plant"])
        self.assertIn("ferrellgas", side.missing)

    def test_two_locations_of_one_industry_are_listed_twice(self) -> None:
        twin = location("9", "Aristech Chemical", "", track("9s1", "Off Spot"))
        opspro = self.ops("twice.xml", "locations", *LOCATIONS, twin)
        [side] = industry_sides(self.master, self.sts, opspro)
        self.assertEqual(side.duplicates, ["aristech"])

    def test_an_industry_left_with_no_spur_is_a_track_type_difference(self) -> None:
        yard = location("8", "Ferrellgas", "RED block", track("8s1", "LPG Unload", "Yard"))
        opspro = self.ops("yard.xml", "locations", *LOCATIONS[:2], yard, *LOCATIONS[3:])
        [industry] = industry_sides(self.master, self.sts, opspro)
        self.assertNotIn("ferrellgas", industry.missing)
        [spot] = spot_sides(self.spots, self.master, self.sts, opspro)
        self.assertIn(
            ("ferrellgas/LPG Unload", "trackType", "Spur", "Yard"), [tuple(d.values()) for d in spot.mismatches]
        )

    def test_a_yard_only_location_is_no_industry(self) -> None:
        [side] = industry_sides(self.master, self.sts, self.opspro)
        self.assertNotIn("West Yard", side.extra)

    def test_each_usage_is_one_spur_and_unmatched_tracks_are_listed(self) -> None:
        [side] = spot_sides(self.spots, self.master, self.sts, self.opspro)
        self.assertEqual(side.missing, ["ferrellgas/Loading"])
        self.assertEqual(side.extra, ["shenango/K-1"])
        self.assertEqual(
            [(d["car_id"], d["field"], d["repo"], d["tool"]) for d in side.mismatches],
            [("ferrellgas/Storage", "trackType", "Spur", "Yard")],
        )

    def test_a_spot_whose_usage_is_the_track_name_matches_it(self) -> None:
        shenango = self.write("shenango.csv", SPOTS + "shenango,Shenango Inc.,1,K-1,Coke Hopper\n")
        [side] = spot_sides(shenango, self.master, self.sts, self.opspro)
        self.assertEqual(side.extra, [])

    def test_the_repo_shenango_spots_are_its_operations_pro_tracks(self) -> None:
        rows = [r for r in industry_facts.assignments() if r["industry_id"] == "shenango"]
        self.assertEqual([(r["Spot #"], r["Usage"]) for r in rows], [("1", "K-1"), ("2", "K-2")])
        [side] = spot_sides()
        self.assertEqual([k for k in side.missing + side.extra if k.startswith("shenango/")], [])

    def test_a_staging_town_and_its_tracks_are_left_out_and_named_in_the_note(self) -> None:
        """Mckeesport-PA holds only Staging locations in the fixture, so McKeesport is the offline parties' staging."""
        [industry] = industry_sides(self.master, self.sts, self.opspro)
        [spot] = spot_sides(self.spots, self.master, self.sts, self.opspro)
        self.assertNotIn("McKeesport", industry.extra)
        self.assertNotIn("McKeesport/CSX Offline", spot.extra)
        for side in (industry, spot):
            self.assertTrue(
                side.note.endswith("left out as staging (their STS town holds only Staging locations): McKeesport")
            )

    def test_a_town_with_a_location_that_is_not_staging_is_compared(self) -> None:
        sts = self.write("mixed.csv", STS_LOCATIONS + "MCK-TEAM,Mckeesport-PA,INBOUND,1,Team Track,,Team Track\n")
        [industry] = industry_sides(self.master, sts, self.opspro)
        self.assertEqual(industry.extra, ["McKeesport"])
        self.assertNotIn("staging", industry.note)

    def test_an_industry_location_in_a_staging_town_is_kept(self) -> None:
        loc = location("6", "Ferrellgas", "STS Mckeesport-PA", track("6s1", "LPG Unload"))
        [industry] = industry_sides(self.master, self.sts, self.ops("kept.xml", "locations", loc))
        self.assertNotIn("ferrellgas", industry.missing)

    def test_a_town_is_the_name_with_case_and_the_state_suffix_dropped(self) -> None:
        self.assertEqual(town("Mckeesport-PA"), town("McKeesport"))
        self.assertEqual(town("McKees Rocks-PA"), "mckees rocks")
        self.assertEqual(staging_towns(self.sts), {"mckeesport"})

    def test_the_repo_staging_towns_are_the_offline_parties(self) -> None:
        self.assertEqual(staging_towns(operations.STS_LOCATIONS), {"mckees rocks", "mckeesport"})
        [industry] = industry_sides()
        self.assertTrue(industry.note.endswith(": McKees Rocks, McKeesport"))

    def test_a_missing_location_roster_is_not_compared(self) -> None:
        none = self.dir / "none.xml"
        sides = industry_sides(self.master, self.sts, none) + spot_sides(self.spots, self.master, self.sts, none)
        self.assertEqual([s.compared for s in sides], [False, False])


class RegistryTests(unittest.TestCase):
    def test_train_industry_and_spot_are_kinds(self) -> None:
        self.assertEqual(registry.names()[2:5], ("train", "industry", "spot"))

    def test_the_industry_total_is_spelled_industries(self) -> None:
        text = "\n".join(report([]))
        self.assertIn("Total industries: 0 missing", text)
        self.assertIn("Total spots: 0 missing", text)


if __name__ == "__main__":
    unittest.main()
