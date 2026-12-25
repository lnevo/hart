from __future__ import annotations

import sys
import unittest
from pathlib import Path
from unittest import mock

sys.path[:0] = [
    str(p / "tools/hartlib/src") for p in Path(__file__).resolve().parents if (p / "tools/hartlib/src").is_dir()
][:1] or sys.exit(f"no tools/hartlib/src above {__file__}")
import hartlib.root  # noqa: E402

hartlib.root.use("jmri/build/schematic")
import staging_keys as sk  # noqa: E402

REFS = {"s1": ("1C-3B", False), "s2": ("5C-7B #2", True)}


class StrandNames(unittest.TestCase):
    def test_a_name_that_does_not_read_stops_naming_the_band(self) -> None:
        with (
            mock.patch.object(sk, "band_refs", return_value=REFS),
            mock.patch.object(sk.track_names, "piece_names", side_effect=sk.track_names.TrackNameError("bad")),
            self.assertRaisesRegex(sk.StagingMapError, "^Main level: bad$"),
        ):
            sk.strand_names([("Main level", {}, {})], {}, 0, sk.NameStore({}))


class Keys(unittest.TestCase):
    def test_a_strand_against_its_piece_counts_its_blocks_from_the_far_end(self) -> None:
        self.assertEqual(sk.strand_placeholders(("5C-7B", False), 2), ["Track 5C-7B 1/2", "Track 5C-7B 2/2"])
        self.assertEqual(sk.strand_placeholders(("5C-7B", True), 2), ["Track 5C-7B 2/2", "Track 5C-7B 1/2"])
        self.assertEqual(sk.strand_placeholders(("5C-7B", True)), ["Track 5C-7B"])

    def test_a_track_key_reads_back_to_its_piece(self) -> None:
        self.assertEqual(sk.piece_of("Track 37C-39C #2 1/2"), ("37C-39C #2", 1, 2))
        self.assertEqual(sk.piece_of(sk.track_placeholder("5C-7B", 1, 1)), ("5C-7B", 1, 1))
        with self.assertRaisesRegex(sk.StagingMapError, "is no track trial key"):
            sk.piece_of("OS Switch 5")

    def test_a_strand_carries_at_least_one_block(self) -> None:
        for count_keys in (sk.strand_placeholders, sk.strand_ids):
            with self.subTest(count_keys.__name__), self.assertRaises(ValueError):
                count_keys(("5C-7B", False), 0)


if __name__ == "__main__":
    unittest.main()
