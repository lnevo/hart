"""build_device_map.staging_rows from block_layer: rows, wired rows, pins: wiki/pipelines/schematic-panels.md"""

from __future__ import annotations

import os
import re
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
import block_layer as BL  # noqa: E402
import build_device_map as bdm  # noqa: E402
import device_map_as_built as AB  # noqa: E402
import device_map_staging as DMS  # noqa: E402
from hartlib.layout import devices  # noqa: E402
from repo_read_only import RepoReadOnly  # noqa: E402
from block_layer_fixtures import remove, temp_file  # noqa: E402

B, N, P = "node:west-staging-b", "north-staging-a", "node:peninsula-staging-a"


def owned_switch_rows(files=None, path=None):
    """build_device_map.staging_switch_rows as master rows, the owner's values over them as owned_rows puts them."""
    files = files or bdm.device_files()
    field = devices.field_index(files)
    made = bdm.master_rows(bdm.staging_switch_rows(files, path))
    return [bdm.owner_over(r, field.get(devices.key_of(r))) for r in made]


class StagingRows(RepoReadOnly, unittest.TestCase):
    """build_device_map.staging_rows over a copy of the two files: the owner's cells come from devices_field.csv, the
    rest is the builder's, and a block with no field row, or a field row with no block, stops."""

    @classmethod
    def setUpClass(cls):
        super().setUpClass()
        import build_layout_le as bl

        try:
            cls.bands, cls.joined, runs, _corners = bdm.solve()
        except bl.BuildError as exc:
            raise unittest.SkipTest(str(exc))
        cls.runs = staticmethod(runs)

    def pair(self, edit=None) -> devices.Files:
        """A copy of the master's two files in a temporary folder, its field file's rows `edit`ed (the owner's hand:
        written as text, unchecked, as a hand edit would be)."""
        d = Path(tempfile.mkdtemp())
        self.addCleanup(os.rmdir, d)  # runs last: cleanups run in reverse
        files = devices.pair_copy(d)
        for p in (files.master, files.field, files.dictionary):
            self.addCleanup(os.remove, p)  # by full path (rmtree's relative unlinks look like repo writes)
        if edit:
            rows = edit([dict(r) for r in devices.field_rows(files)])
            files.field.write_text(devices.master_text(rows), encoding="utf-8")
        return files

    def rows(self, edit=None, extra_exception="", pins=None, places=None, files=None):
        """staging_rows over a copy of the two files (the field file `edit`ed), of block_overrides.csv (plus
        `extra_exception`) and of wiring.csv (`pins`: a function of its text)."""
        self.files = files or self.pair(edit)
        sources = self.sources(extra_exception, pins, places)
        return bdm.staging_rows(self.bands, self.joined, self.runs, self.files, sources).rows

    def sources(self, extra_exception="", pins=None, places=None, names=None):
        ex = temp_file("block_overrides.csv", BL.overrides_path().read_text(encoding="utf-8") + extra_exception)
        self.addCleanup(remove, ex)
        text = bdm.WIRING.read_text(encoding="utf-8")
        pf = temp_file("wiring.csv", pins(text) if pins else text)
        self.addCleanup(remove, pf)
        return DMS.StagingSources(ex, pf, places, names)

    def general(self, files, **changed):
        """The general path's rows as master_outputs would finish them."""
        made = AB.staging_generated_rows(self.bands, self.joined, self.runs, files, self.sources(**changed))
        rows, generated = bdm.owned_rows([], [*self.main_blocks(), *made], files)
        final = bdm.device_merge.follow_renames(rows, generated)
        return [dict(r) for r in final if r["level"] == "1"]

    @staticmethod
    def main_blocks():
        """The main and upper block rows, which owned_rows numbers."""
        return [
            r for r in devices.generated_rows() if r["layer"] == "block" and r["level"] in bdm.block_numbering.LEVELS
        ]

    def today(self, files, **changed):
        """staging_rows' rows as master_outputs finishes them."""
        sources = self.sources(**changed)
        rows, drawn = bdm.staging_rows(self.bands, self.joined, self.runs, files, sources)
        generated = [dict(r, user_name=drawn.get(r["id"], r["user_name"])) for r in rows]
        return [dict(r) for r in bdm.device_merge.follow_renames(rows, generated)]

    def test_the_general_path_gives_todays_occupancy_and_spare_rows(self):
        def cells(name, **new):
            def edit(rows):
                self.field(rows, name).update(new)
                return rows

            return edit

        def gone(rows):
            return [r for r in rows if r["user_name"] not in ("Track East Lead", "BS East Lead")]

        def bare(rows):
            self.field(rows, "OS Switch 9").update(user_name="OS Engine House West", role="home", cp="st:princess")
            return [r for r in rows if r["id"] != "det:os:9"]

        def to_spare(text):
            return text.replace("det:block:7A-13C,", "det:spare:west-staging-b-1,").replace(
                "det:spare:north-staging-a-2,", "det:block:7A-13C,"
            )

        names = DMS.staging_part_names()
        number = {"block:33A-35A": DMS.Beans("IB:AUTO:0999", "ILB999")}
        part = {"extra_exception": "1,track,33,35,,,os:33,,,\n", "names": names._replace(mine=names.mine | number)}
        for what, edit, changed, spares in (
            ("committed", None, {}, 2),
            ("block on a spare input", None, {"pins": to_spare}, 2),
            ("block that is now a part", gone, part, 3),
            ("renamed detector", cells("BS Barn", user_name="A Barn", notes="east wall", stop="yes"), {}, 2),
            ("detector named as an input", cells("BS Barn", user_name="unused Block 13-1"), {}, 2),
            ("owner's cells equal to the rule's", cells("BS Barn", node="13", jmri_name="M2S1300"), {}, 2),
            ("owner's role and detector", cells("BS Barn", role="spur", detector="planned"), {}, 2),
            ("owner's block cells and no detector row", bare, {}, 2),
        ):
            with self.subTest(what=what):
                files = self.pair(edit)
                got, want = self.general(files, **changed), self.today(files, **changed)
                self.assertEqual(got, want)
                self.assertEqual([r["layer"] for r in got], ["block"] * 59 + ["occupancy"] * 45)
                self.assertEqual(sum(r["role"] == "spare" for r in got), spares)

    def test_the_general_path_gives_todays_block_and_part_rows(self):
        def rename(rows):
            next(r for r in rows if r["id"] == "os:9")["user_name"] = "OS Engine House West"
            return rows

        def swap(text):
            return text.replace("os:9,,,,,,node:west-staging-b,8,", "os:9,,,,,,node:west-staging-b,2,").replace(
                "os:11,,,,,,node:west-staging-b,2,", "os:11,,,,,,node:west-staging-b,8,"
            )

        def unnamed(rows):
            self.field(rows, "Track Barn").update(system_name="", jmri_name="", layout_block="", assignment="")
            return rows

        def gone(rows):
            return [r for r in rows if not (r["level"] == "1" and r["id"].endswith("block:7A-13C"))]

        def owned(**cells):
            def edit(rows):
                self.field(rows, "Track Barn").update(cells)
                return rows

            return edit

        for what, edit, changed in (
            ("comment that reads as wiring", owned(jmri_comment="Node: 4 lead; {occupancy}"), {}),
            ("line block the owner calls an OS block", owned(role="os"), {}),
            ("committed", None, {}),
            ("renamed block", rename, {}),
            ("rewired blocks", None, {"pins": swap}),
            ("block with no bean names", unnamed, {}),
            ("block with no field row", gone, {}),
        ):
            with self.subTest(what=what):
                files = self.pair(edit)
                got, want = self.general(files, **changed), self.today(files, **changed)
                self.assertEqual(got, want)
                self.assertEqual(sum(r["layer"] == "block" for r in got), 59)
        committed = [r.cells() for r in devices.load() if r.level_cell == "1" and r.layer in ("block", "occupancy")]
        key = lambda r: r["id"]  # noqa: E731
        cells = [{c: r[c] for c in devices.FIELD_COLUMNS} for r in sorted(self.general(self.pair()), key=key)]
        self.assertEqual(cells, [{c: r[c] for c in devices.FIELD_COLUMNS} for r in sorted(committed, key=key)])

    def test_the_general_path_makes_the_stops_of_the_block_and_part_rows(self):
        def cells(name, **new):
            def edit(rows):
                self.field(rows, name).update(new)
                return rows

            return edit

        def without(*names):
            return lambda rows: [r for r in rows if r["user_name"] not in names]

        lead = "1,track,33,35,,,os:33,,,\n"
        barn_pin = "1,detector,det:block:7A-13C,,,,,,node:west-staging-b,1,,,wired,\n"
        helix_pin = barn_pin.replace("7A-13C", "37B-helix")
        mast_pin = "1,detector,det:mast:5:B:west,,,,,,node:helix-staging-c,1,,,wired,\n"
        nowhere = bdm.read_places()._replace(tracks={"Track Nowhere": ["Princess"]})
        for edit, changed, msg in (
            (cells("Track Barn", layout_block=""), {}, "it gives jmri_name but not layout_block"),
            (cells("Track Barn", jmri_name=""), {}, "it gives layout_block but not jmri_name"),
            (cells("Track Barn", jmri_comment="Lead"), {}, r"has no \{occupancy\} for its detector's \"occupancy Bl"),
            (cells("Track Barn", id="block:99Z-end"), {}, r"no block for: block Track Barn \(id block:99Z-end\)"),
            (cells("Track Barn", cp="st:princess"), {}, "its cp is the builder's, 'Barn;Engine House', not 'Princess'"),
            (cells("Track Barn", node="4"), {}, "its node is the builder's, '13', not '4'"),
            (cells("OS Switch 9", jmri_comment=""), {"pins": self.unpin("os:9")}, "Track 9-11: its block OS Switch 9 "),
            (None, {"pins": self.unpin("block:7A-13C")}, r"Track Barn: its jmri_comment marks \{occupancy\}, but no"),
            (None, {"pins": lambda t: t + mast_pin}, r"staging has no block Mast 6LB \(mast:5:B:west\)"),
            (None, {"pins": lambda t: t.replace(barn_pin, helix_pin)}, "Track Helix Inner is a helix block"),
            (None, {"places": nowhere}, "Princess lists Nowhere in its tracks, which is no staging block"),
            (None, {"extra_exception": lead}, "has its block row Track East Lead and occupancy row BS East Lead"),
            (
                without("Track East Lead", "BS East Lead"),
                {"extra_exception": lead},
                "block:33A-35A has no number in block_numbering.csv; add its row",
            ),
        ):
            with self.subTest(msg=msg), self.assertRaisesRegex(bdm.MapError, msg):
                self.general(self.pair(edit), **changed)

    def test_the_general_path_makes_the_stops_of_the_occupancy_and_spare_rows(self):
        def cells(name, **new):
            def edit(rows):
                self.field(rows, name).update(new)
                return rows

            return edit

        def add(**new):
            def edit(rows):
                at = next(i for i, r in enumerate(rows) if r["level"] == "1" and r["layer"] == "occupancy")
                row = dict.fromkeys(devices.COLUMNS, "") | {"level": "1", "layer": "occupancy"} | new
                return [*rows[:at], row, *rows[at:]]

            return edit

        no_barn_pin = {"pins": self.unpin("block:7A-13C")}
        spare = r"occupancy unused Block 2-2 is a spare input of wiring\.csv, which makes its row: remove the field row"
        stray = r"staging rows of devices_field\.csv the drawing has no block for: "
        helix = {"id": "det:block:37B-helix", "user_name": "BS Inner"}
        for edit, changed, msg in (
            (None, no_barn_pin, r"Track Barn: its detector BS Barn has no level 1 row in wiring\.csv"),
            (cells("BS Barn", user_name="BS Lead"), no_barn_pin, "Track Barn: its detector BS Lead has no level 1 row"),
            (add(id="spare:M2S201"), {}, spare),
            (add(id="det:none", user_name="unused Block 2-2"), {}, spare),
            (cells("BS Barn", id="det:block:99Z-end"), {}, stray + r"occupancy BS Barn \(id det:block:99Z-end\)$"),
            (add(**helix), {}, stray + r"occupancy BS Inner \(id det:block:37B-helix\)$"),
        ):
            files = self.pair(edit)
            for path in (self.today, self.general):
                with self.subTest(msg=msg, path=path.__name__), self.assertRaisesRegex(bdm.MapError, msg) as cm:
                    path(files, **changed)
                if msg == spare:
                    self.assertNotIn("no block for", str(cm.exception))

    def test_an_owners_wiring_or_place_of_a_detector_stops_as_the_write_does(self):
        for column, cell in (("cp", "st:princess"), ("node", "4"), ("system_name", "M2S498"), ("jmri_name", "M2S498")):

            def edit(rows, column=column, cell=cell):
                self.field(rows, "BS Barn")[column] = cell
                return rows

            files = self.pair(edit)
            with self.subTest(column=column):
                with self.assertRaisesRegex(devices.DevicesError, f"gives .*BS Barn.* {column} .* holds "):
                    devices.unmerge(self.today(files), devices.field_rows(files))
                with self.assertRaisesRegex(
                    bdm.MapError, rf"staging detector BS Barn \(id det:block:7A-13C\): its {column} is the builder's"
                ):
                    self.general(files)

    def test_a_detector_names_its_own_block_when_two_blocks_swap_names(self):
        def edit(rows):
            one, two = self.field(rows, "OS Switch 9"), self.field(rows, "OS Switch 11")
            one["user_name"], two["user_name"] = two["user_name"], one["user_name"]
            return rows

        got = {r["id"]: r for r in self.general(self.pair(edit))}
        self.assertEqual(got["det:os:9"]["blocks"], got["os:9"]["user_name"])
        self.assertEqual(got["det:os:11"]["blocks"], got["os:11"]["user_name"])

    def test_a_line_role_on_an_os_block_stops_on_both_paths(self):
        def edit(rows):
            self.field(rows, "OS Switch 9")["role"] = "track"
            return rows

        files = self.pair(edit)
        with self.assertRaises(KeyError):
            self.today(files)
        with self.assertRaisesRegex(
            bdm.MapError, r"OS Switch 9 \(id os:9\): an OS block cannot take the line role 'track'"
        ):
            self.general(files)

    def test_a_number_row_stands_for_a_block_the_owner_calls_virtual(self):
        def edit(rows):
            self.field(rows, "Track Barn")["assignment"] = "virtual"
            return rows

        names = DMS.staging_part_names()
        own = self.field(devices.field_rows(), "Track Barn")
        held = {own["id"]: DMS.Beans(own["jmri_name"], own["layout_block"])}
        sources = self.sources()._replace(part_names=names._replace(mine=names.mine | held))
        AB.staging_generated_rows(self.bands, self.joined, self.runs, self.pair(edit), sources)
        with self.assertRaisesRegex(bdm.MapError, "numbers block:7A-13C, which is no staging block"):
            AB.staging_generated_rows(self.bands, self.joined, self.runs, self.pair(), sources)

    @staticmethod
    def unpin(ident):
        """An edit of wiring.csv that takes out the detector of the block `ident`."""
        return lambda text: re.sub(rf"(?m)^1,detector,det:{re.escape(ident)},.*\n", "", text)

    @staticmethod
    def by(got):
        return {(r["layer"], r["user_name"]): r for r in got}

    @staticmethod
    def field(rows, name):
        return next(r for r in rows if r["level"] == "1" and r["user_name"] == name)

    def test_the_wiring_comes_from_the_pins(self):
        """Track Barn and Track EH-1 swap inputs in wiring.csv: both detectors' node, sensor and wiring, and both
        blocks' node and comment, follow; nothing else changes, and no hand file is edited."""

        def swap(text):
            return text.replace("7A-13C,,,,,,node:west-staging-b,1,", "7A-13C,,,,,,node:west-staging-b,7,").replace(
                "11B-end,,,,,,node:west-staging-b,7,", "11B-end,,,,,,node:west-staging-b,1,"
            )

        got = self.by(self.rows(pins=swap))
        want = self.by(self.rows())
        occ, blk = got[("occupancy", "BS Barn")], got[("block", "Track Barn")]
        self.assertEqual(
            (occ["system_name"], occ["jmri_name"], occ["wiring"]), ("M2S1306", "M2S1306", "Node: 13 Block: 7")
        )
        self.assertEqual(blk["node"], "13")
        self.assertEqual(blk["jmri_comment"], "Lead Switch 7 to Switch 13; occupancy Block 13-7 / M2S1306")
        self.assertEqual(got[("occupancy", "BS EH-1")]["system_name"], "M2S1300")
        changed = {k for k in want if got[k] != want[k]}
        self.assertEqual(
            changed,
            {("occupancy", "BS Barn"), ("block", "Track Barn"), ("occupancy", "BS EH-1"), ("block", "Track EH-1")},
        )
        self.assertEqual(
            self.field(devices.field_rows(self.files), "Track Barn")["jmri_comment"],
            "Lead Switch 7 to Switch 13; {occupancy}",
        )  # the owner's words, as they were

    def test_a_parts_cells_follow_its_rewired_block(self):
        """OS Switch 9 and OS Switch 11 swap inputs in wiring.csv: their parts (Track 9-11 and Track 11-13) take the
        rewired block's detector (the occupancy part of its comment) on the same build."""

        def swap(text):
            return text.replace("os:9,,,,,,node:west-staging-b,8,", "os:9,,,,,,node:west-staging-b,2,").replace(
                "os:11,,,,,,node:west-staging-b,2,", "os:11,,,,,,node:west-staging-b,8,"
            )

        got, want = self.by(self.rows(pins=swap)), self.by(self.rows())
        for part, block in (("Track 9-11", "OS Switch 9"), ("Track 11-13", "OS Switch 11")):
            p, b = got[("block", part)], got[("block", block)]
            self.assertNotEqual(b["jmri_comment"], want[("block", block)]["jmri_comment"])
            self.assertEqual(
                re.search("occupancy .*$", p["jmri_comment"]).group(0),
                re.search("occupancy .*$", b["jmri_comment"]).group(0),
                part,
            )

    def test_a_line_blocks_cp_is_the_rule_not_the_owners(self):
        """A line block's cp (and its sensor's, its block's) lists the stations of the switches at its ends, plus a
        station whose tracks name it: written by the rule on every build, so a cp in its field row stops."""

        def edit(rows):
            for r in rows:
                if r["level"] == "1" and r["user_name"] in ("Track Barn", "BS Barn"):
                    r["cp"] = "st:princess"
            return rows

        with self.assertRaisesRegex(
            bdm.MapError,
            r"block Track Barn \(id block:7A-13C\): its cp is the builder's, 'Barn;Engine House', not 'Princess'",
        ):
            self.general(self.pair(edit))
        by = self.by(self.general(self.pair()))
        self.assertEqual(
            (by[("block", "Track Barn")]["cp"], by[("occupancy", "BS Barn")]["cp"]),
            ("Barn;Engine House", "Barn;Engine House"),
        )
        self.assertEqual(by[("block", "Track 9-11")]["cp"], "Barn;Engine House")  # a part: its own ends
        self.assertEqual(by[("block", "Track East Ext")]["cp"], "Brick Plane;Barn")
        self.assertEqual(by[("block", "Track W-1")]["cp"], "Brick Plane;West Yard")
        self.assertEqual(by[("block", "OS Switch 1")]["cp"], "Brick Plane")  # an OS block keeps the owner's

    def test_a_station_that_lists_a_track_adds_itself(self):
        places = bdm.read_places()
        more = places._replace(tracks={**places.tracks, "Track Barn": ["Princess"]})
        self.assertEqual(self.by(self.rows(places=more))[("block", "Track Barn")]["cp"], "Barn;Engine House;Princess")
        with self.assertRaisesRegex(bdm.MapError, "Princess lists Nowhere in its tracks, which is no staging block"):
            self.rows(places=places._replace(tracks={"Track Nowhere": ["Princess"]}))

    def test_wiring_cells_in_the_field_file_that_are_not_the_pins_stop(self):
        stale = {"BS Barn": dict(node="4", system_name="M2S498", jmri_name="M2S498"), "Track Barn": dict(node="4")}

        def edit(rows):
            for r in rows:
                if r["level"] == "1" and r["user_name"] in stale:
                    r.update(stale[r["user_name"]])
            return rows

        with self.assertRaises(bdm.MapError) as cm:
            self.general(self.pair(edit))
        for name, cells in stale.items():
            for column, cell in cells.items():
                msg = rf"{name} \(id \S+\): its {column} is the builder's, '[^']*', not '{cell}'"
                self.assertRegex(str(cm.exception), msg)

    def test_pins_that_do_not_fit_stop(self):
        for pins, msg in (
            (
                lambda t: t.replace("1,detector,det:block:7A-13C,,,,,,node:west-staging-b,1,,,wired,\n", ""),
                "staging block Track Barn: its detector BS Barn has no level 1 row",
            ),
            # wiring.csv keys a pin by its block's id: an id staging draws no block for, and one the master lacks
            (
                lambda t: t + "1,detector,det:mast:5:B:west,,,,,,node:helix-staging-c,1,,,wired,\n",
                r"staging has no block Mast 6LB \(mast:5:B:west\)",
            ),
            (
                lambda t: t + "1,detector,det:block:99Z-end,,,,,,node:helix-staging-c,1,,,wired,\n",
                "block:99Z-end is no level 1 device of the device master",
            ),
            (
                lambda t: t.replace(
                    "1,detector,det:block:7A-13C,,,,,,node:west-staging-b,1,,,wired,",
                    "1,detector,det:block:37B-helix,,,,,,node:west-staging-b,1,,,wired,",
                ),
                "Track Helix Inner is a helix block",
            ),
            (
                lambda t: t.replace(
                    "2,detector,det:block:131AA-helix,,,,,,node:helix-upper-b,2,,,planned,",
                    "2,detector,det:block:131AA-helix,,,,,,node:helix-upper-b,x,,,planned,",
                ),
                "index and ports are numbers",
            ),
        ):
            with self.subTest(msg=msg), self.assertRaisesRegex(bdm.MapError, msg):
                self.rows(pins=pins)

    def test_a_block_swapped_onto_a_spare_input_moves_the_spare(self):
        """Track Barn moves to the spare input 2-2 in wiring.csv alone: BS Barn follows, 13-1 becomes a new
        spare row and the old spare row of 2-2 goes: a spare is wiring.csv's alone, so nothing stops."""
        got = self.rows(
            pins=lambda t: t.replace("det:block:7A-13C,", "det:spare:west-staging-b-1,").replace(
                "det:spare:north-staging-a-2,", "det:block:7A-13C,"
            )
        )
        by = self.by(got)
        self.assertEqual(by[("occupancy", "BS Barn")]["system_name"], "M2S201")
        spare = by[("occupancy", "unused Block 13-1")]
        self.assertEqual(
            (spare["role"], spare["system_name"], spare["wiring"], spare["cp"]),
            ("spare", "M2S1300", "Node: 13 Block: 1", ""),
        )
        self.assertNotIn(("occupancy", "unused Block 2-2"), by)

    def test_a_block_that_becomes_a_part_stops_until_its_field_rows_go(self):
        """East Lead given to OS Switch 33: its field rows (the owner's names and comment) would be lost, so the build
        stops and names them. Once the owner removes them, its block row is a part, its detector's input a spare, and
        the part, a JMRI block of its own, takes its OS block's control point and detector; the next build over that
        output gives the same rows."""
        extra = "1,track,33,35,,,os:33,,,\n"
        with self.assertRaisesRegex(
            bdm.MapError,
            r"staging block Track East Lead is now part of OS Switch 33 .* still "
            r"has its block row Track East Lead and occupancy row BS East Lead: "
            r"remove them",
        ):
            self.rows(extra_exception=extra)
        gone = ("Track East Lead", "BS East Lead")
        files = self.pair(lambda rows: [r for r in rows if r["user_name"] not in gone])
        got = self.rows(extra_exception=extra, files=files)
        by = self.by(got)
        part = by[("block", "Track East Lead")]
        self.assertEqual((part["role"], part["part_of"], part["assignment"]), ("part", "OS Switch 33", "virtual"))
        self.assertEqual(part["cp"], "East End;Princess")  # its ends, Switches 33 and 35
        # a JMRI block of its own under new names, the next free number: not the old block's
        self.assertRegex(part["jmri_name"] + " " + part["layout_block"], r"^IB:AUTO:00(\d\d) ILB\1$")
        self.assertNotIn(("occupancy", "BS East Lead"), by)
        spare = by[("occupancy", "unused Block 1-7")]
        self.assertEqual(
            (spare["role"], spare["assignment"], spare["system_name"], spare["blocks"]),
            ("spare", "spare", "M2S106", ""),
        )
        # the master takes it and reads it back as written, and the next build over it gives the same rows
        wired = owned_switch_rows(files)
        # staging's masts and heads are the builder's too: kept as they are here
        field = devices.field_index(files)  # the owner's cells over them (the merged view is broken here)
        masts = [
            {**r, **{c: v for c, v in field.get(devices.key_of(r), {}).items() if c in devices.FIELD_COLUMNS and v}}
            for r in devices.generated_rows(files)
            if r["level"] == "1" and r["layer"] in ("mast", "head") and r["written_by"] == "build_device_map.py"
        ]
        out = devices.outputs_after(
            "build_device_map.py", [], files, master_rows=got + wired + masts, warn=lambda line: None
        )  # main and upper's rows are left out: gone
        self.assertIn("unused Block 1-7", out[files.master])
        devices.write_all(files, out)
        self.assertEqual(self.rows(extra_exception=extra, files=files), got)

    def test_a_block_comment_with_no_occupancy_mark_stops(self):
        def edit(rows):
            self.field(rows, "Track Barn")["jmri_comment"] = "Lead Switch 7 to Switch 13; stop"
            return rows

        with self.assertRaisesRegex(
            bdm.MapError,
            r"Track Barn: its jmri_comment .* has no \{occupancy\} for its "
            r"detector's \"occupancy Block 13-1",
        ):
            self.rows(edit)

    def test_an_owner_rename_is_kept_by_the_rows_id(self):
        """The field file is keyed by id, so a user name the owner changes there renames the
        block (OS Switch 9, id os:9); its part (Track 9-11) and its detector's blocks cell follow, and its beans and
        wiring stay."""

        def edit(rows):
            next(r for r in rows if r["id"] == "os:9")["user_name"] = "OS Engine House West"
            return rows

        got, want = self.by(self.rows(edit)), self.by(self.rows())
        new, old = got[("block", "OS Engine House West")], want[("block", "OS Switch 9")]
        self.assertEqual(
            {c: new[c] for c in new if new[c] != old[c]},
            {
                "user_name": "OS Engine House West",
                "description": "Block OS Engine House West: the track through the points of its switch.",
            },
        )
        self.assertNotIn(("block", "OS Switch 9"), got)
        self.assertEqual(got[("block", "Track 9-11")]["part_of"], "OS Engine House West")
        self.assertEqual(got[("occupancy", "BS Switch 9")]["blocks"], "OS Engine House West")

    def test_a_field_row_whose_id_is_gone_stops_naming_the_row(self):
        """Decision 3: a field row whose id the plan no longer gives names no row; the build stops and lists it
        (the drawn block with no field row of its id is generated)."""

        def edit(rows):
            next(r for r in rows if r["id"] == "os:9")["id"] = "os:99"
            return rows

        with self.assertRaises(bdm.MapError) as cm:
            self.rows(edit)
        self.assertEqual(
            str(cm.exception),
            f"staging rows of {devices.FIELD_FILE} the drawing has no block for: block OS Switch 9 (id os:99)",
        )

    def test_a_block_with_no_field_rows_is_generated(self):
        """Track Barn's block and detector rows taken out of the field file are generated, as
        main and upper's are, instead of stopping; only the owner's cells they had change."""
        drop = lambda rows: [r for r in rows if not (r["level"] == "1" and r["id"].endswith("block:7A-13C"))]  # noqa
        got, want = self.by(self.rows(drop)), self.by(self.rows())
        new, old = got[("block", "Track Barn")], want[("block", "Track Barn")]
        # its layout block may come back as it was: the next free number can be the one the owner's row held
        self.assertEqual(
            {c for c in new if new[c] != old[c]} - {"layout_block"},
            {"assignment", "system_name", "jmri_name", "jmri_comment", "cats_discipline"},
        )
        self.assertEqual(
            (new["assignment"], new["system_name"], new["jmri_comment"]),
            ("virtual", "", "Track Barn; occupancy Block 13-1 / M2S1300"),
        )
        self.assertRegex(new["jmri_name"] + " " + new["layout_block"], r"^IB:AUTO:00(\d\d) ILB\1$")
        self.assertEqual(got[("occupancy", "BS Barn")], want[("occupancy", "BS Barn")])

    def test_a_block_whose_field_row_gives_no_bean_names_is_numbered(self):
        """A field row with the owner's name and words but no bean names (jmri_name,
        layout_block) gets the builder's numbers; a row with one of the two stops."""

        def edit(rows):
            r = self.field(rows, "Track Barn")
            r.update(user_name="Track Barn Lead", system_name="", jmri_name="", layout_block="", assignment="")
            return rows

        files = self.pair(edit)
        got = self.by(self.rows(files=files))[("block", "Track Barn Lead")]
        self.assertEqual(got["assignment"], "virtual")
        self.assertRegex(got["jmri_name"] + " " + got["layout_block"], r"^IB:AUTO:00(\d\d) ILB\1$")
        self.assertTrue(got["jmri_comment"].startswith("Lead Switch 7 to Switch 13; occupancy Block 13-1"))

        def half(rows):
            self.field(rows, "Track Barn")["layout_block"] = ""
            return rows

        with self.assertRaisesRegex(
            bdm.MapError,
            r"Track Barn \(id block:7A-13C\): it gives jmri_name but not "
            "layout_block",
        ):
            self.rows(half)

    def test_a_field_row_the_drawing_has_no_block_for_stops(self):
        def add(rows):
            extra = dict(
                self.field(rows, "Track Barn"),
                user_name="Track Nowhere",
                system_name="IB:AUTO:9999",
                jmri_name="IB:AUTO:9999",
                layout_block="ILB999",
                id="test:nowhere",
            )
            at = next(i for i, r in enumerate(rows) if r["level"] == "1" and r["layer"] == "block")
            return rows[:at] + [extra] + rows[at:]

        with self.assertRaisesRegex(bdm.MapError, "the drawing has no block for: block Track Nowhere"):
            self.rows(add)

    def test_a_spare_in_the_field_file_stops(self):
        """A spare detector is wiring.csv's: a field row for one is refused, naming it."""

        def add(rows):
            occ = next(i for i, r in enumerate(rows) if r["level"] == "1" and r["layer"] == "occupancy")
            spare = dict.fromkeys(devices.COLUMNS, "")
            spare.update(
                level="1",
                layer="occupancy",
                user_name="unused Block 2-2",
                role="spare",
                assignment="spare",
                id="spare:M2S201",
            )
            return rows[:occ] + [spare] + rows[occ:]

        with self.assertRaisesRegex(
            bdm.MapError, "occupancy unused Block 2-2 is a spare input .* remove the field row"
        ):
            self.rows(add)

    def test_a_spare_in_the_field_file_with_no_name_is_found_by_its_id(self):
        """A field row's user name may be empty (the generated one stands), so a spare's
        field row is found by its id too: one error for it, not a second "no block for" one."""

        def add(rows):
            occ = next(i for i, r in enumerate(rows) if r["level"] == "1" and r["layer"] == "occupancy")
            spare = dict.fromkeys(devices.COLUMNS, "")
            spare.update(level="1", layer="occupancy", role="spare", assignment="spare", id="spare:M2S201")
            return rows[:occ] + [spare] + rows[occ:]

        with self.assertRaises(bdm.MapError) as cm:
            self.rows(add)
        self.assertIn("occupancy unused Block 2-2 is a spare input", str(cm.exception))
        self.assertNotIn("the drawing has no block for", str(cm.exception))


