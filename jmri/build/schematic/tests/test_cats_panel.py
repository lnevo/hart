"""The CATS desk modules' refusals and what the committed desk does not show: a system name that is not one, an owner's name
reaching a loop half, the errors main() turns into exits, and the label boxes. That the desks and their bindings are what
the builders give is build_cats_panel.py --check's. They go through build_cats_panel (the names it exports)."""

import io
import sys
import unittest
from pathlib import Path

sys.path[:0] = [
    str(p / "tools/hartlib/src") for p in Path(__file__).resolve().parents if (p / "tools/hartlib/src").is_dir()
][:1] or sys.exit(f"no tools/hartlib/src above {__file__}")
import hartlib.root  # noqa: E402

hartlib.root.use("jmri/build/schematic")
import build_cats_panel as B  # noqa: E402
from hartlib.layout import devices  # noqa: E402


class SystemNames(unittest.TestCase):
    def test_a_name_that_is_no_system_name_is_refused(self):
        self.assertEqual(("MT", "T100"), B.split_system_name("MTT100"))
        with self.assertRaisesRegex(B.CatsPanelError, "not a JMRI system name"):
            B.split_system_name("Switch 107")


class LoopHalvesByID(unittest.TestCase):
    """Naming-layers step 13: the desk takes a main level block's name by ID through the one reader
    (hartlib.layout.drawing_keys over the master its Facts.device was read from), so an owner's name in the field file
    reaches it; a master whose keys do not read stops naming the file."""

    def test_an_owners_name_reaches_the_desk(self):
        import csv
        import shutil
        import tempfile
        from types import SimpleNamespace
        from hartlib.layout import devices

        with tempfile.TemporaryDirectory() as tmp:
            data = Path(tmp)
            here = devices.Files.here()
            for src in (here.master, here.dictionary, here.field):
                shutil.copy(src, data / src.name)
            field = devices.field_path(data)
            rows = list(csv.DictReader(io.StringIO(field.read_text(encoding="utf-8"))))
            row = dict.fromkeys(rows[0], "")
            row.update(level="2", layer="block", id="block:103B-end", user_name="Track Coal Spur")
            at = next((i for i, r in enumerate(rows) if r["level"] == "2"), len(rows))
            field.write_text(devices.master_text([*rows[:at], row, *rows[at:]]), encoding="utf-8")
            device = SimpleNamespace(path=devices.master_path(data))
            import cats_panel_naming as cp

            self.assertIn("Track Coal Spur", cp.block_names(device).values())
            self.assertNotIn("Track 103 Spur", cp.block_names(device).values())
            self.assertIn("Track 103 Spur", cp.block_names(None).values())
            self.assertEqual(cp.part_blocks(device), cp.part_blocks())
            self.assertEqual(cp.part_blocks(B.DeviceMap()), {})  # a map made in memory holds no part
            with self.assertRaisesRegex(B.CatsPanelError, "made in memory"):
                cp.drawn_keys(B.DeviceMap())
            # read once per state of the master's files: the desk build asks for every block
            from unittest import mock

            fresh = SimpleNamespace(path=devices.master_path(data))
            cp._DRAWN_KEYS.clear()
            with mock.patch.object(cp.drawing_keys, "read", wraps=cp.drawing_keys.read) as read:
                self.assertIs(cp.drawn_keys(fresh), cp.drawn_keys(fresh))
                cp.block_names(fresh)
            self.assertEqual(read.call_count, 1)
        from unittest import mock

        bad = cp.drawing_keys.DrawingKeyError("Track 107 Loop 2 (level 2, block) has no trial_name")
        with (
            mock.patch.object(cp.drawing_keys, "read", side_effect=bad),
            self.assertRaisesRegex(B.CatsPanelError, r"devices_generated\.csv: Track 107 Loop 2 .* has no trial_name"),
        ):
            B.name_loop_halves([])


