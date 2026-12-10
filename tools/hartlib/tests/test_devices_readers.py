"""hartlib.layout.devices: the readers, kinds, the loader and the master file: wiki/decisions/ADR-039-data-masters-in-git.md"""

from __future__ import annotations

import csv
import io
import shutil
import sys
import tempfile
import unittest
from pathlib import Path

sys.path[:0] = [
    str(p / "tools/hartlib/src") for p in Path(__file__).resolve().parents if (p / "tools/hartlib/src").is_dir()
][:1] or sys.exit(f"no tools/hartlib/src above {__file__}")
from hartlib.layout import devices as D  # noqa: E402
from devices_fixtures import OTHER, REAL, blank, mast, setUpModule, tearDownModule, turnout, unplaced  # noqa: E402,F401


class TheReaders(unittest.TestCase):
    """The one way a reader gets device-map rows and a row's comment: from the master (device_map_lines,
    comment_of)."""

    def test_the_lines_give_the_old_forms(self):
        rows = list(D.load())
        for levels in (("1",), ("2", "3")):
            with self.subTest(levels=levels):
                got = D.device_map_lines(levels)
                self.assertTrue(got)
                self.assertTrue(all(set(r) == set(D.DEVICE_COLUMNS) | {"role"} for _n, r in got))
                self.assertEqual({r["level"] for _n, r in got}, set(levels))
                self.assertTrue(all(0 < n <= len(rows) + 1 for n, _r in got))

    def test_a_rows_comment_is_its_jmri_comment_else_its_wiring_with_a_field_turnouts_dcc(self):
        self.assertEqual(D.comment_of(turnout()), "Node: 4 Turnout: 0 | DCC: 100 | OU: 1 Ports: 1,2")
        alias = turnout("DCC Switch 1", role="lcc_alias", system_name="MTT100", jmri_name="MTT100")
        self.assertEqual(D.comment_of(alias), "Node: 4 Turnout: 0 | OU: 1 Ports: 1,2")  # an alias has no DCC group
        self.assertEqual(D.comment_of(mast(jmri_comment="Brick | Switch 1")), "Brick | Switch 1")
        self.assertEqual(D.comment_of(turnout(assignment="virtual")), "Node: 4 Turnout: 0 | OU: 1 Ports: 1,2")

    def test_a_line_is_the_masters_own(self):
        rows = list(D.load())
        for n, r in D.device_map_lines(("2", "3")):
            self.assertEqual((rows[n - 2].level_cell, rows[n - 2].user_name), (r["level"], r["user_name"]))
            self.assertEqual(rows[n - 2].role, r["role"])

    def test_no_panel_status_row_is_in_a_device_map(self):
        roles = {r["role"] for _n, r in D.device_map_lines(("1", "2", "3"))}
        self.assertFalse(roles & set(D.OUT_OF_MAPS))
        self.assertIn("lcc_alias", roles)

    def test_a_master_that_cannot_be_read_stops_with_its_path(self):
        with tempfile.TemporaryDirectory() as d:
            missing = Path(d) / "devices.csv"
            for call in (lambda: D.device_map_lines(("1",), missing), lambda: D.load(missing)):
                with self.assertRaisesRegex(D.DevicesError, "cannot read it"):
                    call()
            missing.write_text("level,layer\n1,mast\n", encoding="utf-8")
            with self.assertRaisesRegex(D.DevicesError, "the header is not the master's columns"):
                D.load(missing)

    def test_the_path_or_the_files_name_the_same_master(self):
        self.assertEqual(D.device_map_lines(("1",), REAL.master), D.device_map_lines(("1",), REAL))


