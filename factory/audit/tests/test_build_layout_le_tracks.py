"""build_layout_le: final review, loop and crossover, level masts: wiki/pipelines/schematic-panels.md"""

from __future__ import annotations

import copy
import re
import sys
import tempfile
import unittest
import xml.etree.ElementTree as ET
from collections import Counter
from pathlib import Path
from unittest import mock

sys.path[:0] = [
    str(p / "tools/hartlib/src") for p in Path(__file__).resolve().parents if (p / "tools/hartlib/src").is_dir()
][:1] or sys.exit(f"no tools/hartlib/src above {__file__}")
from hartlib.layout import paths  # noqa: E402
from hartlib.layout import tables  # noqa: E402
from le_build_fixtures import AUDIT, B, LEVEL_BLOCKS, anchor_panel  # noqa: E402


class FinalReview(unittest.TestCase):
    """The 2026-11-16 code review's findings on the cut-over build."""

    def test_staging_le_labels_from_its_preferences(self) -> None:
        own = B.schematic()[0][0][2]["le_labels"]  # preferences.json[staging]: buttons that step, yard columns
        self.assertEqual(own["extra_steps"], [["Track EH-1", "Track EH-2", "Track EH-3"]])
        self.assertEqual(own["extra_follow"], [["Track W-1", "Track W-2"]])
        south = [["S-R", "S-1", "S-2", "S-3", "S-4"]]
        self.assertEqual(own["name_columns"], south)
        self.assertNotIn("lamp_columns", own)  # the lamps are parked and off every panel (2026-11-21)

    def test_level_le_labels_from_main_upper_preferences(self) -> None:
        # preferences.json[main_upper] sets the page and both levels: its flat le_labels reach every band (staging
        # through the page), and each level's own keys are band-keyed (le_band_labels), as the plugin combines them
        bands, page = B.schematic()
        _sheet, le_mod, _core = B.plugin()
        self.assertEqual(
            page["le_labels"], {"switch_prefix": "SW-", "switch_size": 12, "station_size": 14, "station_gap": 10}
        )
        # a copy of the page, as the build passes it (dict(page, band_align=...)): a band-only key in the flat
        # le_labels would stop there
        opts = dict(zip((B.band_key(t) for t, _b, _o in bands), le_mod.le_labels.options(bands, dict(page))))
        for key in ("Staging", "Main", "Upper"):
            self.assertEqual((opts[key]["switch_prefix"], opts[key]["switch_size"]), ("SW-", 12), key)
            # station and CP names at 14, 10 px apart
            self.assertEqual((opts[key]["station_size"], opts[key]["station_gap"]), (14, 10), key)
        self.assertEqual((opts["Staging"]["names_last"], opts["Staging"]["block_contents_size"]), (False, 11))
        for key in ("Main", "Upper"):
            self.assertEqual((opts[key]["names_last"], opts[key]["block_contents_size"]), (True, 11), key)
        self.assertEqual((opts["Main"]["numbers_below"], opts["Upper"]["numbers_below"]), (["101"], []))
        self.assertEqual((opts["Main"]["hidden_names"], opts["Upper"]["hidden_names"]), (["101-103"], []))
        # every part's icon is optional on every level: the level's parts in devices.csv
        self.assertIn("Track 227-231", opts["Upper"]["optional_block_contents"])
        self.assertIn("Track 115-117", opts["Main"]["optional_block_contents"])
        self.assertIn("Track 11-13", opts["Staging"]["optional_block_contents"])


