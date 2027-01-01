"""block_override_rows.py: block_overrides.csv's rows, their error paths, and the rows as the plugin's Overrides."""

from __future__ import annotations

import sys
import tempfile
import unittest
from pathlib import Path

sys.path[:0] = [
    str(p / "tools/hartlib/src") for p in Path(__file__).resolve().parents if (p / "tools/hartlib/src").is_dir()
][:1] or sys.exit(f"no tools/hartlib/src above {__file__}")
import hartlib.root  # noqa: E402

hartlib.root.use("jmri/build/schematic")
import block_override_rows  # noqa: E402
from map_error import MapError  # noqa: E402
from hartlib.layout import hand_lists  # noqa: E402

HEAD = ",".join(block_override_rows.OVERRIDE_COLUMNS) + "\n"


def split(level, a, b, parallel="", notes=""):
    """A block_overrides.csv split row."""
    return f"{level},split,{a},{b},{parallel},,,,,{notes}\n"


class BlockOverrides(unittest.TestCase):
    """block_override_rows.read_block_overrides: the one reader of block_overrides.csv, which checks every row's shape for its
    kind whichever kinds the caller asks for, and names the file and line of a bad one."""

    def read(self, text, kinds=block_override_rows.OVERRIDE_KINDS):
        with tempfile.TemporaryDirectory() as d:
            path = Path(d) / "block_overrides.csv"
            path.write_text(text, encoding="utf-8")
            return block_override_rows.read_block_overrides(path, kinds)

    def test_rows_of_the_kinds_asked_for_with_their_lines(self):
        text = (
            HEAD
            + split(3, 227, 241, notes="the owner's choice")
            + "1,track,1,3,,1,os:1,12.5,,a\n"
            + "1,crossover_half,7,13,1,,os:7:A-13C,,,b\n"
        )
        rows = self.read(text)
        self.assertEqual([(r["line"], r["kind"]) for r in rows], [(2, "split"), (3, "track"), (4, "crossover_half")])
        self.assertEqual(rows[1]["cm"], 12.5)
        # a track row's OS block comes back by its generated name, its id beside it
        self.assertEqual((rows[1]["block"], rows[1]["id"]), ("OS Switch 1", "os:1"))
        # a crossover half's too, named by its letter (parallel 1 is a), which it carries as `half`
        self.assertEqual((rows[2]["block"], rows[2]["id"], rows[2]["half"]), ("OS Switch 7a", "os:7:A-13C", "a"))
        self.assertIsNone(rows[0]["cm"])
        self.assertEqual(rows[0]["notes"], "the owner's choice")
        self.assertEqual([r["line"] for r in self.read(text, ("split",))], [2])
        self.assertEqual([r["line"] for r in self.read(text, ("track", "crossover_half"))], [3, 4])

    def test_a_bad_row_of_another_kind_still_stops(self):
        text = HEAD + split(3, 227, 241) + "1,track,1,3,,1,Track 1-3,,,\n"
        with self.assertRaisesRegex(
            MapError,
            r"block_overrides.csv: line 3 \(level 1, kind track\): block "
            "'Track 1-3' is no OS block ID",
        ):
            self.read(text, ("split",))

    def test_shapes(self):
        for row, msg in (
            ("1,spur,9,11,,,OS Switch 9,,,\n", "kind one of split, track, crossover_half"),
            ("3,split,227,241,,,OS Switch 227,,,\n", "no end, block, cm or inside"),
            ("3,split,x,241,,,,,,\n", "are switch numbers"),
            ("3,split,227,241,5,,,,,\n", "parallel '5'"),
            ("3,split,227,241,,241,,,,\n", "no end, block, cm or inside"),
            ("3,split,227,241,,,,,yes,\n", "no end, block, cm or inside"),
            ("1,track,9,11,,,os:9,,no,\n", "inside is yes or empty"),
            ("1,track,9,11,,9,os:9,0,,\n", "cm '0' is a length in cm, more than 0"),
            ("1,track,9,11,,9,os:9,abc,,\n", "cm 'abc' is a length"),
            ("1,track,9,,,,os:9,,,\n", "a track between two switches"),
            ("1,crossover_half,7,13,1,,os:7:A-13C,,yes,\n", "with no end, cm or inside"),
            ("1,crossover_half,7,13,3,,os:7:A-13C,,,\n", r"parallel 1 or 2 \(its letter a or b\)"),
            ("1,crossover_half,7,13,1,,os:7:A-5B,,,\n", "as its block ID has them"),
            ("1,crossover_half,7,13,1,,OS Switch 7,,,\n", "is no crossover half's OS block ID"),
            ("1,crossover_half,7,13,1,,os:7,,,\n", "is no crossover half's OS block ID"),
            ("1,track,9,11\n", "block '' is no OS block"),  # short: its trailing fields empty
            ("1,track,9,11,,,OS Switch 9,,,\n", "block 'OS Switch 9' is no OS block ID"),  # by name
            ("1,track,9,11,,,os:9:A-13C,,,\n", "no crossover_half row of Switch 9 whose leg A runs to Switch 13"),
            ("1,track,9,11,,,os:9,,,a,extra\n", "more fields than the header's 10"),
        ):
            with self.subTest(row=row), self.assertRaisesRegex(MapError, f"block_overrides.csv: line 2.*{msg}"):
                self.read(HEAD + row)

    def test_a_short_row_reads_its_trailing_fields_as_empty(self):
        rows = self.read(HEAD + "1,crossover_half,7,13,2,,os:7:A-13C\n" + split(3, 227, 241).replace(",,,,,\n", "\n"))
        self.assertEqual(
            [(r["kind"], r["block"], r["notes"], r["cm"]) for r in rows],
            [("crossover_half", "OS Switch 7b", "", None), ("split", "", "", None)],
        )

    def test_a_crossover_half_letter_is_given_once(self):
        with self.assertRaisesRegex(MapError, "line 3: Switch 7's half a is given on line 2 too"):
            self.read(HEAD + "1,crossover_half,7,13,1,,os:7:A-13C\n1,crossover_half,7,5,1,,os:7:A-5B\n")
        with tempfile.TemporaryDirectory() as d:
            path = Path(d) / block_override_rows.OVERRIDES_NAME
            path.write_text(HEAD + "1,crossover_half,7,13,1,,os:7:A-13C\n1,crossover_half,7,5,2,,os:7:A-5B\n")
            self.assertEqual(hand_lists.half_letters(path), {("1", "os:7:A-13C"): "a", ("1", "os:7:A-5B"): "b"})

    def test_an_unknown_kind_asked_for_stops(self):
        with self.assertRaisesRegex(MapError, "no kind helix"):
            self.read(HEAD, ("helix",))

    def test_the_rows_as_the_plugins_overrides(self):
        text = (
            HEAD
            + split(3, 227, 241, parallel=2)
            + "1,track,1,3,,1,os:1,12.5,yes,a\n"
            + "1,crossover_half,7,13,1,,os:7:A-13C,,,b\n"
            + "2,crossover_half,119,,2,,os:119:B,,,c\n"
            + "1,running,39,37\n"
        )
        with tempfile.TemporaryDirectory() as d:
            path = Path(d) / "block_overrides.csv"
            path.write_text(text, encoding="utf-8")
            got = block_override_rows.read_overrides(path)
        self.assertEqual(got.where, "block_overrides.csv")
        self.assertEqual(got.splits, [(2, 3, ("227", "241"), 2)])
        self.assertEqual(got.running, [(6, 1, ("37", "39"), None, "")])
        self.assertEqual(got.tracks, [(3, 1, ("1", "3"), "OS Switch 1", None, "1", 12.5, True)])
        # a lower level half by where its leg A track runs, a main or upper one by its plan label
        self.assertEqual(got.halves, [(4, 1, "7", "OS Switch 7a", "13"), (5, 2, "119B", "OS Switch 119b", "")])

    def test_the_committed_file_reads(self):
        import build_device_map as bdm

        rows = block_override_rows.read_block_overrides(bdm.block_overrides())
        self.assertEqual({r["kind"] for r in rows}, set(block_override_rows.OVERRIDE_KINDS))
        splits = [r for r in rows if r["kind"] == "split"]
        self.assertTrue(splits and all(r["notes"].startswith("OWNER'S CHOICE, not a rule") for r in splits))


if __name__ == "__main__":
    unittest.main()