class StagingWiredRows(RepoReadOnly, unittest.TestCase):
    """build_device_map.staging_switch_rows: staging's turnout, LCC alias and feedback rows take their wiring cells
    from wiring.csv."""

    def rows(self, edit=None):
        text = bdm.WIRING.read_text(encoding="utf-8")
        p = temp_file("wiring.csv", edit(text) if edit else text)
        self.addCleanup(remove, p)
        return owned_switch_rows(path=p)

    def test_the_wiring_comes_from_wiring_csv(self):
        """Switches 1 and 3 swap their LCOS numbers and ports: both turnouts and their aliases follow; the alias keeps
        its MTT name and Switch 23 keeps the JMRI name the panel binds ("Switch 23")."""

        def swap(t):
            return (
                t.replace(f'switch:1,,,,,,{P},0,OU1,"1,2"', f"switch:1,,,,,,{P},9,OU1,X")
                .replace(f'switch:3,,,,,,{P},1,OU1,"3,4"', f'switch:3,,,,,,{P},0,OU1,"1,2"')
                .replace(f"switch:1,,,,,,{P},9,OU1,X", f'switch:1,,,,,,{P},1,OU1,"3,4"')
            )

        by = {r["user_name"]: r for r in self.rows(swap)}
        self.assertEqual(
            (by["Switch 1"]["system_name"], by["Switch 1"]["jmri_name"], by["Switch 1"]["wiring"]),
            ("M2T409", "M2T409", "Node: 4 Turnout: 1 | OU: 1 Ports: 3,4"),
        )
        self.assertEqual(
            (by["DCC Switch 1"]["system_name"], by["DCC Switch 1"]["wiring"]),
            ("MTT100", "Node: 4 Turnout: 1 | OU: 1 Ports: 3,4"),
        )
        self.assertEqual(by["Switch 3"]["system_name"], "M2T408")
        self.assertEqual(by["Switch 23"]["jmri_name"], "Switch 23")
        self.assertEqual(by["DCC Switch 1"]["dcc"], "100")  # the alias keeps its address
        self.assertEqual(by["DCC Switch 1"]["notes"], "LCC alias of Switch 1 (M2T409)")  # and names its turnout's
        self.assertEqual(by["DCC Switch 3"]["notes"], "LCC alias of Switch 3 (M2T408)")

    def test_the_description_names_the_new_node(self):
        got = {
            r["user_name"]: r
            for r in self.rows(
                lambda t: t.replace(f'switch:13,,,,,,{P},3,OU1,"7,8"', f'switch:13,,,,,,{B},5,OU3,"1,2"')
            )
        }
        self.assertEqual(got["Switch 13"]["system_name"], "M2T1313")
        self.assertIn("LCOS node 13", got["Switch 13"]["description"])

    def test_a_turnout_renamed_by_the_owner_keeps_its_wiring(self):
        """A staging turnout renamed in its field row (id switch:1) keeps its wiring.csv row,
        which knows it by its id."""
        d = Path(tempfile.mkdtemp())
        self.addCleanup(os.rmdir, d)
        files = devices.pair_copy(d)
        for p in (files.master, files.field, files.dictionary):
            self.addCleanup(os.remove, p)
        rows = [dict(r) for r in devices.field_rows(files)]
        next(r for r in rows if r["id"] == "switch:1")["user_name"] = "Switch Brick West"
        files.field.write_text(devices.master_text(rows), encoding="utf-8")
        got = {r["id"]: r for r in owned_switch_rows(files)}
        want = {r["id"]: r for r in self.rows()}
        self.assertEqual(got["switch:1"]["user_name"], "Switch Brick West")
        self.assertEqual(
            {c for c in got["switch:1"] if got["switch:1"][c] != want["switch:1"][c]}, {"user_name", "description"}
        )

    def field_copy(self, edit) -> devices.Files:
        """A copy of the master's two files with its field rows `edit`ed ({id: {column: value}})."""
        d = Path(tempfile.mkdtemp())
        self.addCleanup(os.rmdir, d)
        files = devices.pair_copy(d)
        for p in (files.master, files.field, files.dictionary):
            self.addCleanup(os.remove, p)
        rows = [dict(r) for r in devices.field_rows(files)]
        for r in rows:
            r.update(edit.get(r["id"], {}))
        files.field.write_text(devices.master_text(rows), encoding="utf-8")
        return files

    def write(self, files):
        """The device master's texts with the switch rows of `files` in place of the committed ones."""
        kept = [
            r
            for r in (row.cells() for row in devices.load(bdm.device_files()))
            if r["written_by"] == bdm.WRITER and not (r["level"] == "1" and r["layer"] in ("turnout", "fb"))
        ]
        rows = kept + owned_switch_rows(files)
        return devices.outputs_after(bdm.WRITER, [], files, master_rows=rows, warn=lambda line: None)

    def test_an_alias_note_names_its_turnout_as_readers_see_it(self):
        """The alias's note follows its turnout's owner name, by the switch number."""
        got = {r["id"]: r for r in owned_switch_rows(self.field_copy({"switch:1": {"user_name": "Switch Brick"}}))}
        self.assertEqual(got["dcc:1"]["notes"], "LCC alias of Switch Brick (M2T408)")

    def test_a_turnout_bound_by_its_name_is_renamed_with_its_binding(self):
        """Switch 23's panels bind it by its user name (its field
        jmri_name), so a rename of the user name alone stops, naming both cells; both together pass."""
        with self.assertRaisesRegex(
            devices.DevicesError,
            r"Switch East \(level 1, turnout\): field, but system_name 'M2T\d+' is not jmri_name 'Switch 23'",
        ):
            self.write(self.field_copy({"switch:23": {"user_name": "Switch East"}}))
        files = self.field_copy({"switch:23": {"user_name": "Switch East", "jmri_name": "Switch East"}})
        self.write(files)
        got = {r["id"]: r for r in owned_switch_rows(files)}
        self.assertEqual((got["switch:23"]["user_name"], got["switch:23"]["jmri_name"]), ("Switch East", "Switch East"))

    def test_a_feedback_bound_by_its_old_name_stops(self):
        """The binding check holds a feedback row too, after the owner's values go over it."""
        with self.assertRaisesRegex(
            devices.DevicesError,
            r"FB Switch 1 N \(level 1, fb\): field, but system_name 'M2S\d+' is not jmri_name 'FB Old'",
        ):
            self.write(self.field_copy({"fb:1:N": {"jmri_name": "FB Old"}}))

    def test_an_alias_with_no_dcc_address_stops(self):
        """An alias field row whose switch has no DCC address anywhere stops (it would be a
        broken alias, system name MTT)."""
        with self.assertRaisesRegex(
            devices.DevicesError, r"id 'dcc:1' \(DCC Switch 1 \(level 1, turnout\)\) is gone from the plan"
        ):
            self.write(
                self.field_copy({"dcc:1": {"dcc": "", "system_name": "", "jmri_name": ""}, "switch:1": {"dcc": ""}})
            )

    def test_rows_that_do_not_match_stop(self):
        for edit, msg in (
            (
                lambda t: t.replace('1,turnout,switch:1,,,,,,node:peninsula-staging-a,0,OU1,"1,2",wired,\n', ""),
                "Switch 1: no row in wiring.csv, and its level's nodes are as built",
            ),
            # wiring.csv keys a turnout by its id: one the device master lacks is refused as it is read
            (
                lambda t: t + '1,turnout,switch:999,,,,,,node:helix-staging-c,0,OU1,"1,2",wired,\n',
                "switch:999 is no level 1 device of the device master",
            ),
            (
                lambda t: t.replace(f"switch:13,,,,,,{P},3,", "switch:13,,,,,,node:helix-upper-b,3,"),
                "Switch 13 is on node 31, which lcos_nodes.csv does not list for staging",
            ),
        ):
            with self.subTest(msg=msg), self.assertRaisesRegex(bdm.MapError, msg):
                self.rows(edit)


