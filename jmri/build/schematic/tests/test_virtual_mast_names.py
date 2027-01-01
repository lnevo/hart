"""virtual_mast_names.py: the virtual masts' system names and the dropped ones' (retired_virtual_masts.csv)."""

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
import virtual_mast_names as vmn  # noqa: E402
from map_error import MapError  # noqa: E402


class SystemNames(unittest.TestCase):
    """virtual_system_names and read_retired: ordinals fixed once given, from each level's thousand."""

    def test_old_names_stay_and_new_ones_take_the_next_ordinal_of_the_level(self):
        old = {"Mast 4LA": "IF$vsm:basic:one-low($1001)", "Mast 12L": "IF$vsm:basic:one-low($1026)"}
        retired = {"Mast 40RB": "IF$vsm:basic:one-low($1030)", "Mast 12L": "IF$vsm:basic:one-low($1026)"}
        got = vmn.virtual_system_names(["4LA", "99L"], 1, old, retired)
        self.assertEqual(got, {"4LA": "IF$vsm:basic:one-low($1001)", "99L": "IF$vsm:basic:one-low($1031)"})

    def test_each_level_starts_in_its_own_thousand(self):
        self.assertEqual(
            vmn.virtual_system_names(["102RA", "102RB"], 2, {}, {"Mast 4LA": "IF$vsm:basic:one-low($1001)"}),
            {"102RA": "IF$vsm:basic:one-low($2001)", "102RB": "IF$vsm:basic:one-low($2002)"},
        )
        self.assertEqual(vmn.virtual_system_names(["206L"], 3, {}, {}), {"206L": "IF$vsm:basic:one-low($3001)"})

    def test_a_mast_being_dropped_may_still_be_in_the_master(self):
        old = {"Mast 10RA": "IF$vsm:basic:one-low($1021)"}
        self.assertEqual(vmn.virtual_system_names([], 1, old, {"Mast 10RA": "IF$vsm:basic:one-low($1021)"}), {})

    def test_errors(self):
        r = {"Mast 10RA": "IF$vsm:basic:one-low($1021)"}
        with self.assertRaisesRegex(MapError, "lists Mast 10RA, which the rule places again"):
            vmn.virtual_system_names(["10RA"], 1, {}, r)
        with self.assertRaisesRegex(MapError, "gives Mast 10RA another system name"):
            vmn.virtual_system_names([], 1, {"Mast 10RA": "IF$vsm:basic:one-low($1030)"}, r)
        with self.assertRaisesRegex(MapError, r"Mast 102RA of level 2 have ordinals outside 2001 to 2999"):
            vmn.virtual_system_names(["102RA"], 2, {"Mast 102RA": "IF$vsm:basic:one-low($1040)"}, {})
        with self.assertRaisesRegex(MapError, "level 3 has no virtual mast ordinal left"):
            vmn.virtual_system_names(
                ["X"], 3, {"Mast Y": "IF$vsm:basic:one-low($3999)"}, {"Mast Y": "IF$vsm:basic:one-low($3999)"}
            )
        with self.assertRaisesRegex(MapError, "no longer places Mast 104R: add each to retired_virtual_masts.csv"):
            vmn.virtual_system_names(
                ["102RA"],
                2,
                {"Mast 102RA": "IF$vsm:basic:one-low($2001)", "Mast 104R": "IF$vsm:basic:one-low($2003)"},
                {},
            )
        with self.assertRaisesRegex(MapError, "'IH:HART:C1:8LC' is not a virtual mast system name"):
            vmn.virtual_system_names(["10RA"], 1, {}, {"Mast 8LC": "IH:HART:C1:8LC"})

    def test_read_retired(self):
        with tempfile.TemporaryDirectory() as d:
            path = Path(d) / "retired_virtual_masts.csv"
            path.write_text("mast,system_name,dropped,notes\nMast 8LC,IF$vsm:basic:one-low($1018),2026-11-20,x\n")
            self.assertEqual(vmn.read_retired(path), {"Mast 8LC": "IF$vsm:basic:one-low($1018)"})
            for text in (
                "mast,system_name,dropped,notes\nMast 8LC,IF$vsm:basic:one-low($1018),,\n"
                "Mast 8LD,IF$vsm:basic:one-low($1018),,\n",
                "mast,system_name,dropped,notes\nMast 8LC,IH:HART:C1:8LC,,\n",
            ):
                path.write_text(text)
                with self.assertRaisesRegex(MapError, "line \\d+"):
                    vmn.read_retired(path)
            path.write_text("mast,system_name\n")
            with self.assertRaisesRegex(MapError, "columns"):
                vmn.read_retired(path)
        with self.assertRaisesRegex(MapError, "cannot read"):
            vmn.read_retired(Path("/nonexistent/retired.csv"))


if __name__ == "__main__":
    unittest.main()
