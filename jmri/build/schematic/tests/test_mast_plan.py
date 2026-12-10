"""mast_plan.py and the rules in mast_rule.py that replaced the hand lists: each rule on a small
hand-made band, its error paths, and, as data checks over the committed plan under RepoReadOnly, that the rules give
exactly what the deleted hand lists held."""

from __future__ import annotations

import sys
import tempfile
import unittest
import unittest.mock
from pathlib import Path

sys.path[:0] = [
    str(p / "tools/hartlib/src") for p in Path(__file__).resolve().parents if (p / "tools/hartlib/src").is_dir()
][:1] or sys.exit(f"no tools/hartlib/src above {__file__}")
import hartlib.root  # noqa: E402

hartlib.root.use("jmri/build/schematic/tests", "jmri/build/schematic")  # repo_read_only.py
import mast_plan as mp  # noqa: E402
import mast_rule as mr  # noqa: E402
import block_override_rows  # noqa: E402
from map_error import MapError  # noqa: E402
import plan_tracks  # noqa: E402
from hartlib.layout import hand_lists, track_names  # noqa: E402
from mast_plan_fixtures import end, link, node, track  # noqa: E402


# ---------------------------------------------------------------- numbers


class Numbers(unittest.TestCase):
    """An intermediate's number is its milepost in tenths, odd westbound and even eastbound."""

    def test_odd_west_even_east(self):
        self.assertEqual([mp.signal_number(6.7, w) for w in (True, False)], [67, 68])
        self.assertEqual([mp.signal_number(6.714, w) for w in (True, False)], [67, 68])
        # on an even tenth the eastward signal keeps it and the westward one takes the next odd number
        self.assertEqual([mp.signal_number(6.6, w) for w in (True, False)], [67, 66])

    def test_the_tenth_is_cut_not_rounded(self):
        self.assertEqual(mp.signal_number(6.799, False), 68)
        self.assertEqual(mp.signal_number(6.799, True), 67)

    def test_float_noise_under_a_tenth_still_counts_as_that_tenth(self):
        m = 0.7 + 0.1
        self.assertLess(m, 0.8)
        self.assertEqual((mp.signal_number(m, True), mp.signal_number(m, False)), (9, 8))

    def test_with_no_line_code_names_stop_under_100(self):
        self.assertEqual(mp.signal_number(9.8, False), 98)
        with self.assertRaisesRegex(MapError, "gives intermediate number 99; names with no line code stop at 98"):
            mp.signal_number(9.8, True)
        self.assertEqual(mp.signal_number(9.8, True, "A"), 99)
        for m in (9.9, 10.0, 12.34):
            for west in (True, False):
                with self.assertRaisesRegex(MapError, "names with no line code stop at 98"):
                    mp.signal_number(m, west)

    def test_with_a_line_code_there_is_no_stop(self):
        self.assertEqual([mp.signal_number(9.9, w, "B") for w in (True, False)], [99, 100])
        self.assertEqual(mp.signal_number(12.34, True, "A"), 123)

    def test_node_mileposts_take_each_strands_ends_first_one_wins(self):
        band = {"mp": {"s1": ("N1", 5.7, 0.5, "N2"), "s2": ("N2", 6.3, 0.25, "N3"), "s3": ("N4", 1.0, 0.0, "N1")}}
        got = mp.node_mileposts(band)
        self.assertEqual(got["N1"], 5.7)
        self.assertAlmostEqual(got["N2"], 6.2)
        self.assertAlmostEqual(got["N3"], 6.55)
        self.assertEqual(got["N4"], 1.0)

    def test_line_codes(self):
        self.assertEqual(mp.LINE_CODE, {1: "", 2: "A", 3: "B"})