class LoopAndCrossover(unittest.TestCase):
    """The 107 Loop as two blocks, double crossover 225 as four and each main and upper single crossover as two
    (the owner's rule), on appended numbers."""

    def test_appended_blocks_number_after_the_rest_and_shift_nothing(self) -> None:
        crossovers = [f"OS Switch {n}" for n in ("119", "211", "217", "221", "243", "245")]
        before = [
            "OS Switch 107",
            "OS Switch 225",
            "Track 105-109",
            "Track 107 Loop",
            "Track 107-109",
            "Track 227-241",
            "Track 9-9",
            *crossovers,
        ]
        after = (
            [b for b in before if b not in ("Track 107 Loop", "OS Switch 225", "Track 227-241", *crossovers)]
            + [
                "Track 107 Loop 1",
                "Track 107 Loop 2",
                "OS Switch 225a",
                "OS Switch 225b",
                "OS Switch 225c",
                "OS Switch 225d",
                "Track 227-241 1",
                "Track 227-241 2",
            ]
            + [f"{x}{h}" for x in crossovers for h in "ab"]
        )  # split 2026-11-19
        old = B.numbered_blocks(before)
        new = B.numbered_blocks(after)
        renamed = {
            "Track 107 Loop": "Track 107 Loop 1",
            "OS Switch 225": "OS Switch 225a",
            "Track 227-241": "Track 227-241 1",
            **{x: f"{x}a" for x in crossovers},
        }
        self.assertEqual(new[: len(old)], [renamed.get(b, b) for b in old])  # every old number kept
        self.assertEqual(new[len(old) :], list(B.numbering().appended))

    def test_the_numbering_is_read_from_its_csv(self) -> None:
        halves = ("119", "211", "217", "221", "243", "245")  # the single crossovers' halves
        self.assertEqual(
            dict(B.numbering().numbered_as),
            {
                "Track 107 Loop 1": "Track 107 Loop",
                "OS Switch 225a": "OS Switch 225",
                "Track 227-241 1": "Track 227-241",
                **{f"OS Switch {n}a": f"OS Switch {n}" for n in halves},
            },
        )
        self.assertEqual(
            B.numbering().appended,
            (
                "Track 107 Loop 2",
                "OS Switch 225b",
                "OS Switch 225c",
                "OS Switch 225d",
                "Track 227-241 2",
                *(f"OS Switch {n}b" for n in halves),
            ),
        )
        self.assertEqual(B.numbering().retired, ("Track 131-H1", "Track 131-H2"))

    def test_a_bad_numbering_file_stops_with_its_line(self) -> None:
        # a live block by its id (naming-layers step 5), named by the name store; a retired one by its old name
        head = "id,numbered_as,append_order,retired,number,notes\n"
        names = {("2", "block:a"): "A", ("3", "block:b"): "B"}
        cases = {
            "block:a,,,,\n": "line 2 (A): give exactly one of numbered_as, append_order",
            "block:a,B,1,,\n": "line 2 (A): give exactly one of numbered_as, append_order",
            "block:a,B,,Old,\n": "line 2: give a block's id, or a retired block's old name in retired",
            ",,,,\n": "line 2: give a block's id, or a retired block's old name in retired",
            ",,1,Old,\n": "line 2 (Old): a retired block holds its number",
            "block:a,,x,,\n": "append_order 'x' is not a whole number",
            "block:a,,2,,\n": "must count 1, 2, 3",
            "block:a,,1,,\nblock:a,,2,,\n": "line 3: block 'A' is listed twice",
            "block:a,B,,,\nblock:b,,1,,\n": "B is both a block and the name another is numbered as",
            "block:zz,,1,,\n": "line 2: block:zz is no main or upper device of the device master",
        }
        for body, why in cases.items():
            with tempfile.TemporaryDirectory() as tmp:
                path = Path(tmp) / "block_numbering.csv"
                path.write_text(head + body)
                with self.assertRaisesRegex(B.BuildError, re.escape(why), msg=body):
                    B.load_numbering(path, names)
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / "block_numbering.csv"
            path.write_text("block,numbered_as,append_order,retired,notes\nA,B,,,\n")
            with self.assertRaisesRegex(B.BuildError, "expected the columns"):
                B.load_numbering(path, names)

    def test_the_build_stops_on_a_row_for_a_block_that_is_gone(self) -> None:
        have = [
            "OS Switch 107",
            "Track 107 Loop 1",
            "Track 107 Loop 2",
            "OS Switch 225a",
            "OS Switch 225b",
            "OS Switch 225c",
            "OS Switch 225d",
            "Track 227-241 1",
            *B.numbering().retired,
        ]  # no Track 227-241 2
        with self.assertRaisesRegex(B.BuildError, "Track 227-241 2, which the main and upper levels no longer have"):
            B.numbered_blocks(have, require_listed=True)
        self.assertEqual(
            B.numbered_blocks(have)[-4:], ["Track 107 Loop 2", "OS Switch 225b", "OS Switch 225c", "OS Switch 225d"]
        )

    def test_the_loop_is_two_blocks_and_225_a_block_per_corner(self) -> None:
        _sheet, le_mod, _core = B.plugin()
        bands, page = B.schematic()
        names, lengths = B.level_names(bands, le_mod, page=page)
        loop = sorted(b for bl in names["Main"]["blocks"].values() for b in bl if "107 Loop" in b)
        self.assertEqual(loop, ["Track 107 Loop 1", "Track 107 Loop 2"])  # one strand each
        # each half its block_lengths.csv plan length (154.5 in, step 5 part 2: the plan, not the drawing)
        self.assertAlmostEqual(lengths["Track 107 Loop 1"], 154.5 * 25.4)
        self.assertAlmostEqual(lengths["Track 107 Loop 2"], 154.5 * 25.4)
        ((n, corners),) = names["Upper"]["xover_blocks"].items()
        band = next(b for t, b, _ in bands if t.startswith("Upper"))
        to_corner = le_mod.double_corners(band, n)
        by_corner = {to_corner[leg]: block for leg, block in corners.items()}
        self.assertEqual(by_corner, {c: f"OS Switch 225{c.lower()}" for c in "ABCD"})
        # JMRI 5.16: with A and D (or B and C) in one block LayoutBlock.addThroughPath records a through path from
        # one track to the other on that side; every corner its own block stops it
        self.assertEqual(len(set(by_corner.values())), 4)
        self.assertNotIn(n, names["Upper"]["os"])


