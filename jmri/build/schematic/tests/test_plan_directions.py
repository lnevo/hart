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
import plan_bands  # noqa: E402
import plan_directions as pdir  # noqa: E402
import publish_draft as pd  # noqa: E402
from map_error import MapError  # noqa: E402
from hartlib.layout import layer_files  # noqa: E402
from schematic import direction_breaks  # noqa: E402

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
    for sheet in ("lower", "main_upper"):
        levels.update(plan_bands.band_levels(layer_files.read("plan_overrides", sheet)))
    SOLVED.update(bands=bands, levels=levels)
    return SOLVED


class Seed(unittest.TestCase):
    def test_the_seeded_breaks_give_every_switch_the_direction_the_drawing_gives_it(self):
        s = solved()
        rails = pdir.band_rails(s["bands"], s["levels"])
        for bi, (title, band, _o) in enumerate(s["bands"]):
            if bi in rails:
                with self.subTest(band=title):
                    self.assertEqual(rails[bi], band["rail"])

    def test_staging_breaks_are_the_runs_its_drawing_turns_back_on(self):
        s = solved()
        g, _opts = pdir.prepared()["lower"]
        runs = {e["id"]: direction_breaks.edge_legs(g["nodes"], e) for e in direction_breaks.switch_tracks(g)}
        bi = next(i for i, (t, _b, _o) in enumerate(s["bands"]) if s["levels"].get(t) == 1)
        turned = {runs[n[len("turn:") :]] for n in s["bands"][bi][1]["nodes"] if n.startswith("turn:")}
        self.assertEqual(turned, set(pdir.read("lower")))


class Rules(unittest.TestCase):
    def test_a_turnback_drawn_elsewhere_leaves_the_directions_alone(self):
        g, opts = pdir.prepared()["main_upper"]
        moved = dict(opts, turnbacks=["Track 201-219", "Track 101-103"])
        self.assertEqual(pdir.solve("main_upper", copy.deepcopy(g), moved), pdir.facts("main_upper"))

    def test_a_list_that_is_not_runs_stops(self):
        with (
            mock.patch.object(layer_files, "read", lambda kind, sheet, data: {pdir.KEY: "1C-5A"}),
            self.assertRaisesRegex(MapError, "must be a list of runs"),
        ):
            pdir.read("lower")

    def test_the_data_folder_is_the_one_set_when_called(self):
        seen = []
        with (
            mock.patch.object(pd, "DATA", Path("/nowhere/schematic")),
            mock.patch.object(
                layer_files, "read", lambda kind, sheet, data: seen.append(data) or {pdir.KEY: ["1C-5A"]}
            ),
        ):
            pdir.read("lower")
            with self.assertRaises(MapError):
                pdir.sheet_of("Track Nowhere")
        self.assertEqual(set(seen), {Path("/nowhere/schematic")})

    def test_the_plugin_never_sees_the_breaks(self):
        text = (layer_files.view() / "plan_overrides.json").read_text(encoding="utf-8")
        self.assertNotIn(pdir.KEY, text)


if __name__ == "__main__":
    unittest.main()