class AssignNumbers(unittest.TestCase):
    """Two pairs a tenth apart share a westward number (6.6 and 6.7 both give 67): the lower milepost keeps it, the
    other takes the next number of its parity no intermediate holds or would hold, and the shift is printed."""

    @staticmethod
    def masts(*mps, code="", west=True):
        return [
            mp.Pending(
                code, mp.signal_number(m, west, code), m, dict(dir="west" if west else "east", milepost=round(m, 3))
            )
            for m in mps
        ]

    def named(self, masts):
        with unittest.mock.patch("sys.stderr") as err:
            got = mp.assign_numbers(masts)
        return got, "".join(c.args[0] for c in err.write.call_args_list)

    def names(self, masts):
        got, printed = self.named(masts)
        return [m["name"] for m in got], printed

    def test_no_clash_keeps_every_natural_number_and_prints_nothing(self):
        got, printed = self.names(self.masts(6.6) + self.masts(6.6, west=False) + self.masts(6.9))
        self.assertEqual(got, ["67", "66", "69"])
        self.assertEqual(printed, "")

    def test_the_lower_milepost_keeps_the_number_whatever_the_order(self):
        for order in ((6.6, 6.7), (6.7, 6.6)):
            got, printed = self.names(self.masts(*order))
            self.assertEqual(dict(zip(order, got)), {6.6: "67", 6.7: "69"})
            self.assertIn("MP 6.700 would be intermediate 67, which MP 6.600 holds; named 69", printed)

    def test_a_shift_never_takes_another_masts_natural_number(self):
        got, _ = self.names(self.masts(6.6, 6.7, 6.9))
        self.assertEqual(got, ["67", "71", "69"])

    def test_name_comes_first_and_the_working_fields_are_left_out(self):
        got, _ = self.named(self.masts(6.7))
        self.assertEqual(got, [dict(name="67", dir="west", milepost=6.7)])
        self.assertEqual(list(got[0]), ["name", "dir", "milepost"])

    def test_the_masts_keep_their_order(self):
        got, _ = self.names(self.masts(6.9, 6.6, 6.7))
        self.assertEqual(got, ["69", "67", "71"])

    def test_the_line_code_keeps_the_levels_apart(self):
        got, _ = self.names(self.masts(6.7) + self.masts(6.7, code="A") + self.masts(6.6, code="A"))
        self.assertEqual(got, ["67", "A69", "A67"])

    def test_a_shift_past_98_with_no_line_code_stops_the_build(self):
        with self.assertRaisesRegex(
            MapError, "intermediate 97 is held by MP 9.600 and the next free number 99 is over 98"
        ):
            self.names(self.masts(9.6, 9.7))
        got, _ = self.names(self.masts(9.6, 9.7, code="B"))
        self.assertEqual(got, ["B97", "B99"])


# ---------------------------------------------------------------- running track and exit dwarfs


class LetterOrder(unittest.TestCase):
    """Two masts of one number and direction are lettered A and B in the plan order of the tracks they face
    (plan_tracks.letter_order), as parallel track numbers are (plan_order), not by drawn row."""

    @staticmethod
    def t(*ends, trial="Track e1"):
        return dict(plan_ends=ends, trial=[trial])

    def test_a_track_end_sorts_by_number_half_letter_and_leg_then_any_other_end(self):
        keys = ["end", "105B", "103BA", "helix", "103AB", "9C", "9B"]
        self.assertEqual(
            sorted(keys, key=track_names.end_order), ["9B", "9C", "103AB", "103BA", "105B", "end", "helix"]
        )

    def test_spurs_follow_their_numbers(self):
        """Mast 210LA faces Track 209 Spur 1 (from 209B), 210LB Spur 2 (from 209C)."""
        one, two = self.t("209B", "end"), self.t("209C", "end", trial="Track e2")
        self.assertLess(plan_tracks.letter_order(one, 0, "B"), plan_tracks.letter_order(two, 0, "C"))

    def test_the_lower_plan_end_first_whatever_the_leg(self):
        """At Switch 203 the A mast faces Track 203-211 (from leg B), the B mast Track 203-207 (from leg C); at a
        crossover's halves the half letter of the lower end decides (217AB before 217BA)."""
        self.assertLess(
            plan_tracks.letter_order(self.t("203B", "211BB"), 0, "B"),
            plan_tracks.letter_order(self.t("203C", "207A"), 0, "C"),
        )
        self.assertLess(
            plan_tracks.letter_order(self.t("217AB", "221BB"), 0, "B"),
            plan_tracks.letter_order(self.t("217BA", "219C"), 0, "A"),
        )

    def test_a_balloon_loops_halves_by_half(self):
        loop = self.t("107B", "107C")
        self.assertLess(plan_tracks.letter_order(loop, 1, "B"), plan_tracks.letter_order(loop, 2, "C"))