class LevelMasts(unittest.TestCase):
    """masts.csv's main and upper rows (build_masts.py; jmri/build/schematic/tests/test_masts_file.py holds the file to the
    device map) and how the build takes them."""

    def test_the_rows_the_build_adds(self) -> None:
        rows = B.read_level_masts()
        self.assertEqual(
            (LEVEL_BLOCKS, len(rows), sum(len(r["heads"]) for r in rows)), (126, 68, 76)
        )  # six crossover halves b
        r = next(r for r in rows if r["mast"] == "Mast 108LB")
        self.assertEqual((r["facing"], r["protects"]), ("Track 107 Loop 2", "OS Switch 107"))
        self.assertEqual(
            r["system_name"], "IF$shsm:basic:two-searchlight(IH:HART:C3:108LB_Top)(IH:HART:C3:108LB_Bottom)"
        )
        self.assertEqual(r["device_system_name"], "IF$shsm:basic:two-searchlight(IH3334)(IH3335)")
        self.assertEqual(
            r["heads"], [("IH:HART:C3:108LB_Top", "Head 108LB Top"), ("IH:HART:C3:108LB_Bottom", "Head 108LB Bottom")]
        )
        # the APB intermediates: no switch, one head each, every one on a board of its zone
        inter = {
            x["mast"]: (x["facing"], x["protects"], x["device_system_name"])
            for x in rows
            if not x["switch"] and x["protects"]
        }  # the virtual destination masts protect nothing
        self.assertEqual(
            inter,
            {
                "Mast A83": ("Track 107 Loop 2", "Track 107 Loop 1", "IF$shsm:basic:one-searchlight(IH4336)"),
                "Mast A84": ("Track 107 Loop 1", "Track 107 Loop 2", "IF$shsm:basic:one-searchlight(IH4337)"),
                "Mast B92": ("Track 227-241 2", "Track 227-241 1", "IF$shsm:basic:one-searchlight(IH3136)"),
                "Mast B93": ("Track 227-241 1", "Track 227-241 2", "IF$shsm:basic:one-searchlight(IH3137)"),
            },
        )
        self.assertEqual({x["mast"]: x["leg"] for x in rows if x["leg"]}, {})  # the loop's halves tell them apart

    def test_no_two_masts_share_a_facing_and_protected_block(self) -> None:
        """JMRI keys a mast by its facing and protected blocks: LayoutBlockManager.getFacingBean (5.16) returns
        one mast per pair, and LayoutBlockConnectivityTools.generateBlocksWithBeans lists one per pair, so a second
        mast on the pair is never discovered, gets no Signal Mast Logic and so no aspect (its icon stays JMRI's red
        X: SignalMastIcon.displayState draws nothing for a null aspect). Mast 108LB was that mast before the 107
        Loop was split."""
        pairs = Counter((r["facing"], r["protects"]) for r in B.read_level_masts())
        self.assertEqual([p for p, n in pairs.items() if n > 1], [])

    def test_an_lcos_name_stops_the_build(self) -> None:
        text = B.MASTS.read_text(encoding="utf-8")
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / "masts.csv"
            path.write_text(text.replace("IH:HART:C3:108LA_Top", "IH:HART:C3:108LB_Top"), encoding="utf-8")
            with self.assertRaisesRegex(
                B.BuildError,
                r"^masts\.csv line \d+: mast Mast 108LA: head Head 108LA Top is "
                r"'IH:HART:C3:108LB_Top', neither its internal name",
            ):
                B.read_level_masts(path)  # a virtual name not from its user name: the file's own rule
            path.write_text(text.replace("IH:HART:C3:108LA_Top", "IH4240"), encoding="utf-8")
            with self.assertRaisesRegex(
                B.BuildError,
                r"head Head 108LA Top is the wired LCOS head 'IH4240', but a "
                r"level 2 head is internal",
            ):
                B.read_level_masts(path)  # a field (LCOS) name that is not its planned head: the
            # file's reader refuses it before the coordinator's own test below would
            path.write_text(text.replace("IH:HART:C3:108LA_Top", "IH3332"), encoding="utf-8")
            [m] = [r for r in B.read_level_masts(path) if r["mast"] == "Mast 108LA"]  # its planned head: a swap
            self.assertEqual(m["heads"][0], ("IH3332", "Head 108LA Top"))
        # and the coordinator's own test, which read_level_masts runs as well: no virtual name is an LCOS head
        self.assertEqual(
            B.lcos_named(
                [
                    "IH3332",
                    "IF$shsm:basic:one-low(IH3332)",
                    "IH:HART:C3:108LA",
                    "IF$shsm:basic:one-low(IH:HART:C3:108LA)",
                ]
            ),
            ["IF$shsm:basic:one-low(IH3332)", "IH3332"],
        )
        rows = B.read_level_masts()
        self.assertEqual(B.lcos_named([r["system_name"] for r in rows] + [h for r in rows for h, _u in r["heads"]]), [])
        from hartlib.layout import level_masts

        for bad in ("Mast 108LA", "Head 108LA Middle"):
            with self.subTest(head=bad):
                self.assertIn("is not named Head", level_masts.head_problem("IH:HART:C3:108LA", bad, 2, False))
        self.assertIn(
            "neither its internal name IH:HART:C3:108LA",
            level_masts.head_problem("IH:HART:C3:108LB", "Head 108LA", 2, False),
        )
        self.assertIsNone(level_masts.head_problem("IH:HART:C3:108R_Top", "Head 108R Top", 2, False))
        self.assertIn("until it is a field head", level_masts.head_problem("IH3332", "Head 108LA", 2, False))
        self.assertIsNone(level_masts.head_problem("IH3332", "Head 108LA", 2, True))

    def test_a_mast_no_band_draws_stops(self) -> None:
        rows = [dict(r, facing="Track Nowhere") if r["mast"] == "Mast 110L" else r for r in B.read_level_masts()]
        names = {
            "Staging": {},
            "Main": {"blocks": {"e": ["Track 105-109"]}, "os": {"n": "OS Switch 109"}},
            "Upper": {"blocks": {}, "os": {}},
        }
        with self.assertRaisesRegex(B.BuildError, "Mast 110L \\(Track Nowhere into OS Switch 109\\): drawn on no band"):
            B.level_masts(names, rows, {"Staging"})

    def test_a_level_mast_where_jmri_resolves_it(self) -> None:
        el = ET.fromstring(anchor_panel("M"))
        P = mock.Mock()
        le_mod = mock.Mock(to_xml=lambda *_a: el)
        f, pr = B.slots_module().Index(el).blocks("anchor", "A1", "east")
        m = dict(mast="M", kind="anchor", facing=f, protects=pr)
        B.check_masts(P, {"Main": [m]}, le_mod, {})  # where JMRI resolves it: fine
        with self.assertRaisesRegex(B.BuildError, "M \\(Main\\) at A1 east faces"):
            B.check_masts(P, {"Main": [dict(m, facing="Elsewhere")]}, le_mod, {})
        with self.assertRaisesRegex(B.BuildError, "N \\(Main\\) is not on the panel"):
            B.check_masts(P, {"Main": [m, dict(m, mast="N")]}, le_mod, {})

    def test_audit_masts_on_a_panel_that_draws_the_levels(self) -> None:
        def run(masts, levels):
            root = ET.fromstring(f"<layout-config><signalmasts>{masts}</signalmasts></layout-config>")
            audit = AUDIT.Audit("t", Path("t"))
            AUDIT.audit_masts(root, set(), audit, levels=levels)
            return [e for e in audit.errors if "main and upper" in e]

        self.assertEqual(run("", False), [])  # the hand-drawn panel: none wanted
        missing = run("", True)  # three levels, none present
        self.assertEqual(len(missing), 1)
        self.assertIn("Mast 108LA", missing[0])
        rows = B.read_level_masts()
        every = "".join(
            f"<signalmast><systemName>{r['system_name']}</systemName><userName>{r['mast']}</userName></signalmast>"
            for r in rows
        )
        self.assertEqual(run(every, True), [])
        self.assertIn("missing=['Mast 108LA']", run(every.replace("<userName>Mast 108LA<", "<userName>X<"), True)[0])

    def test_audit_reports_two_markers(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / "tables.xml"
            root = tables.read(paths.TABLES_XML)
            le = tables.layout_editor(root)
            le.append(copy.deepcopy(tables.generated_marker_label()))
            le.append(copy.deepcopy(tables.generated_marker_label()))
            path.write_bytes(ET.tostring(root))
            audit = AUDIT.audit_source("t", path, AUDIT.load_staging_masts())
        self.assertTrue(any("generated-panel markers" in e for e in audit.errors), audit.errors)


if __name__ == "__main__":
    unittest.main()
