"""factory/audit/check_data_readers.py: a script outside hartlib that names a layout data file fails unless it is
allowed with a reason, Jython is held to naming none, and an allowed pair no longer named fails (naming-layers
step 6)."""

from __future__ import annotations

import contextlib
import io
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path
from unittest import mock

from repo_template import load_module

sys.path[:0] = [
    str(p / "tools/hartlib/src") for p in Path(__file__).resolve().parents if (p / "tools/hartlib/src").is_dir()
][:1] or sys.exit(f"no tools/hartlib/src above {__file__}")
import hartlib.root  # noqa: E402

ROOT = hartlib.root.REPO_ROOT
CDR = load_module("check_data_readers", ROOT / "factory/audit/check_data_readers.py")

NAMES = {"switches.csv", "masts.csv", "wiring.csv", "block_lengths.csv"}


class Scan(unittest.TestCase):
    def found(self, src: str) -> tuple[dict[str, int], bool]:
        return CDR.named_in(src, NAMES)

    def test_a_path_a_name_or_an_fstring_part_is_named(self):
        self.assertEqual(self.found('X = DATA / "switches.csv"\n'), ({"switches.csv": 1}, False))
        self.assertEqual(self.found('X = "jmri/layouts/hart/data/schematic/masts.csv"\n')[0], {"masts.csv": 1})
        self.assertEqual(self.found('X = f"{SCH}/masts.csv"\n')[0], {"masts.csv": 1})

    def test_a_sentence_another_file_or_a_longer_name_is_not(self):
        self.assertEqual(self.found('print("switches.csv has no row")\n')[0], {})
        self.assertEqual(self.found('X = "output/tables.xml"\nY = "old_switches.csv"\n')[0], {})

    def test_jython_is_told_apart(self):
        self.assertTrue(self.found('import jmri\nX = "wiring.csv"\n')[1])
        self.assertTrue(self.found("def f():\n    from java.io import File\n")[1])
        got, jython = self.found('print "x"\nX = "wiring.csv"\n')  # only Python 2 parses it
        self.assertEqual((got, jython), ({"wiring.csv": 2}, True))
        self.assertFalse(self.found("import json\n")[1])
        for src in (
            "import jarray\n",
            "from org.python.core import PyList\n",
            "import apps\n",
            "import os, javax.swing\n",
            "if x:\n    import jmri.jmrit\n",
        ):
            with self.subTest(src=src):
                self.assertTrue(self.found(src)[1])

    def test_one_walk_finds_the_names_and_a_jython_import_anywhere_in_it(self):
        src = 'import os\nX = "masts.csv"\nfrom . import jmri\ndef f():\n    Y = "switches.csv"\n    import jmri\n'
        self.assertEqual(self.found(src), ({"masts.csv": 2, "switches.csv": 5}, True))
        self.assertEqual(self.found('from . import jmri\nX = "masts.csv"\n'), ({"masts.csv": 2}, False))
        self.assertEqual(self.found('X = 3\nY = b"masts.csv"\nZ = "masts.csv"\n'), ({"masts.csv": 3}, False))

    def test_an_import_inside_a_string_is_not_jython(self):
        """The imports are the AST's Import nodes, not a text match."""
        self.assertFalse(self.found('HELP = """\nimport jmri\n"""\n')[1])
        self.assertFalse(self.found("import javascript_tools\n")[1])

    def test_python_2_marks_and_a_broken_script(self):
        for src in ("except Exception, e:\n", "x = latch.await(30)\n", 'raise ValueError, "no"\n', 'exec "x = 1"\n'):
            with self.subTest(src=src):
                self.assertTrue(self.found(src)[1])
        with self.assertRaisesRegex(CDR.Unparseable, "line 1: .*no mark of Python 2"):
            self.found("def f(:\n    pass\n")

    def test_tests_and_hartlib_are_not_scanned(self):
        scanned = CDR.scripts()
        self.assertIn("docs/wiring/scripts/write_inventory.py", scanned)
        self.assertFalse([p for p in scanned if p.startswith(CDR.SKIP) or CDR.is_test(p)])
        self.assertTrue(CDR.is_test("factory/audit/tests/helpers.py"))
        self.assertTrue(CDR.is_test("jmri/scripts/test_x.py"))
        self.assertFalse(CDR.is_test("docs/wiring/scripts/write_inventory.py"))

    def test_the_data_files_are_every_tracked_file_there(self):
        names = CDR.data_names()
        self.assertTrue(
            {
                "switches.csv",
                "block_overrides.csv",
                "main_lines.csv",
                "mast_cells.csv",
                "wiring.csv",
                "plan_overrides.json",
            }
            <= names
        )
        self.assertNotIn("README.md", names)

    def test_the_masters_beside_their_columns_count(self):
        """A tracked .csv with a .columns.csv beside it under MASTER_DIRS is a master (ADR-039); the sidecar is not."""
        names = CDR.data_names()
        self.assertTrue(
            {
                "trains.csv",
                "image_metadata.csv",
                "locos.csv",
                "spot_assignments.csv",
                "lcos_signal_logic.csv",
                "archive_catalogue.csv",
            }
            <= names
        )
        self.assertFalse({"trains.columns.csv", "locos.columns.csv", "archive_catalogue.columns.csv"} & names)

    def test_a_name_with_other_than_plain_letters_is_read(self):
        with tempfile.TemporaryDirectory() as tmp, mock.patch.object(CDR, "REPO", Path(tmp)):
            for path in ("tools/naïve.py", f"{CDR.DATA}gleisplän.csv"):
                (Path(tmp) / path).parent.mkdir(parents=True)
                (Path(tmp) / path).write_text('X = "gleisplän.csv"\n', encoding="utf-8")
            for args in (["init", "-q"], ["add", "."]):
                subprocess.run(["git", *args], cwd=tmp, check=True)
            (bad,) = CDR.problems({}, {})
        self.assertTrue(bad.startswith("tools/naïve.py:1: names gleisplän.csv, "), bad)


