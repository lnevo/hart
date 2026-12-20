from __future__ import annotations

import csv
import io
import shutil
import sys
import tempfile
import unittest
import unittest.mock
from pathlib import Path

sys.path[:0] = [
    str(p / "tools/hartlib/src") for p in Path(__file__).resolve().parents if (p / "tools/hartlib/src").is_dir()
][:1] or sys.exit(f"no tools/hartlib/src above {__file__}")
import hartlib.root  # noqa: E402

hartlib.root.use("jmri/build/schematic/tests", "jmri/build/schematic")

import build_device_map as bdm  # noqa: E402
import direction_breaks  # noqa: E402
import id_pieces  # noqa: E402
import le_common  # noqa: E402
import plan_bands  # noqa: E402
import publish_draft as pd  # noqa: E402
from map_error import MapError  # noqa: E402
from plugin_needed import skip_or_fail  # noqa: E402
from repo_read_only import RepoReadOnly  # noqa: E402
from hartlib.layout import devices, layer_files, railroad, track_names  # noqa: E402

TURNBACK_WAS, TURNBACK_NOW = "block:1C-5A#1+1C-5A#2", "block:1A-23A"
MOVED = {
    ("1", "block:1C-5A#1+1C-5A#2"): ("Track 1C-5A #1, Track 1C-5A #2", "Track 1C-5A"),
    ("1", "block:1A-23A"): ("Track 1A-23A", "Track 1A-23A #1, Track 1A-23A #2"),
}
FLIP = {TURNBACK_WAS: (TURNBACK_NOW, "bottom", "1A-23A"), TURNBACK_NOW: (TURNBACK_WAS, "top", "1C-5A")}


class Pinned(unittest.TestCase):
    def test_a_run_drawn_whole_keeps_the_pieces_its_pin_gives(self):
        self.assertEqual(id_pieces.pinned(["1C-5A"], {"1C-5A": 1}, {"1C-5A": 2}, "b"), ["1C-5A#1", "1C-5A#2"])

    def test_a_run_drawn_folded_with_no_pin_is_named_whole(self):
        self.assertEqual(id_pieces.pinned(["1A-23A#1", "1A-23A#2"], {"1A-23A": 2}, {}, "b"), ["1A-23A"])

    def test_a_run_drawn_as_pinned_is_left_alone(self):
        parts = ["5C-7B:1/2", "37C-39C#1"]
        self.assertEqual(id_pieces.pinned(parts, {"5C-7B": 1, "37C-39C": 2}, {"37C-39C": 2}, "b"), parts)

    def test_a_split_run_drawn_in_another_count_stops(self):
        with self.assertRaisesRegex(MapError, r"run 227C-241B is drawn in 1 piece\(s\)"):
            id_pieces.pinned(["227C-241B:1/2"], {"227C-241B": 1}, {"227C-241B": 2}, "b")

    def test_a_pinned_run_drawn_in_more_pieces_than_its_pin_stops(self):
        with self.assertRaisesRegex(MapError, r"run 201A-219B is drawn in 3 piece\(s\)"):
            id_pieces.pinned(["201A-219B#1", "201A-219B#2", "201A-219B#3"], {"201A-219B": 3}, {"201A-219B": 2}, "b")

    def test_drawn_counts_each_piece_once(self):
        self.assertEqual(id_pieces.drawn(["1C-5A #1", "1C-5A #2", "1C-5A #1", "7B-33C"]), {"1C-5A": 2, "7B-33C": 1})

    def test_the_pins_must_be_counts_of_two_or_more(self):
        with tempfile.TemporaryDirectory() as tmp:
            folder = Path(tmp)
            whole = layer_files.read_file("plan_overrides")
            whole["staging"] = {**whole["staging"], id_pieces.KEY: {"1C-5A": 1}}
            layer_files.path("plan_overrides", folder).write_text(layer_files.dumps(whole), encoding="utf-8")
            with self.assertRaisesRegex(MapError, "piece counts of 2 or more"):
                id_pieces.read("staging", folder)