class Running(unittest.TestCase):
    """mast_rule.running_tracks on a siding from Switch 1 (CP 1) through local crossover half 5A to Switch 3 (CP 3):
    5A's points A take the siding from Switch 1, its leg B runs on to Switch 3, leg C joins 5B."""

    def bands(self, x_label="5A"):
        n = {
            "N1": node("1", {"A": "m1", "B": "a"}),
            "X": node(x_label, {"A": "a", "B": "b", "C": "c"}),
            "Y": node(x_label[:-1] + "B" if x_label.endswith("A") else "9", {"A": "d", "B": "e", "C": "c"}),
            "N3": node("3", {"A": "m3", "C": "b"}),
            "E1": end("d", "bumper"),
            "E2": end("e", "bumper"),
            "O1": end("m1", "open"),
            "O3": end("m3", "open"),
        }
        st = {
            "a": link(("N1", "B"), ("X", "A")),
            "b": link(("X", "B"), ("N3", "C")),
            "c": link(("X", "C"), ("Y", "C")),
            "d": link(("Y", "A"), ("E1", "E")),
            "e": link(("Y", "B"), ("E2", "E")),
            "m1": link(("N1", "A"), ("O1", "E")),
            "m3": link(("N3", "A"), ("O3", "E")),
        }
        return [("Main level", {"nodes": n, "strands": st}, {})]

    def found(self, second_main=False):
        return [
            track("Track 1-5", [("N1", "B"), ("X", "A")], (("sw", "1"), ("sw", "5"))),
            track("Track 3-5", [("X", "B"), ("N3", "C")], (("sw", "5"), ("sw", "3")), main=second_main),
            track("Track 5 Spur 1", [("Y", "A"), ("E1", "E")], (("sw", "5"), ("bumper", None))),
        ]

    def test_a_siding_through_a_local_crossover_joins_two_interlockings(self):
        got = mr.running_tracks(self.bands(), self.found(), {"1": "CP 1", "3": "CP 3"})
        self.assertEqual(got, {"Track 1-5", "Track 3-5"})

    def test_one_interlocking_at_both_ends_is_no_running_track(self):
        self.assertEqual(mr.running_tracks(self.bands(), self.found(), {"1": "CP 1", "3": "CP 1"}), set())

    def test_an_end_in_no_interlocking_is_no_running_track(self):
        self.assertEqual(mr.running_tracks(self.bands(), self.found(), {"1": "CP 1"}), set())

    def test_a_main_track_ends_the_chain(self):
        self.assertEqual(
            mr.running_tracks(self.bands(), self.found(second_main=True), {"1": "CP 1", "3": "CP 3"}), set()
        )

    def test_a_plain_switch_is_no_crossover(self):
        self.assertEqual(mr.running_tracks(self.bands("5"), self.found(), {"1": "CP 1", "3": "CP 3"}), set())

    def test_through_leg_keeps_to_the_halfs_through_route(self):
        band = self.bands()[0][1]
        self.assertEqual([mr.through_leg(band, "X", p) for p in "ABC"], ["B", "A", None])
        self.assertIsNone(mr.through_leg(band, "N1", "B"))  # a switch with no partner half

    def test_a_track_between_two_interlockings_needs_no_crossover(self):
        found = [track("Track 1-3", [("N1", "B"), ("N3", "C")], (("sw", "1"), ("sw", "3")))]
        self.assertEqual(mr.running_tracks(self.bands(), found, {"1": "CP 1", "3": "CP 3"}), {"Track 1-3"})