class Problems(unittest.TestCase):
    def run_with(self, scripts: dict[str, tuple[dict[str, int], bool]], allowed=None, jython_allowed=None):
        with (
            mock.patch.object(CDR, "scripts", return_value=list(scripts)),
            mock.patch.object(CDR, "named", side_effect=lambda path, names: scripts[path]),
        ):
            return CDR.problems(allowed or {}, jython_allowed or {})

    def test_a_new_reader_fails_naming_its_line(self):
        bad = self.run_with({"tools/new.py": ({"switches.csv": 7}, False)})
        self.assertEqual(len(bad), 1)
        self.assertIn("tools/new.py:7: names switches.csv", bad[0])
        self.assertIn("read it through hartlib", bad[0])

    def test_an_allowed_pair_passes_and_a_stale_one_fails(self):
        allowed = {"tools/old.py": {"switches.csv": CDR.WRITES}}
        self.assertEqual(self.run_with({"tools/old.py": ({"switches.csv": 3}, False)}, allowed), [])
        bad = self.run_with({"tools/old.py": ({}, False)}, allowed)
        self.assertEqual(len(bad), 1)
        self.assertIn("ALLOWED lists tools/old.py naming switches.csv, which it no longer does", bad[0])

    def test_a_new_reader_of_an_ops_master_fails_and_an_allowed_one_passes(self):
        """The real names and scan: a script under ops/ that opens trains.csv itself fails until ALLOWED names it."""
        src = 'import csv\nMASTER = "ops/hart-ops/data/trains.csv"\nrows = list(csv.DictReader(open(MASTER)))\n'
        script = "ops/hart-ops/publications/new_reader.py"
        with (
            mock.patch.object(CDR, "scripts", return_value=[script]),
            mock.patch.object(CDR, "named", side_effect=lambda path, names: CDR.named_in(src, names)),
        ):
            bad = CDR.problems({}, {})
            self.assertEqual(len(bad), 1)
            self.assertIn(f"{script}:2: names trains.csv, a data file or master", bad[0])
            self.assertEqual(CDR.problems({script: {"trains.csv": CDR.OWN}}, {}), [])

    def test_jython_needs_its_own_list(self):
        allowed = {"jmri/x.py": {"wiring.csv": CDR.WRITES}}  # the CPython list does not let Jython through
        bad = self.run_with({"jmri/x.py": ({"wiring.csv": 2}, True)}, allowed)
        self.assertTrue(any("Jython inside JMRI cannot import hartlib" in b for b in bad))
        self.assertEqual(
            self.run_with({"jmri/x.py": ({"wiring.csv": 2}, True)}, None, {"jmri/x.py": {"wiring.csv": "why"}}), []
        )

    def test_a_jython_script_in_the_cpython_table_gets_no_stale_line(self):
        bad = self.run_with({"jmri/x.py": ({"wiring.csv": 2}, True)}, {"jmri/x.py": {"wiring.csv": CDR.WRITES}})
        self.assertEqual(len(bad), 1)
        self.assertIn("Jython inside JMRI", bad[0])
        bad = self.run_with({"tools/y.py": ({"wiring.csv": 2}, False)}, None, {"tools/y.py": {"wiring.csv": "w"}})
        self.assertEqual(len(bad), 1)
        self.assertIn("read it through hartlib", bad[0])
        bad = self.run_with({"jmri/x.py": ({}, True)}, None, {"jmri/x.py": {"wiring.csv": "w"}})
        self.assertIn("JYTHON_ALLOWED lists jmri/x.py naming wiring.csv, which it no longer does", bad[0])

    def test_an_unparseable_script_fails_on_its_own(self):
        def named(path, names):
            raise CDR.Unparseable("line 3: invalid syntax; not Python 3, and no mark of Python 2 (Jython)")

        with (
            mock.patch.object(CDR, "scripts", return_value=["tools/broken.py"]),
            mock.patch.object(CDR, "named", side_effect=named),
        ):
            bad = CDR.problems({}, {})
        self.assertEqual(
            bad,
            [
                "tools/broken.py: cannot be read for data file names (line 3: invalid syntax; not "
                "Python 3, and no mark of Python 2 (Jython))"
            ],
        )

    def test_the_plan_scripts_rows_are_the_files_each_names(self):
        """plan_source.py names the parts lists and plan_lengths.py the graphs: neither has a stale or missing row."""
        names = CDR.data_names()
        for script, files in (
            ("jmri/build/schematic/plan_source.py", {"main_parts.json", "parts.json"}),
            ("jmri/build/schematic/plan_lengths.py", {"main.json", "staging.json"}),
        ):
            with self.subTest(script=script):
                self.assertEqual(set(CDR.named(script, names)[0]), files)
                self.assertEqual(set(CDR.ALLOWED[script]), files)

    def test_every_allowed_pair_has_a_reason(self):
        for path, files in (*CDR.ALLOWED.items(), *CDR.JYTHON_ALLOWED.items()):
            for name, why in files.items():
                with self.subTest(path=path, name=name):
                    self.assertTrue(why.strip())

    def test_the_moved_readers_are_not_allowed(self):
        """naming-layers step 6 moved these onto hartlib; none may name a data file again."""
        for path in (
            "jmri/layouts/hart/scripts/layout_facts.py",
            "docs/wiring/scripts/write_inventory.py",
            "jmri/scripts/check_hart_phase02.py",
            "jmri/build/schematic/mast_rule.py",
            # data review R7b moved these onto hartops.operations' readers and paths
            "ops/hart-ops/bin/check_train_symbols.py",
            "www/scripts/check_fleet_gallery.py",
            "ops/hart-ops/bin/check_locos.py",
            "cats/scripts/build_hart_trains.py",
            "ops/hart-ops/publications/crew_master.py",
        ):
            with self.subTest(path):
                self.assertNotIn(path, CDR.ALLOWED)
        self.assertEqual(set(CDR.ALLOWED["jmri/layouts/hart/scripts/speedmatch/analyze.py"]), {"block_lengths.csv"})
        self.assertEqual(set(CDR.ALLOWED["jmri/build/schematic/build_main_route.py"]), {"main.json", "staging.json"})


