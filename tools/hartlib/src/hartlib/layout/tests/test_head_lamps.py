"""hartlib.layout.head_lamps: the lamps JMRI can show on a head from the SML snapshot, and the pins a head takes for them."""

from __future__ import annotations

import sys
import tempfile
import unittest
from pathlib import Path

sys.path[:0] = [
    str(p / "tools/hartlib/src") for p in Path(__file__).resolve().parents if (p / "tools/hartlib/src").is_dir()
][:1] or sys.exit(f"no tools/hartlib/src above {__file__}")
from hartlib.layout import head_lamps as H  # noqa: E402


def pair(source, dest, clear="Clear", enabled=True):
    return {"source": source, "dest": dest, "enabled": enabled, "turnouts": [], "blocks": [], "clear_aspect": clear}


# Mast 1 (two heads) leads to Mast 2 on its main route and to Bumper 9 on its diverging one; Mast 2 (one head) leads
# on to Mast 3; Mast 3 has no pairs, so JMRI holds it at Stop; Mast 4 has only a disabled pair (signal_coordinator's).
SNAP = {
    "masts": ["Mast 1", "Mast 2", "Mast 3", "Mast 4", "Bumper 9"],
    "pairs": [
        pair("Mast 1", "Mast 2"),
        pair("Mast 1", "Bumper 9", "Diverging Approach"),
        pair("Mast 2", "Mast 3"),
        pair("Mast 4", "Mast 2", enabled=False),
    ],
}


class Lamps(unittest.TestCase):
    def test_pins_follow_the_lamps_a_head_lights(self):
        self.assertEqual(H.pins({"red"}), 1)
        self.assertEqual(H.pins(set()), 1)
        self.assertEqual(H.pins({"red", "yellow"}), 2)
        self.assertEqual(H.pins({"red", "yellow", "green"}), 3)
        self.assertEqual(H.pins({"green"}), 3)

    def test_aspects_follow_the_basic_rule(self):
        self.assertEqual(H.aspects(False, False), ("Clear", "Approach"))
        self.assertEqual(H.aspects(True, False), ("Diverging Clear", "Diverging Approach"))
        self.assertEqual(H.aspects(False, True), (None, "Approach"))  # toward a bumper: never Clear
        self.assertEqual(H.aspects(None, False), (None, None))  # no clear case in the twin

    def test_diverging_comes_from_the_twins_clear_aspect_on_two_head_masts_only(self):
        self.assertIs(H.diverging(False, "Diverging Clear"), False)
        self.assertIs(H.diverging(True, "Diverging Clear"), True)
        self.assertIs(H.diverging(True, "Clear"), False)
        self.assertIsNone(H.diverging(True, None))

    def test_a_heads_lamps_come_from_its_place_in_the_appearance(self):
        self.assertEqual(H.lamps("two-searchlight", 0, ["Clear", "Diverging Approach"]), {"red", "green"})
        self.assertEqual(H.lamps("two-searchlight", 1, ["Clear", "Diverging Approach"]), {"red", "yellow"})
        self.assertEqual(H.lamps("one-low", 0, [None]), {"red"})


class MastPins(unittest.TestCase):
    def test_each_head_of_a_mast_gets_the_pins_it_lights(self):
        by_source = H.routes(SNAP)
        # top: Clear and Approach toward Mast 2; bottom: Diverging Approach only, toward the bumper
        self.assertEqual(H.mast_pins(SNAP, "Mast 1", "two-searchlight", 2, by_source), (3, 2))
        # Mast 3 has no pairs: Mast 2 never shows Clear
        self.assertEqual(H.mast_pins(SNAP, "Mast 2", "one-searchlight", 1, by_source), (2,))
        self.assertEqual(H.mast_pins(SNAP, "Mast 3", "one-searchlight", 1, by_source), (1,))  # pinned red

    def test_a_disabled_pair_counts_for_the_masts_signal_coordinator_runs(self):
        self.assertEqual(H.coordinated(SNAP), {"Mast 4"})
        self.assertEqual(H.mast_pins(SNAP, "Mast 4", "one-searchlight", 1, H.routes(SNAP)), (3,))
        self.assertEqual(H.mast_pins(SNAP, "Mast 4", "one-searchlight", 1, H.routes(SNAP, ())), (1,))

    def test_a_mast_the_snapshot_does_not_list_keeps_three_pins_a_head(self):
        self.assertEqual(H.mast_pins(SNAP, "Mast 99", "two-searchlight", 2, H.routes(SNAP)), (3, 3))


class Read(unittest.TestCase):
    def test_the_repo_snapshot_reads(self):
        snap = H.read()
        self.assertTrue(snap["pairs"] and snap["masts"])

    def test_a_file_with_no_pairs_or_masts_stops_by_name(self):
        with tempfile.TemporaryDirectory() as tmp:
            p = Path(tmp) / "sml_resolved.json"
            p.write_text('{"masts": []}', encoding="utf-8")
            with self.assertRaisesRegex(H.SnapshotReadError, "sml_resolved.json: no pairs or masts list"):
                H.read(p)
            p.write_text("{", encoding="utf-8")
            with self.assertRaises(H.SnapshotReadError):
                H.read(p)


if __name__ == "__main__":
    unittest.main()