class StagingPins(unittest.TestCase):
    """read_staging_pins: staging's detectors as wired, the level 1 rows of wiring.csv."""

    HEAD = ",".join(bdm.wiring.COLUMNS) + "\n"

    def read(self, text):
        p = temp_file("wiring.csv", self.HEAD + text)
        self.addCleanup(remove, p)
        return bdm.read_staging_pins(p, {1, 2, 13})

    def test_read(self):
        got = self.read(
            f"1,detector,det:block:7A-13C,,,,,,{B},1,,,wired,\n1,detector,det:spare:{N}-2,,,,,,node:{N},2,,,wired,spare\n"
            "3,detector,det:block:131BB-helix,,,,,,node:helix-upper-b,1,,,planned,\n"
        )
        self.assertEqual(
            [(p.block, p.id, p.sensor, p.wiring, p.input) for p in got],
            [
                ("Track Barn", "block:7A-13C", "M2S1300", "Node: 13 Block: 1", "Block 13-1"),
                ("", "", "M2S201", "Node: 2 Block: 2", "Block 2-2"),
            ],
        )
        self.assertEqual(len(bdm.read_staging_pins()), 45)  # the committed file: 43 and 2 spares

    def test_bad_rows_stop(self):
        barn, eh1 = "1,detector,det:block:7A-13C,", "1,detector,det:block:11B-end,"
        b1 = f",,,,,{B},1,,,wired,\n"
        for text, msg in (
            (barn + f",7,13,,,{B},1,,,wired,\n", "named by its block's id alone"),
            (barn + ",,,,,node:helix-upper-b,1,,,wired,\n", "node 31 is no staging node"),
            (barn + f",,,,,{B},9,,,wired,\n", "a detector's index is 1 to 8, not 9"),
            (barn + f",,,,,{B},x,,,wired,\n", "index and ports are numbers"),
            (barn + b1 + eh1 + b1, "node 13 Block 1 is line 2's as well"),
            (barn + b1 + barn + f",,,,,{B},2,,,wired,\n", "det:block:7A-13C is line 2's as well"),
            ("1,detector,det:block:7A-13C,Track Barn" + b1, "a detector is named by its id, not device"),
            ("1,detector,block:7A-13C," + b1, "a detector's id starts det:"),
        ):
            with self.subTest(msg=msg), self.assertRaisesRegex(bdm.MapError, msg):
                self.read(text)

    def test_the_main_and_upper_reader_leaves_staging_rows_alone(self):
        self.assertNotIn("Track Barn", bdm.read_pins())


if __name__ == "__main__":
    unittest.main()