class TheJobAlsoRunsDevicesOnePathOnTests(unittest.TestCase):
    def run_main(self, one_path: list[str]) -> tuple[int, str]:
        out = io.StringIO()
        with (
            mock.patch.object(CDR, "problems", return_value=[]),
            mock.patch.object(CDR.check_devices_one_path, "problems", return_value=one_path),
            contextlib.redirect_stdout(out),
        ):
            code = CDR.main([])
        return code, out.getvalue()

    def test_a_test_that_names_the_master_fails_the_job(self):
        src = 'GEN = ROOT / "jmri/layouts/hart/data/devices_generated.csv"\nrows = open(devices.MASTER).read()\n'
        rel = "jmri/build/schematic/tests/test_x.py"
        self.assertTrue(CDR.is_test(rel))
        found = CDR.check_devices_one_path.offences(rel, src)
        self.assertEqual([f.split(":")[1] for f in found], ["1", "2"])
        code, out = self.run_main(found)
        self.assertEqual(code, 1)
        self.assertIn(f"FAIL {found[0]}", out)
        self.assertIn(CDR.check_devices_one_path.HINT, out)

    def test_a_git_error_fails_the_job(self):
        with mock.patch.object(CDR.check_devices_one_path, "problems", side_effect=CDR.GitError("no git")):
            out = io.StringIO()
            with mock.patch.object(CDR, "problems", return_value=[]), contextlib.redirect_stdout(out):
                self.assertEqual(CDR.main([]), 1)
        self.assertIn("FAIL no git", out.getvalue())

    def test_a_failure_to_list_either_scan_fails_the_job(self):
        for err in (CDR.subprocess.CalledProcessError(128, ["git"]), OSError("no git")):
            with self.subTest(err=err):
                out = io.StringIO()
                with (
                    mock.patch.object(CDR, "problems", side_effect=err),
                    mock.patch.object(CDR.check_devices_one_path, "problems", side_effect=err),
                    contextlib.redirect_stdout(out),
                ):
                    self.assertEqual(CDR.main([]), 1)
                self.assertIn("FAIL cannot list or read the scripts", out.getvalue())
                self.assertEqual(out.getvalue().count("FAIL "), 3, out.getvalue())

    def test_a_clean_scan_passes(self):
        code, out = self.run_main([])
        self.assertEqual(code, 0)
        self.assertIn("none names a devices file", out)


if __name__ == "__main__":
    unittest.main()
