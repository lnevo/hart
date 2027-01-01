"""The schematic plugin's mast rules over HART's committed plan."""

from __future__ import annotations

import sys
import unittest
from pathlib import Path

sys.path[:0] = [
    str(p / "tools/hartlib/src") for p in Path(__file__).resolve().parents if (p / "tools/hartlib/src").is_dir()
][:1] or sys.exit(f"no tools/hartlib/src above {__file__}")
import hartlib.root  # noqa: E402

hartlib.root.use("jmri/build/schematic/tests", "jmri/build/schematic")
import block_override_rows  # noqa: E402
from plugin_needed import skip_or_fail  # noqa: E402
from repo_read_only import RepoReadOnly  # noqa: E402
from schematic import mast_rule, plan_tracks  # noqa: E402
from schematic.block_overrides import MastExceptions, mast_exceptions, split_edges  # noqa: E402


class CommittedPlan(RepoReadOnly, unittest.TestCase):
    """The rules over the committed plan give exactly what the hand lists they replaced held (running_tracks_ and
    split_tracks_main_upper.csv, deleted 2026-11-20), and on the lower level Scale is running track, as the Princess
    balloon is by the owner's row."""

    @classmethod
    def setUpClass(cls):
        super().setUpClass()
        import build_device_map as bdm
        import build_layout_le as bl
        from hartlib.layout import railroad

        cls.levels = bdm.LEVELS
        try:
            bands, joined, _corners = bdm.solve()
        except bl.BuildError as exc:
            skip_or_fail(exc, "these data checks")
        rr = railroad.Railroad(bdm.sources(), upto="inputs")
        cls.bands = bands
        cls.found = bdm.named_tracks(bands, joined, rr.plan_overrides.data)
        cls.cp_of = {s: i.name for i in rr.level_control_points for s in i.switches}
        cls.lower_level = plan_tracks.tracks(bands, joined, {1: "H"}, levels={"Lower level": 1})
        plan_tracks.track_names(cls.lower_level)
        cls.lower_level_cp = {s: i.name for i in rr.interlockings if i.level == 1 for s in i.switches}
        cls.splits = block_override_rows.read_overrides(bdm.block_overrides())

    def test_running_track_on_main_and_upper_is_the_old_hand_list(self):
        self.assertEqual(
            mast_rule.running_tracks(self.bands, self.found, self.cp_of),
            set(),
        )

    def test_running_track_on_staging_is_scale(self):
        # the lower level's own rule names its two 5-7 tracks in plan order (plan_tracks.plan_order): East Ext (5B-7A)
        # is 1, Scale (5C-7B) is 2
        self.assertEqual(mast_rule.running_tracks(self.bands, self.lower_level, self.lower_level_cp), {"Track 5-7 2"})

    def test_the_owners_mast_exceptions(self):
        self.assertEqual(mast_exceptions(self.found, self.levels, self.splits), MastExceptions())
        self.assertEqual(
            mast_exceptions(self.lower_level, {"Lower level": 1}, self.splits),
            MastExceptions(running=frozenset({"Track 37-39"})),
        )

    def test_the_owners_block_splits(self):
        self.assertEqual(split_edges(self.found, self.levels, self.splits), {})
        # the lower level's: the Princess balloon, K-2 and K-1 (a level 1 row since step 5 part 1)
        self.assertEqual(set(split_edges(self.lower_level, {"Lower level": 1}, self.splits).values()), {"Track 37-39"})


if __name__ == "__main__":
    unittest.main()
