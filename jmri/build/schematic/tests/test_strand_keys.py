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
import strand_keys as sk  # noqa: E402

REFS = {"s1": ("1C-3B", False), "s2": ("5C-7B #2", True)}


class StrandNames(unittest.TestCase):
    def names(self, store: sk.NameStore, got: dict[str, str]) -> tuple[dict[str, str], mock.MagicMock]:
        bands: list[tuple[str, dict, dict]] = [("Staging level", {}, {})]
        with (
            mock.patch.object(sk, "band_refs", return_value=REFS) as refs,
            mock.patch.object(sk.track_names, "piece_names", return_value=got) as piece_names,
        ):
            out = sk.strand_names(bands, {}, 0, store)
        refs.assert_called_once_with(bands, {}, 0)
        return out, piece_names

    def test_each_strand_takes_its_piece_name_from_the_store(self) -> None:
        store = sk.NameStore({"x": 1}, {("1", "1C-3B"): "S-1"}, Path("/data"))
        out, piece_names = self.names(store, {"1C-3B": "S-1"})
        self.assertEqual(out, {"s1": "S-1"})
        piece_names.assert_called_once_with({"x": 1}, {"1C-3B", "5C-7B #2"}, store.owner, Path("/data"))

    def test_with_no_folder_the_store_reads_the_repo_data(self) -> None:
        _out, piece_names = self.names(sk.NameStore({}), {})
        self.assertEqual(piece_names.call_args.args[2:], (None, sk.pd.DATA))

    def test_a_name_that_does_not_read_stops_naming_the_band(self) -> None:
        with (
            mock.patch.object(sk, "band_refs", return_value=REFS),
            mock.patch.object(sk.track_names, "piece_names", side_effect=sk.track_names.TrackNameError("bad")),
            self.assertRaisesRegex(sk.LowerLevelMapError, "^Main level: bad$"),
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
        with self.assertRaisesRegex(sk.LowerLevelMapError, "is no track trial key"):
            sk.piece_of("OS Switch 5")

    def test_a_strand_carries_at_least_one_block(self) -> None:
        for count_keys in (sk.strand_placeholders, sk.strand_ids):
            with self.subTest(count_keys.__name__), self.assertRaises(ValueError):
                count_keys(("5C-7B", False), 0)


if __name__ == "__main__":
    unittest.main()
