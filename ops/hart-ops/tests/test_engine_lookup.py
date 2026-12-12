import sys
import tempfile
import unittest
from pathlib import Path

sys.path[:0] = [
    str(p / "tools/hartlib/src") for p in Path(__file__).resolve().parents if (p / "tools/hartlib/src").is_dir()
][:1] or sys.exit(f"no tools/hartlib/src above {__file__}")
from hartlib.root import use  # noqa: E402

use("ops/lib")
from hartops import operations  # noqa: E402

use("ops/hart-ops/card_pipeline")

import engine_lookup as E  # noqa: E402
import locos  # noqa: E402

HEADER = ",".join(operations.LOCO_COLUMNS)


def loco_line(road: str, number: str, mfg: str, model: str, length: str) -> str:
    row = dict.fromkeys(operations.LOCO_COLUMNS, "")
    row.update(
        roster_id=f"{road} {number}", road_name=road, road_number=number, mfg=mfg, model=model, loco_type="Diesel"
    )
    row["length_ft"] = length
    return ",".join(row[c] for c in operations.LOCO_COLUMNS)


class LoadEngineRoster(unittest.TestCase):
    def setUp(self) -> None:
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.path = Path(tmp.name) / "locos.csv"
        lines = [HEADER, loco_line("BO", "572", "EMD", "NW2", "45"), loco_line("CO", "8216", "", "U30B", "60")]
        self.path.write_text("\n".join(lines) + "\n", encoding="utf-8")

    def test_it_reads_the_loco_master_by_default(self) -> None:
        self.assertEqual(E.LOCOS_CSV, operations.LOCOS_CSV)
        self.assertEqual(E.load_engine_roster.__defaults__, (operations.LOCOS_CSV,))

    def test_records_are_keyed_by_ops_id_and_by_road_and_number(self) -> None:
        by_id, by_key = E.load_engine_roster(self.path)
        self.assertEqual(sorted(by_id), ["BO572", "CO8216"])
        self.assertIs(by_key[("BO", "572")], by_id["BO572"])
        self.assertEqual(
            by_id["BO572"],
            {
                "engine_roster_id": "BO572",
                "roster_road": "BO",
                "road_number": "572",
                "engine_type": "Diesel",
                "model": "NW2",
                "length_ft": "45",
                "manufacturer": "EMD",
            },
        )

    def test_a_blank_mfg_takes_the_maker_of_the_model(self) -> None:
        _, by_key = E.load_engine_roster(self.path)
        self.assertEqual(by_key[("CO", "8216")]["manufacturer"], "GE")

    def test_a_photo_row_gets_the_master_text(self) -> None:
        _, by_key = E.load_engine_roster(self.path)
        row = {"reporting_marks": "B&O", "road_number": "572", "car_type": "Locomotive"}
        self.assertEqual(E.build_locomotive_description(E.match_engine(row, by_key), row), "EMD · NW2 · 45'")

    def test_an_unknown_number_matches_nothing(self) -> None:
        _, by_key = E.load_engine_roster(self.path)
        self.assertIsNone(E.match_engine({"reporting_marks": "B&O", "road_number": "1"}, by_key))
        self.assertIsNone(E.match_engine({"reporting_marks": "B&O", "road_number": ""}, by_key))

    def test_card_row_uses_the_same_record(self) -> None:
        row = dict.fromkeys(operations.LOCO_COLUMNS, "")
        row.update(roster_id="CO 8216", road_name="CO", road_number="8216", model="U30B", length_ft="60")
        _, engine = locos.card_row(row)
        self.assertEqual(engine, E.engine_record(row))


class RepoMaster(unittest.TestCase):
    def test_the_photo_rows_match_their_master_rows(self) -> None:
        _, by_key = E.load_engine_roster()
        cases = {
            ("B&O", "572"): "EMD · NW2 · 45'",
            ("C&O", "8216"): "GE · U30B · 60'",
            ("CSX", "1827"): "GE · ES44AH · 74'",
            ("Conrail", "1993"): "GE · B23-7 · 62'",
            ("B&O", "2235"): "ALCO · AS-16 · 56'",
            ("Ohio Central", "2091"): "EMD · GP20 · 56'",
        }
        for (marks, number), want in cases.items():
            row = {"reporting_marks": marks, "road_number": number, "car_type": "Locomotive"}
            with self.subTest(marks=marks, number=number):
                self.assertEqual(E.build_locomotive_description(E.match_engine(row, by_key), row), want)

    def test_ohio_central_names_the_road_of_2091(self) -> None:
        self.assertEqual(E.ENGINE_ROAD_ALIASES["OHIO CENTRAL"], "POHC")


if __name__ == "__main__":
    unittest.main()
