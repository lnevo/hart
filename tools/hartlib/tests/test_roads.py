"""hartlib.operations.read_roads and read_loco_models, the one reader of roads.csv and loco_models.csv: the lookups
the car pipeline used to type in engine_lookup.py and process_car_images.py, built from the rows, with a bad row
stopped at its line."""
from __future__ import annotations

import sys
import tempfile
import unittest
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path[:0] = [str(HERE.parent / "src")]
from hartlib import operations as roads  # noqa: E402
from hartlib.operations import OpsDataError  # noqa: E402

HEADER = "road,marks,car_spellings,engine_spellings,notes\n"


class Roads(unittest.TestCase):
    def setUp(self) -> None:
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.dir = Path(tmp.name)

    def write(self, name: str, text: str) -> Path:
        path = self.dir / name
        path.write_text(text, encoding="utf-8")
        return path

    def test_rows_give_the_lookups(self):
        r = roads.read_roads(self.write("roads.csv", HEADER + "BO,B&O,BO;B&O;B O,B&O,\nCR,,,CR;CONRAIL,\nNWR,,,,a note\n"))
        self.assertEqual(r.codes, ("BO", "CR", "NWR"))
        self.assertEqual(r.display, {"BO": "B&O"})                # no marks: not in display, so a card shows the code
        self.assertEqual(r.car_aliases, {"BO": "BO", "B&O": "BO", "B O": "BO"})
        self.assertEqual(r.engine_aliases, {"B&O": "BO", "CR": "CR", "CONRAIL": "CR"})

    def test_bad_rows_name_the_line(self):
        for body, said in (("BO,B&O,,,\nBO,,,,\n", ":3: road BO is listed twice"),
                           (",B&O,,,\n", ":2: road is empty"),
                           ("BO,B&O,,,\nBNO,B&O,,,\n", ":3: marks B&O are already road BO's"),
                           ("CR,,,,\nPC,CR,,,\n", ":3: marks CR are already road CR's"),
                           ("PC,CR,,,\nCR,,,,\n", ":3: marks CR are already road PC's"),
                           ("BO,,B&O,,\nCO,,B&O,,\n", ":3: car_spellings 'B&O' is already road BO's"),
                           ("ATSF,,Santa Fe,,\n", ":2: car_spellings 'Santa Fe' must be in capitals ('SANTA FE')")):
            with self.assertRaises(OpsDataError) as cm:
                roads.read_roads(self.write("roads.csv", HEADER + body))
            self.assertIn(said, str(cm.exception))
        with self.assertRaises(OpsDataError):
            roads.read_roads(self.write("roads.csv", "road,marks\nBO,B&O\n"))   # a required column is missing

    def test_models_keep_file_order(self):
        models = roads.read_loco_models(self.write("m.csv", "model,mfg\nGP38,EMD\nU30B,GE\nGP20,EMD\n"))
        self.assertEqual(list(models.items()), [("GP38", "EMD"), ("U30B", "GE"), ("GP20", "EMD")])
        with self.assertRaises(OpsDataError):
            roads.read_loco_models(self.write("m.csv", "model,mfg\nGP38,\n"))

    def test_the_repo_files_read(self):
        r = roads.read_roads()
        self.assertEqual(r.display["NW"], "N&W")
        self.assertEqual(r.engine_aliases["OHIO CENTRAL"], "CWRY")
        self.assertEqual(r.car_aliases["NORFOLKANDWESTERN"], "NW")
        self.assertEqual(roads.read_loco_models()["RS3"], "ALCO")