class TestDeskErrors(unittest.TestCase):
    """The desk modules raise CatsPanelError; only build_cats_panel.main turns it into an exit."""

    def test_main_exits_with_the_error_message(self):
        import contextlib
        import io
        from unittest import mock

        bad = B.CatsPanelError("switch 107 is drawn twice on main and upper")
        for argv in (["--check"], []):
            err = io.StringIO()
            with (
                mock.patch.object(B.pd, "plugin", return_value=Path("plugin")),
                mock.patch.object(B.paths, "exit_if_overridden"),
                mock.patch.object(B, "generate", side_effect=bad),
                contextlib.redirect_stderr(err),
            ):
                self.assertEqual(B.main(argv), 1, argv)
            self.assertEqual(err.getvalue(), "switch 107 is drawn twice on main and upper\n")

    def test_a_missing_plugin_stops_a_build_and_skips_a_check(self):
        import contextlib
        import io
        from unittest import mock

        gone = B.pd.PluginMissing("schematic-maps plugin not found")
        for argv, env, status in ((["--check"], {}, 0), (["--check"], {"SCHEMATIC_REQUIRED": "1"}, 1), ([], {}, 1)):
            out, err = io.StringIO(), io.StringIO()
            with (
                mock.patch.object(B.pd, "plugin", side_effect=gone),
                mock.patch.object(B.paths, "exit_if_overridden"),
                mock.patch.dict(B.os.environ, env),
                mock.patch.object(B, "generate") as generate,
                contextlib.redirect_stdout(out),
                contextlib.redirect_stderr(err),
            ):
                if "SCHEMATIC_REQUIRED" not in env:
                    B.os.environ.pop("SCHEMATIC_REQUIRED", None)
                self.assertEqual(B.main(argv), status, (argv, env))
            generate.assert_not_called()
            if argv:
                self.assertIn("SKIPPED CATS panel check: schematic-maps plugin not found", out.getvalue())
            else:
                self.assertEqual(err.getvalue(), "schematic-maps plugin not found\n")

    def test_compare_writes_only_without_check(self):
        import contextlib
        import io
        import tempfile
        from unittest import mock

        with tempfile.TemporaryDirectory() as tmp:
            live, fresh = Path(tmp) / "live.xml", Path(tmp) / "fresh.xml"
            live.write_text("old\n", encoding="utf-8")
            fresh.write_text("new\n", encoding="utf-8")
            with mock.patch.object(B.pd, "REPO", Path(tmp)), contextlib.redirect_stdout(io.StringIO()) as out:
                self.assertEqual(B.compare({live: fresh}, check=True), 1)
                self.assertEqual(live.read_text(encoding="utf-8"), "old\n")
                self.assertIn("live.xml is stale", out.getvalue())
                self.assertEqual(B.compare({live: fresh}, check=False), 0)
                self.assertEqual(live.read_text(encoding="utf-8"), "new\n")
                self.assertEqual(B.compare({live: fresh}, check=True), 0)
                self.assertIn("live.xml is current", out.getvalue())

    def test_the_cause_is_kept(self):
        with self.assertRaises(B.CatsPanelError) as caught:
            sys.modules["cats_panel"].turnout_routes("M2T", "1", "Switch 1", "A", "B")
        self.assertIsNone(caught.exception.__cause__)  # a check of its own, no cause to keep
        from hartlib.core.errors import HartlibError

        self.assertIsInstance(caught.exception, HartlibError)

    def test_a_rewritten_master_is_read_again(self):
        import tempfile

        import cats_panel_naming as cp

        with tempfile.TemporaryDirectory() as tmp:
            field = Path(tmp) / devices.FIELD_FILE
            field.write_text("a\n", encoding="utf-8")
            before = cp._master_state(field)
            self.assertEqual(before, cp._master_state(field))
            field.write_text("a,b\n", encoding="utf-8")
            self.assertNotEqual(before, cp._master_state(field))

    def test_same_size_and_time_new_content_is_read_again_and_only_the_latest_is_kept(self):
        import os
        import tempfile
        from types import SimpleNamespace
        from unittest import mock

        import cats_panel_naming as cp

        with tempfile.TemporaryDirectory() as tmp:
            field = Path(tmp) / devices.FIELD_FILE
            field.write_text("aa\n", encoding="utf-8")
            st = field.stat()
            before = cp._master_state(field)
            field.write_text("bb\n", encoding="utf-8")  # the same size
            os.utime(field, ns=(st.st_atime_ns, st.st_mtime_ns))  # and the same change time
            self.assertNotEqual(before, cp._master_state(field))
            cp._DRAWN_KEYS.clear()
            master = SimpleNamespace(path=field)
            with mock.patch.object(cp.drawing_keys, "read", side_effect=lambda *_a: object()) as read:
                first = cp.drawn_keys(master)
                self.assertIs(cp.drawn_keys(master), first)
                field.write_text("cc\n", encoding="utf-8")
                os.utime(field, ns=(st.st_atime_ns, st.st_mtime_ns))
                self.assertIsNot(cp.drawn_keys(master), first)
            self.assertEqual(read.call_count, 2)
            self.assertEqual(list(cp._DRAWN_KEYS), [field.resolve()])  # one entry per master: the latest read


class DressBoxes(unittest.TestCase):
    """cats_panel_dress's label boxes: two labels clash when they overlap or come within LABEL_GAP_PX side to side,
    and a SECTION with no whole-number cell stops the build."""

    def test_near_counts_the_gap_side_to_side_only(self):
        import cats_panel_dress as dress

        a = dress.Box(0, 0, 10, 10)
        self.assertTrue(a.near(dress.Box(15, 0, 20, 10)))  # 5 px apart: inside the 6 px gap
        self.assertFalse(a.near(dress.Box(16, 0, 20, 10)))  # 6 px apart: clear
        self.assertFalse(a.near(dress.Box(0, 10, 10, 20)))  # touching above and below: clear
        self.assertTrue(dress.Box(15, 0, 20, 10).near(a))

    def test_a_section_without_a_cell_stops(self):
        import xml.etree.ElementTree as ET
        import cats_panel_dress as dress

        self.assertEqual(dress._cell(ET.Element("SECTION", X="3", Y="4")), (3, 4))
        with self.assertRaisesRegex(B.CatsPanelError, "X '3', Y None: not a cell"):
            dress._cell(ET.Element("SECTION", X="3"))


if __name__ == "__main__":
    unittest.main()