class Spurs(unittest.TestCase):
    """mast_rule.signalled_spurs: a spur off a main track at a switch in no interlocking gets an exit dwarf."""

    def found(self, main=True):
        return [
            track("Track 7 Spur", [("N7", "C"), ("E", "E")], (("sw", "7"), ("bumper", None))),
            track("Track 5-7", [("N5", "B"), ("N7", "A")], (("sw", "5"), ("sw", "7")), main=main),
        ]

    def test_a_spur_off_the_main_at_a_local_switch(self):
        self.assertEqual(mr.signalled_spurs(self.found(), {}), {"Track 7 Spur"})

    def test_not_at_an_interlocking_switch(self):
        self.assertEqual(mr.signalled_spurs(self.found(), {"7": "CP 5"}), set())

    def test_not_off_a_yard_track(self):
        self.assertEqual(mr.signalled_spurs(self.found(main=False), {}), set())


HEAD = ",".join(block_override_rows.OVERRIDE_COLUMNS) + "\n"


def split(level, a, b, parallel="", notes=""):
    """A block_overrides.csv split row."""
    return f"{level},split,{a},{b},{parallel},,,,,{notes}\n"


class BlockSplits(unittest.TestCase):
    """block_override_rows.read_block_splits: the owner's block splits (block_overrides.csv kind split), by level and end
    switches."""

    FOUND = [
        track("Track 227-241", [("A", "B"), ("B", "C")], (("sw", "227"), ("sw", "241")), level=3),
        track("Track 5-7", [("C", "B"), ("D", "C")], (("sw", "5"), ("sw", "7")), level=1),
    ]

    def read(self, text, levels=None):
        with tempfile.TemporaryDirectory() as d:
            path = Path(d) / "block_overrides.csv"
            path.write_text(text, encoding="utf-8")
            return block_override_rows.read_block_splits(path, self.FOUND, levels or {"Upper": 3})

    def test_a_row_names_its_track(self):
        self.assertEqual(self.read(HEAD + split(3, 227, 241, notes="x")), {"Track 227-241"})

    def test_a_row_of_another_level_is_left_out(self):
        self.assertEqual(self.read(HEAD + split(3, 227, 241, notes="x"), {"Staging level": 1}), set())

    def test_the_other_kinds_are_not_splits(self):
        text = HEAD + "3,track,227,241,,,os:227,,,x\n" + split(1, 5, 7)
        self.assertEqual(self.read(text), set())

    def test_errors(self):
        for text, msg in (
            ("level,switch_a,switch_b,parallel,notes\n3,227,241,,\n", "columns"),
            (HEAD + split(4, 227, 241), r"line 2 \(level 4, kind split\): level is 1, 2 or 3"),
            (HEAD + split(3, 241, 227), "lower first"),
            (HEAD + split(3, 5, 7), "no track runs Switch 5 to Switch 7"),
            (HEAD + split(3, 227, 241) * 2, "already split on line 2"),
        ):
            with self.assertRaisesRegex(MapError, msg):
                self.read(text)

    def test_a_missing_file_is_a_map_error(self):
        with self.assertRaisesRegex(MapError, "cannot read"):
            block_override_rows.read_block_splits(Path("/nonexistent/block_overrides.csv"), self.FOUND, {"Upper": 3})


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

    def test_the_committed_file_reads(self):
        import build_device_map as bdm

        rows = block_override_rows.read_block_overrides(bdm.block_overrides())
        self.assertEqual({r["kind"] for r in rows}, set(block_override_rows.OVERRIDE_KINDS))
        splits = [r for r in rows if r["kind"] == "split"]
        self.assertTrue(splits and all(r["notes"].startswith("OWNER'S CHOICE, not a rule") for r in splits))


if __name__ == "__main__":
    unittest.main()
