"""The one block process of every level on the committed drawing (device_map_schematic over the schematic plugin's
block_layer, whose own tests hold the rules and their stops): HART's links and pieces, block_overrides.csv as the one
file of every kind of row, and the name store's names. Needs the plugin (skipped without it, failing with
SCHEMATIC_REQUIRED=1); every write goes to a temporary folder."""

from __future__ import annotations

import os
import sys
import unittest
import unittest.mock
from pathlib import Path

sys.path[:0] = [
    str(p / "tools/hartlib/src") for p in Path(__file__).resolve().parents if (p / "tools/hartlib/src").is_dir()
][:1] or sys.exit(f"no tools/hartlib/src above {__file__}")
import hartlib.root  # noqa: E402

hartlib.root.use("tools/hartlib/src/hartlib/layout/tests")  # filled_copy.py
hartlib.root.use("jmri/build/schematic/tests", "jmri/build/schematic")  # repo_read_only.py
import build_device_map as bdm  # noqa: E402
from filled_copy import filled_text  # noqa: E402
from repo_read_only import RepoReadOnly  # noqa: E402
from block_layer_fixtures import remove, temp_file  # noqa: E402
from schematic import block_layer  # noqa: E402
from schematic.core import SchematicError  # noqa: E402

# the 10 main level links (tracks between two switches under LINK_CM), each in the lower-numbered switch's OS block
# (LINK_CM 50 on every level), but where a home mast stands at a switch's points facing the link: then in the OS block
# at its other end (115-119, for Mast 116LB: the block boundary is at the mast)
MAIN_UPPER_LINKS = {
    "Track 103-105": "OS Switch 103",
    "Track 113-117": "OS Switch 113",
    "Track 115-119": "OS Switch 119",
    "Track 117-119": "OS Switch 117",
    "Track 133-135": "OS Switch 133",
    "Track 133-141": "OS Switch 133",
    "Track 135-137": "OS Switch 135",
    "Track 135-143": "OS Switch 135",
    "Track 139-141": "OS Switch 139",
    "Track 141-145": "OS Switch 141",
}