def rows_of(text: str) -> dict[tuple[str, str], dict[str, str]]:
    return {(r["level"], r["id"]): r for r in csv.DictReader(io.StringIO(text)) if r["id"]}


class FoldMoves(RepoReadOnly, unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.tmp = Path(tempfile.mkdtemp())
        cls.addClassCleanup(shutil.rmtree, cls.tmp, True)
        super().setUpClass()
        import build_layout_le as bl

        cls.addClassCleanup(le_common.schematic.cache_clear)
        le_common.schematic.cache_clear()
        try:
            committed = bdm.solve()
            sheet = bl.plugin()[0]
        except bl.BuildError as exc:
            skip_or_fail(exc)
        data = cls.tmp / "data"
        shutil.copytree(pd.DATA.parent, data, symlinks=True)
        folder = data / pd.DATA.name
        prefs = layer_files.read_file("preferences", folder)
        start = prefs["staging"]["turnbacks"]
        assert len(start) == 1 and start[0] in FLIP, start
        turnback, side, cls.turned_run = FLIP[start[0]]
        cls.moved = MOVED if start[0] == TURNBACK_WAS else {k: (b, a) for k, (a, b) in MOVED.items()}
        prefs["staging"]["turnbacks"] = [turnback]
        prefs["staging"]["station_side"]["West Yard"] = side
        layer_files.path("preferences", folder).write_text(layer_files.dumps(prefs), encoding="utf-8")
        with pd.cache_on():
            flipped = sheet.build([(str(pd.GRAPHS / g), n) for g, n in pd.INPUTS], str(layer_files.view(folder)))
        pd.apply_host_screen(flipped.opts, folder)
        cls.flipped_bands = flipped.bands
        inputs = bdm.MapInputs.of(railroad.Railroad(bdm.sources(), upto="inputs"))
        cls.before = bdm.wanted(committed, inputs).texts
        with unittest.mock.patch.object(pd, "solved_sheet", lambda _sheet: flipped):
            le_common.schematic.cache_clear()
            moved = bdm.solve()
            cls.after = bdm.wanted(moved, inputs).texts
        le_common.schematic.cache_clear()
        cls.master = bdm.device_files().master

    def test_the_fold_moved_to_main_west(self):
        levels = plan_bands.band_levels(layer_files.read("plan_overrides", "staging"))
        staging = next(b for t, b, _o in self.flipped_bands if levels.get(t) == 1)
        g, _opts = direction_breaks.prepared()["staging"]
        runs = {e["id"]: track_names.edge_run(g["nodes"], e) for e in direction_breaks.switch_tracks(g)}
        turned = {runs[n[len("turn:") :]] for n in staging["nodes"] if n.startswith("turn:")}
        self.assertEqual(turned, {self.turned_run, "37C-39C"})

    def test_every_device_keeps_its_id(self):
        self.assertEqual(sorted(rows_of(self.after[self.master])), sorted(rows_of(self.before[self.master])))

    def test_every_row_keeps_its_cells_but_the_moved_runs_drawing_keys(self):
        before, after = rows_of(self.before[self.master]), rows_of(self.after[self.master])
        changed = {}
        for key, row in before.items():
            diff = sorted(c for c in devices.COLUMNS if row.get(c) != after[key].get(c))
            if diff:
                changed[key] = diff
        self.assertEqual(changed, {key: ["trial_name"] for key in self.moved})
        for key, (was, now) in self.moved.items():
            self.assertEqual((before[key]["trial_name"], after[key]["trial_name"]), (was, now))

    def test_every_other_output_is_the_same(self):
        self.assertEqual(sorted(self.after), sorted(self.before))
        for path in self.before:
            if path != self.master:
                with self.subTest(path=path.name):
                    self.assertEqual(self.after[path], self.before[path])


if __name__ == "__main__":
    unittest.main()