class IndustrySheet(unittest.TestCase):
    """read_industry_sheet, read_industry_notes and read_spot_usages: the operator sheet's industry tables."""

    def setUp(self) -> None:
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.dir = Path(tmp.name)

    def write(self, name: str, text: str) -> Path:
        path = self.dir / name
        path.write_text(text, encoding="utf-8")
        return path

    def test_sheet_rows_in_file_order(self):
        rows = roads.read_industry_sheet(self.write("s.csv", "industry_id,name,sts_name,sheet_order,waybill_order,logo,"
                                                    "logo_width\nstucki,A. Stucki Co.,A Stucki Co,1,1,stucki.png,1.55\n"
                                                    "shenango,Shenango Coke Works,Shenango Coke Works,5,,shenango.png,0.55\n"))
        self.assertEqual([(r.industry_id, r.sts_name, r.sheet_order, r.waybill_order, r.logo_width) for r in rows],
                         [("stucki", "A Stucki Co", 1, 1, 1.55), ("shenango", "Shenango Coke Works", 5, None, 0.55)])
        for body, said in (("a,N,A,x,,l.png,1\n", "sheet_order 'x'"), ("a,N,A,0,,l.png,wide\n", "logo_width 'wide'"),
                           ("a,N,A,0,,l.png,nan\n", "logo_width 'nan' is not a number"),
                           ("a,N,A,0,,l.png,1\na,N,B,1,,l.png,1\n", "a (B) is listed twice"),
                           ("a,N,A,0,3,l.png,1\nb,N,B,1,3,l.png,1\n", "waybill_order 3 is another industry's too"),
                           ("a,N,A,\u00b2,,l.png,1\n", "is not a whole number")):
            with self.assertRaises(roads.OpsDataError) as cm:
                roads.read_industry_sheet(self.write("s.csv", "industry_id,name,sts_name,sheet_order,waybill_order,logo,"
                                                     "logo_width\n" + body))
            self.assertIn(said, str(cm.exception))

    def test_sheet_needs_an_sts_name(self):
        with self.assertRaises(roads.OpsDataError) as cm:
            roads.read_industry_sheet(self.write("s.csv", "industry_id,name,sts_name,sheet_order,waybill_order,logo,"
                                                 "logo_width\na,N,,0,,l.png,1\n"))
        self.assertIn("industry_id, sts_name and logo are needed", str(cm.exception))

    HISTORY = "industry_id,line,era_from,era_to,owner_name,text,source,verified\n"

    def test_history_by_industry_and_line(self):
        ind = self.write("i.csv", "industry_id,name\na,A\nb,B\n")
        rows = roads.read_industry_history(self.write("h.csv", self.HISTORY
                                                      + "a,2,1990,,Owner,Later,src,yes\n"
                                                      + 'a,1,1950,1966,Owner,"First, with a comma",src,sts only\n'
                                                      + "b,1,1911,1911,O,T,src,unverified\n"), ind)
        self.assertEqual([(r.line, r.era_from, r.era_to, r.text, r.verified) for r in rows["a"]],
                         [(1, 1950, 1966, "First, with a comma", "sts only"), (2, 1990, None, "Later", "yes")])
        self.assertEqual(sorted(rows), ["a", "b"])

    def test_history_stops_on_bad_rows(self):
        ind = self.write("i.csv", "industry_id,name\na,A\n")
        for body, said in (("z,1,1950,1960,O,T,s,yes\n", "industry 'z' is not in i.csv"),
                           ("a,1,195,1960,O,T,s,yes\n", "era_from '195' is not a four-digit year"),
                           ("a,1,1950,later,O,T,s,yes\n", "era_to 'later' is not a four-digit year"),
                           ("a,1,1960,1950,O,T,s,yes\n", "the era ends (1950) before it starts (1960)"),
                           ("a,1,1950,1960,O,T,s,maybe\n", "verified 'maybe' is not one of"),
                           ("a,1,1950,1960,O,T,,yes\n", "every column but era_to needs a value (source)"),
                           ("a,1,1950,1960,O,T,s,yes\na,1,1950,1960,O,U,s,yes\n", "a line 1 is listed twice")):
            with self.subTest(said=said), self.assertRaises(roads.OpsDataError) as cm:
                roads.read_industry_history(self.write("h.csv", self.HISTORY + body), ind)
            self.assertIn(said, str(cm.exception))

    def test_history_needs_a_row_for_every_industry(self):
        ind = self.write("i.csv", "industry_id,name\na,A\nb,B\n")
        with self.assertRaises(roads.OpsDataError) as cm:
            roads.read_industry_history(self.write("h.csv", self.HISTORY + "a,1,1950,1960,O,T,s,yes\n"), ind)
        self.assertIn("no history row for b", str(cm.exception))

    def test_notes_by_line_and_usages(self):
        notes = roads.read_industry_notes(self.write("n.csv", 'industry_id,line,text\na,2,"second, with a comma"\na,1,first\n'))
        self.assertEqual(notes, {"a": ["first", "second, with a comma"]})
        with self.assertRaises(roads.OpsDataError):
            roads.read_industry_notes(self.write("n.csv", "industry_id,line,text\na,1,x\na,1,y\n"))
        self.assertEqual(roads.read_spot_usages(self.write("u.csv", "usage,label\npellet unload,Pellet Unloading\n")),
                         {"pellet unload": "Pellet Unloading"})
        with self.assertRaises(roads.OpsDataError):
            roads.read_spot_usages(self.write("u.csv", "usage,label\nPellet Unload,Pellet Unloading\n"))


if __name__ == "__main__":
    unittest.main()