class TheKindFromTheRow(unittest.TestCase):
    """A reader takes a device's kind from its row's layer and role (row_role, is_os, index), never from its name
    (hand-off row 8)."""

    def test_the_role_is_the_rows(self):
        self.assertEqual(D.row_role(turnout()), "turnout")
        self.assertTrue(D.is_os(blank(layer="block", role="xover_corner", user_name="Track Odd")))
        self.assertFalse(D.is_os(blank(layer="block", role="track", user_name="OS Switch 9")))

    def test_a_row_with_no_role_stops_naming_where(self):
        for row in (blank(layer="block", user_name="OS Switch 9"), {"layer": "block", "user_name": "OS Switch 9"}):
            with self.assertRaisesRegex(D.DevicesError, r"devices.csv line 7: block 'OS Switch 9' has no role"):
                D.is_os(row, "devices.csv line 7")

    def test_the_index_finds_a_device_by_layer_and_name(self):
        ix = D.index()
        self.assertIs(ix, D.index())  # built once per file state
        self.assertEqual(ix.role("block", "OS Switch 225b"), "xover_corner")
        self.assertTrue(ix.is_os("OS Switch 101"))
        self.assertFalse(ix.is_os("Track Helix Inner"))  # a row on staging and one on the upper level
        self.assertEqual(len(ix.rows("block", "Track Helix Inner")), 2)
        self.assertIn("Switch 101", ix.names("turnout", roles=("turnout",)))
        self.assertNotIn("DCC Switch 101", ix.names("turnout", roles=("turnout",)))
        self.assertEqual(
            set(ix.names("occupancy", levels=("2",))),
            {r.user_name for r in D.load() if r.layer == "occupancy" and r.level == 2},
        )
        with self.assertRaisesRegex(D.DevicesError, "devices_generated.csv: no block row 'Track Nowhere'"):
            ix.role("block", "Track Nowhere")

    def test_a_device_not_on_the_layout_yet_is_left_out_of_a_role_query(self):
        """A level-less row (added in PanelPro, no role yet) is no layout element: a role query skips it, never stops
        on it; has, is_unplaced and where still see it."""
        from hartlib.layout import jmri_bean
        from hartlib.layout import tables_sections
        import xml.etree.ElementTree as ET

        el = ET.fromstring(
            '<sensor inverted="false"><systemName>M2S9999</systemName><userName>BS Store Added</userName></sensor>'
        )
        row = unplaced("BS Store Added", layer="occupancy", system_name="M2S9999", jmri_name="M2S9999")
        row["jmri_bean"] = jmri_bean.bean_json([(tables_sections.MQTT_SENSORS, el)], row)
        with tempfile.TemporaryDirectory() as d:
            path = Path(d) / "devices.csv"
            path.write_text(D.master_text([r.cells() for r in D.load()] + [row]), encoding="utf-8")
            ix = D.index(path)
            detectors = ix.names("occupancy", roles=set(D.ROLES) - {"spare"})
            self.assertNotIn("BS Store Added", detectors)
            self.assertIn("BS Switch 101", detectors)
            self.assertIn("BS Store Added", ix.names("occupancy"))  # no role asked: every row
            self.assertTrue(ix.has("occupancy", "BS Store Added"))
            self.assertTrue(ix.is_unplaced("occupancy", "BS Store Added"))
            self.assertFalse(ix.is_unplaced("occupancy", "BS Switch 101"))
            self.assertEqual(ix.where(row), "devices.csv: BS Store Added (no level, occupancy)")
            self.assertEqual(ix.where(dict(row, user_name="BS Nowhere")), "devices.csv")
            with self.assertRaisesRegex(D.DevicesError, "has no role"):
                ix.role("occupancy", "BS Store Added")

    def test_rows_that_disagree_on_a_role_stop_naming_their_lines(self):
        with tempfile.TemporaryDirectory() as d:
            path = Path(d) / "devices.csv"
            rows = list(csv.reader(io.StringIO(D.master_text(r.cells() for r in D.load()), newline="")))
            col = rows[0].index
            helix = [
                i
                for i, r in enumerate(rows)
                if r[col("layer")] == "block" and r[col("user_name")] == "Track Helix Inner"
            ]
            rows[helix[1]][col("role")] = "track"
            buf = io.StringIO()
            csv.writer(buf, lineterminator="\n").writerows(rows)
            path.write_text(buf.getvalue(), encoding="utf-8")
            ix = D.index(path)
            with self.assertRaisesRegex(
                D.DevicesError,
                r"Track Helix Inner \(level 1, block\); devices.csv: Track "
                r"Helix Inner \(level 3, block\): block "
                r"'Track Helix Inner' has roles helix, track",
            ):
                ix.role("block", "Track Helix Inner")


