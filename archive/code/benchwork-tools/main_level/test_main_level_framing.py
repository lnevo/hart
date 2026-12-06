"""Checks for the main level framing and cut list generators (north and west shelves at -1, 2026-12-06).

Run with the root venv (needs shapely and reportlab):
    PYTHONDONTWRITEBYTECODE=1 .venv/bin/python -m unittest discover -s archive/code/benchwork-tools/main_level
"""
import runpy
import sys
import unittest
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))
J = runpy.run_path(str(HERE / "make_joist_construction_pdf.py"), run_name="lib")
C = runpy.run_path(str(HERE / "make_lumber_cut_list.py"), run_name="lib")
CH = runpy.run_path(str(HERE / "make_lumber_cut_list_changes.py"), run_name="lib")


class Elevations(unittest.TestCase):
    def test_shelf_joists_sit_on_the_flanges(self):
        self.assertEqual(J["J_BOT"], J["FLANGE_TOP"])
        self.assertEqual(J["FG_FL_TOP"], J["FLANGE_TOP"])
        self.assertAlmostEqual(J["SHELF_TOP"], -1.03, places=2)
        self.assertAlmostEqual(J["SHELF_TOP"] + J["FOAM"], 0.0, delta=0.05)

    def test_peninsula_stays_at_zero(self):
        self.assertAlmostEqual(J["PJ_TOP"] + J["PLY"], 0.0)
        self.assertAlmostEqual(J["BLOCK_BOT"], J["FLANGE_TOP"], delta=0.05)


class RiserBlocks(unittest.TestCase):
    def test_only_peninsula_joists_east_of_the_west_girder(self):
        blocks = J["riser_blocks"]()
        east = [x for x in J["P_JOISTS"] if x > J["WG"][1]]
        self.assertEqual(len(blocks), 2 * len(east))
        self.assertTrue(all(b[0] > J["WG"][1] for b in blocks))


class Girders(unittest.TestCase):
    def setUp(self):
        self.m = J["members"]()

    def test_north_flange_butts_the_west_wall_flange(self):
        fl = [m for m in self.m if m[0] == "girder" and m[2] == J["NG"][0]]
        self.assertEqual(fl[0][1], J["X_WALL_W"] + 1.5)

    def test_west_flanges_butt_the_peninsula_girders(self):
        west = sorted((m for m in self.m if m[0] == "girder" and m[1] == J["WG"][0]), key=lambda m: m[2])
        self.assertEqual([(m[2], m[4]) for m in west],
                         [(J["NG"][1], J["PG_N"][0]), (J["PG_N"][1], J["PG_S"][0])])

    def test_webs_meet_over_the_peninsula_girder(self):
        webs = [m for m in self.m if m[0] == "girder_web" and m[1] == J["WG_WEB"][0]]
        ends = {round(m[4], 3) for m in webs} | {round(m[2], 3) for m in webs}
        self.assertIn(round(J["WEB_PG_N"], 3), ends)

    def test_step_pieces_are_1x3(self):
        steps = [m for m in self.m if m[0] == "step"]
        self.assertEqual(len(steps), 2)
        self.assertTrue(all(m[6] == "1x3" for m in steps))


class CutList(unittest.TestCase):
    def test_every_member_on_one_stick(self):
        C["check"]()   # asserts drawn == planned and every stick fits with the kerf

    def test_amended_sticks_fit(self):
        CH["check"]()   # asserts every amended stick holds its parts with the kerf

    def test_splice_keeps_the_site_chrome(self):
        published = ('<head>H</head><main class="wrap">old</main><footer>F</footer>')
        out = C["splice"](published, '<html><div class="wrap"><article class="card">x</article></div></html>')
        self.assertEqual(out, '<head>H</head><main class="wrap"><article class="cp-card">x</article></main>'
                              '<footer>F</footer>')


if __name__ == "__main__":
    unittest.main()