class OnTheDrawing(RepoReadOnly, unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        super().setUpClass()
        import build_layout_le as bl

        try:
            cls.bands, cls.joined, cls.corners = bdm.solve()
        except bl.BuildError as exc:
            if os.environ.get("SCHEMATIC_REQUIRED") == "1":
                raise AssertionError(f"needs the plugin (SCHEMATIC_REQUIRED=1): {exc}")
            raise unittest.SkipTest(str(exc))
        over = bdm.layer_files.read("plan_overrides", bdm.LOWER_LEVEL_SHEET, bdm.OVERRIDES.parent)
        cls.levels = bdm.band_levels(over)
        cls.found = bdm.named_tracks(cls.bands, cls.joined, over)
        cls.committed = filled_text(bdm.block_overrides())
        cls.lower, cls.lower_band, _found = bdm.lower_level_layer(cls.bands, cls.joined)

    def main_upper(self, text: str | None = None) -> block_layer.Layer:
        """The main and upper layer (build_device_map.main_upper_layer) with block_overrides.csv's text `text`
        (default: the committed file)."""
        found = bdm.named_tracks(self.bands, self.joined)
        rr = bdm.railroad.Railroad(bdm.sources(), upto="inputs")
        switches = bdm.railroad.join_main_upper(rr.level_control_points, rr.local_switches, bdm.SWITCHES.name)
        cp_of = {s: sw.cp for s, sw in switches.items() if sw.cp}
        p = bdm.block_overrides() if text is None else temp_file("block_overrides.csv", text)
        try:  # one file for every kind of its rows: the splits and the track pieces alike
            split, corners = bdm.split_edges(p, found=found), bdm.corner_blocks_of(self.bands, self.corners)
            _home, posts = bdm.home_and_posts(
                bdm.mast_inputs.drawn(self.bands, self.joined, found, bdm.LEVELS),
                bdm.Rules(cp_of, bdm.mast_inputs.LONG_CM, corners, frozenset(split.values())),
            )
            return bdm.main_upper_layer(self.bands, found, corners, posts, overrides=p)
        finally:
            if text is not None:
                remove(p)

    def without(self, needle: str) -> str:
        return "".join(line for line in self.committed.splitlines(True) if needle not in line)

    def test_a_link_is_part_of_the_lower_numbered_switchs_os_block_by_rule(self):
        parts = self.lower.parts
        self.assertEqual(parts["Track 9-11"]["part_of"], "OS Switch 9")
        self.assertIn("the rule", parts["Track 9-11"]["why"])
        self.assertEqual(parts["Track 13-15"]["part_of"], "OS Switch 15")
        self.assertIn("block_overrides.csv line", parts["Track 13-15"]["why"])

    def test_a_piece_marked_inside_stays_in_its_os_block_with_no_block_of_its_own(self):
        """block_overrides.csv's `inside`: the two halves of 35-39 stay inside OS Switch 35b and
        OS Switch 39, with no JMRI or layout block, so Mast 36RB's route to Mast 81 is 3 blocks, not 5; every other
        part follows the rule (a JMRI block of its own)."""
        lay = self.lower
        self.assertEqual(lay.inside, {"Track 35-39 at 35": "OS Switch 35b", "Track 35-39 at 39": "OS Switch 39"})
        self.assertFalse({"Track 35-39 at 35", "Track 35-39 at 39"} & set(lay.parts))
        self.assertEqual(len(lay.parts), 14)
        self.assertIn(["OS Switch 35b", "OS Switch 39"], [sorted(v) for v in lay.rows[self.lower_band].values()])
        self.assertNotIn("Track 35-39", lay.tracks)

    def test_os_switch_7_ends_at_the_switch(self):
        # Track Scale is one block, none of it inside OS Switch 7
        lay = self.lower
        self.assertNotIn("Track Scale at 7", lay.parts)
        scale = next(t for t, _h in lay.tracks.values() if t["name"] == "Track Scale")
        self.assertEqual(lay.cm["Track Scale"], scale["cm"])

    def test_every_level_folds_its_links(self):
        lay = self.main_upper()
        self.assertEqual({k: v["part_of"] for k, v in lay.parts.items()}, MAIN_UPPER_LINKS)
        for name in MAIN_UPPER_LINKS:
            self.assertNotIn(name, lay.tracks)
        self.assertIn("Track 119-121", lay.tracks)  # over LINK_CM, a block of its own

    def test_a_track_rows_block_is_an_os_block_id(self):
        """A track row gives its OS block's device ID (os:<n>, a crossover half's
        os:<n>:A-<end>), which comes back as the generated name."""
        rows = bdm.block_override_rows.read_block_overrides(bdm.block_overrides(), ("track",))
        got = {(r["switch_a"], r["switch_b"], r["end"]): (r["id"], r["block"]) for r in rows if r["level"] == "1"}
        self.assertEqual(got[("13", "15", "")], ("os:15", "OS Switch 15"))
        self.assertEqual(got[("35", "37", "")], ("os:35:A-33A", "OS Switch 35a"))

    def test_a_split_comes_from_the_same_file_as_the_other_rows_on_staging(self):
        """lower_level_layer reads every kind of block_overrides.csv from the one file it is given: without the Princess
        split, K-1 and K-2 are one track carrying two plan names, which stops."""
        p = temp_file("block_overrides.csv", self.without("1,split,37,39,"))
        try:
            with self.assertRaisesRegex(SchematicError, r"Track 37-39 carries names \['K-1', 'K-2'\]"):
                bdm.lower_level_layer(self.bands, self.joined, p)
            self.assertIn("Track K-1", self.lower.tracks)
        finally:
            remove(p)

    def test_a_split_comes_from_the_same_file_as_the_other_rows_on_main_and_upper(self):
        """No committed row splits a main level track. A split row of the file given is read there too: 107-109 is not
        drawn folded, so halving it stops."""
        self.assertIn("Track 107-109", self.main_upper().tracks)
        with self.assertRaisesRegex(SchematicError, "Track 107-109 is drawn as 1 track"):
            self.main_upper(self.committed + "2,split,107,109,,,,,,\n")

    def test_a_main_or_upper_row_applies_on_its_level(self):
        lay = self.main_upper(self.committed + "2,track,117,119,,,os:119,,,\n")
        self.assertEqual(lay.parts["Track 117-119"]["part_of"], "OS Switch 119")
        self.assertIn("block_overrides.csv line", lay.parts["Track 117-119"]["why"])
        self.assertEqual(self.main_upper().parts["Track 117-119"]["part_of"], "OS Switch 117")  # the rule
        lay = self.main_upper(self.committed + "3,track,117,119,,,os:119,,,\n")
        self.assertEqual(lay.parts["Track 117-119"]["part_of"], "OS Switch 117")  # a row of another level

    def renamed(self, names: dict):
        """(bands, found) with the name store's names of lower level strands changed ({strand: name}): each strand's
        owner row, by its ID (strand_keys.band_refs), renamed; the drawing is left as it is."""
        import strand_keys
        from hartlib.layout import device_ids
        from hartlib.layout import track_names

        bi = next(i for i, (t, _b, _o) in enumerate(self.bands) if self.levels.get(t) == 1)
        refs = strand_keys.band_refs(self.bands, self.joined, bi)
        owner = track_names.owner_names()
        for sid, name in names.items():
            owner[("1", device_ids.block_id([device_ids.strand_key(refs[sid][0])]))] = name
        over = bdm.layer_files.read("plan_overrides", bdm.LOWER_LEVEL_SHEET, bdm.OVERRIDES.parent)
        return self.bands, bdm.named_tracks(self.bands, self.joined, over, bdm.TrackNaming(owner=owner))

    def test_a_track_is_named_by_its_id_not_by_the_drawing(self):
        """The drawn strand names are not read: a strand renamed on the drawing keeps the store's name, and a rename
        in the store is the block's name."""
        import copy

        bands = copy.deepcopy(self.bands)
        bi = next(i for i, (t, _b, _o) in enumerate(bands) if self.levels.get(t) == 1)
        for s in bands[bi][1]["strands"].values():
            s["name"] = "Drawn"
        over = bdm.layer_files.read("plan_overrides", bdm.LOWER_LEVEL_SHEET, bdm.OVERRIDES.parent)
        names = {t["name"] for t in bdm.named_tracks(bands, self.joined, over)}
        self.assertEqual(names, {t["name"] for t in self.found})
        self.assertIn("Track S-1", names)
        _bands, found = self.renamed({"e22": "S-9"})
        self.assertIn("Track S-9", {t["name"] for t in found})
        self.assertNotIn("Track S-1", {t["name"] for t in found})

    def test_a_helix_track_its_plan_name_does_not_name_stops(self):
        with self.assertRaisesRegex(bdm.MapError, "which is not a helix track of plan_overrides.json"):
            bdm.named_tracks(self.bands, self.joined, naming=bdm.TrackNaming({}))

    def test_a_track_cut_by_the_level_split_is_one_block_by_the_ordinary_rule(self):
        """A helix track arrives as two pieces, the lower level's and main or upper's, cut at the level split; both
        carry its one plan name, so the ordinary rule names them one block, "Track <plan name>"."""
        found = bdm.named_tracks(self.bands, self.joined)
        by_name = {}
        for t in self.found + found:
            if any(k == "helix" for k, _v in t["ends"]):
                by_name.setdefault(t["name"], set()).add(t["level"])
        self.assertEqual(by_name, {"Track Helix Outer": {1, 2}, "Track Helix Inner": {1, 2}})


class TheCommand(RepoReadOnly, unittest.TestCase):
    """A data error from the lower level's rows ends main() with its one-line message and exit 2, as the others do."""

    def test_data_errors_exit_2(self):
        import contextlib
        import io
        from strand_records import LowerLevelMapError

        try:
            bdm.solve()
        except Exception as exc:  # noqa: BLE001  no plugin: nothing to run
            raise unittest.SkipTest(str(exc))
        for exc in (LowerLevelMapError("staging: bad"), bdm.railroad.FactsError("facts: bad")):
            with (
                self.subTest(exc=type(exc).__name__),
                unittest.mock.patch.object(bdm, "lower_level_generated_rows", side_effect=exc),
                contextlib.redirect_stderr(io.StringIO()) as err,
            ):
                self.assertEqual(bdm.main(["--check"]), 2)
            self.assertIn("bad", err.getvalue())


if __name__ == "__main__":
    unittest.main()