class TheLoaderIsStrictAndCurrent(unittest.TestCase):
    """The master is one validated file: a bad row anywhere stops the load and says where; a changed file is read again."""

    def setUp(self):
        self.tmp = Path(tempfile.mkdtemp())
        self.addCleanup(shutil.rmtree, self.tmp)
        self.path = D.one_file_copy(self.tmp / "devices.csv")

    def test_a_bad_row_names_the_file_the_line_and_the_row(self):
        rows = [r.cells() for r in D.load(self.path)]
        rows[4]["description"] = ""
        self.path.write_text(D.master_text(rows), encoding="utf-8")
        with self.assertRaises(D.DevicesError) as cm:
            D.load(self.path)
        self.assertIn(
            f"devices.csv: {rows[4]['user_name']} (level {rows[4]['level']}, {rows[4]['layer']}): description is empty",
            str(cm.exception),
        )

    def test_a_same_size_write_in_the_same_tick_is_read_again(self):
        import os

        before = os.stat(self.path)
        rows = [r.cells() for r in D.load(self.path)]
        old = rows[0]["description"]
        rows[0]["description"] = old[:-1] + ("!" if old[-1] != "!" else "?")  # one character, the same length
        self.path.write_text(D.master_text(rows), encoding="utf-8")
        os.utime(self.path, ns=(before.st_atime_ns, before.st_mtime_ns))  # the same mtime too
        after = os.stat(self.path)
        self.assertEqual((after.st_size, after.st_mtime_ns), (before.st_size, before.st_mtime_ns))
        self.assertEqual(D.load(self.path)[0].description, rows[0]["description"])

    def test_a_line_break_in_a_field_is_refused_naming_the_row(self):
        rows = [r.cells() for r in D.load(self.path)]
        rows[2]["notes"] = "two\nlines"
        self.path.write_text(D.master_text(rows), encoding="utf-8")
        with self.assertRaisesRegex(
            D.DevicesError, rf"{rows[2]['user_name']} \(level 1, turnout\): notes hold a line break"
        ):
            D.load(self.path)


class TheMasterFile(unittest.TestCase):
    def read(self, text: str):
        with tempfile.TemporaryDirectory() as d:
            files = D.Files.here().but(master=Path(d) / "devices.csv", field=None)
            files.master.write_text(text, encoding="utf-8")
            return D.load(files)

    def test_a_wrong_header_fails(self):
        with self.assertRaisesRegex(D.DevicesError, "header is not the master's columns"):
            self.read("level,cp\n1,x\n")

    def test_a_short_row_fails_with_its_line(self):
        with self.assertRaisesRegex(D.DevicesError, "line 2: 2 fields"):
            self.read(",".join(D.COLUMNS) + "\n1,x\n")

    def test_a_missing_master_fails(self):
        with self.assertRaisesRegex(D.DevicesError, "cannot read it"):
            D.load(D.Files.here().but(master=Path("/nonexistent/devices.csv")))

    def test_the_writers_are_one_tuple_of_distinct_names(self):
        self.assertEqual(len(set(D.WRITERS)), len(D.WRITERS))
        self.assertEqual(set(D.WRITERS) - {OTHER}, {"build_device_map.py", "panel_items.json"})


if __name__ == "__main__":
    unittest.main()
