import contextlib
import copy
import io
import os
import sys
import unittest
from pathlib import Path
from typing import Any
from unittest import mock

sys.path[:0] = [
    str(p / "tools/hartlib/src") for p in Path(__file__).resolve().parents if (p / "tools/hartlib/src").is_dir()
][:1] or sys.exit(f"no tools/hartlib/src above {__file__}")
import hartlib.root  # noqa: E402

hartlib.root.use("jmri/build/schematic")
import direction_breaks as db  # noqa: E402
import plan_bands  # noqa: E402
import publish_draft as pd  # noqa: E402
from map_error import MapError  # noqa: E402
from hartlib.layout import layer_files  # noqa: E402

PLUGIN = pd.REPO / "external/model-railroad-skills/plugins/schematic-maps"
SOLVED: dict[str, Any] = {}


def solved():
    if SOLVED:
        return SOLVED
    if not os.environ.get("SCHEMATIC_PLUGIN") and not (PLUGIN / "bin/schematic").exists():
        raise unittest.SkipTest(f"no schematic plugin at {PLUGIN.relative_to(pd.REPO)}")
    import le_common

    with contextlib.redirect_stdout(io.StringIO()):
        bands, _opts = le_common.schematic()
    levels = {}
    for sheet in ("staging", "main_upper"):
        levels.update(plan_bands.band_levels(layer_files.read("plan_overrides", sheet)))
    SOLVED.update(bands=bands, levels=levels)
    return SOLVED


class Seed(unittest.TestCase):
    def test_the_seeded_breaks_give_every_switch_the_direction_the_drawing_gives_it(self):
        s = solved()
        rails = db.band_rails(s["bands"], s["levels"])
        for bi, (title, band, _o) in enumerate(s["bands"]):
            if bi in rails:
                with self.subTest(band=title):
                    self.assertEqual(rails[bi], band["rail"])

    def test_staging_breaks_are_the_runs_its_drawing_turns_back_on(self):
        s = solved()
        g, _opts = db.prepared()["staging"]
        runs = {e["id"]: db.track_names.edge_run(g["nodes"], e) for e in db.switch_tracks(g)}
        bi = next(i for i, (t, _b, _o) in enumerate(s["bands"]) if s["levels"].get(t) == 1)
        turned = {runs[n[len("turn:") :]] for n in s["bands"][bi][1]["nodes"] if n.startswith("turn:")}
        self.assertEqual(turned, set(db.read("staging")))


class Rules(unittest.TestCase):
    def setUp(self):
        solved()

    def test_a_break_on_a_run_the_plan_has_no_track_for_stops(self):
        g, opts = db.prepared()["staging"]
        with self.assertRaisesRegex(MapError, r"\['1C-99A'\] name no track between two switches"):
            db.solve("staging", g, opts, ["1C-5A", "1C-99A"])

    def test_breaks_that_leave_a_loop_with_no_direction_stop(self):
        g, opts = db.prepared()["staging"]
        with self.assertRaisesRegex(MapError, "has no direction with these breaks"):
            db.solve("staging", g, opts, ["1C-5A"])

    def test_a_turnback_drawn_elsewhere_leaves_the_directions_alone(self):
        g, opts = db.prepared()["main_upper"]
        moved = dict(opts, turnbacks=["Track 201-219", "Track 101-103"])
        self.assertEqual(db.solve("main_upper", copy.deepcopy(g), moved, db.read("main_upper")), db.facts("main_upper"))

    def test_with_no_main_route_left_end_leaves_its_switch_westward(self):
        g, opts = db.prepared()["staging"]
        rail = db.solve("staging", g, opts, db.read("staging"))
        node, leg = db._west_leg(g, opts)
        self.assertEqual(rail[node] * db._plugin("core").TAU[leg], -1)

    def test_breaks_that_disagree_with_the_main_route_stop(self):
        g, opts = db.prepared()["main_upper"]
        east = db._east(g, opts)
        one = sorted(east)[0]
        with (
            mock.patch.object(db, "_east", lambda g, o: {**east, one: -east[one]}),
            self.assertRaisesRegex(MapError, rf"and the main route disagree on the direction at \['{one}'\]"),
        ):
            db.solve("main_upper", g, opts, db.read("main_upper"))

    def test_a_group_with_no_anchor_stops(self):
        g, opts = db.prepared()["staging"]
        with (
            mock.patch.object(db, "_west_leg", lambda g, o: None),
            self.assertRaisesRegex(MapError, "have no direction: no main route reaches them"),
        ):
            db.solve("staging", g, opts, db.read("staging"))

    def test_a_list_that_is_not_runs_stops(self):
        with (
            mock.patch.object(layer_files, "read", lambda kind, sheet, data: {db.KEY: "1C-5A"}),
            self.assertRaisesRegex(MapError, "must be a list of runs"),
        ):
            db.read("staging")

    def test_the_data_folder_is_the_one_set_when_called(self):
        seen = []
        with (
            mock.patch.object(pd, "DATA", Path("/nowhere/schematic")),
            mock.patch.object(layer_files, "read", lambda kind, sheet, data: seen.append(data) or {db.KEY: ["1C-5A"]}),
        ):
            db.read("staging")
            with self.assertRaises(MapError):
                db.sheet_of("Track Nowhere")
        self.assertEqual(set(seen), {Path("/nowhere/schematic")})

    def test_the_plugin_never_sees_the_breaks(self):
        text = (layer_files.view() / "plan_overrides.json").read_text(encoding="utf-8")
        self.assertNotIn(db.KEY, text)


if __name__ == "__main__":
    unittest.main()
