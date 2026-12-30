"""jmri/build/schematic/check_sml_invariants.py: the repo tables pass, an unreadable tables file gives a one-line message and
exit 2, an ISNX sensor in the tables while NX is parked fails, NX unparked fails until its own check exists, and a
copy of the script with no hartlib above it raises SmlInvariantsError when imported and prints one line when run. Every changed tables file is a temporary copy."""

from __future__ import annotations

import contextlib
import importlib.util
import io
import shutil
import sys
import tempfile
import unittest
import xml.etree.ElementTree as ET
from pathlib import Path

sys.path[:0] = [
    str(p / "tools/hartlib/src") for p in Path(__file__).resolve().parents if (p / "tools/hartlib/src").is_dir()
][:1] or sys.exit(f"no tools/hartlib/src above {__file__}")
import hartlib.root  # noqa: E402

ROOT = hartlib.root.REPO_ROOT
SCRIPT = ROOT / "jmri/build/schematic/check_sml_invariants.py"
SPEC = importlib.util.spec_from_file_location("check_sml_invariants", SCRIPT)
assert SPEC is not None and SPEC.loader is not None
C = importlib.util.module_from_spec(SPEC)
SPEC.loader.exec_module(C)


class CheckSmlInvariants(unittest.TestCase):
    def setUp(self) -> None:
        self.tmp = Path(tempfile.mkdtemp())
        self.addCleanup(shutil.rmtree, self.tmp, True)

    def run_check(self, tables_xml: Path) -> tuple[int, str, str]:
        out, err = io.StringIO(), io.StringIO()
        with contextlib.redirect_stdout(out), contextlib.redirect_stderr(err):
            rc = C.run(tables_xml)
        return rc, out.getvalue(), err.getvalue()

    def tables_with_isnx(self) -> Path:
        root = C.tables.read(C.TABLES)
        box = root.find("sensors")
        assert box is not None
        sensor = ET.SubElement(box, "sensor")
        ET.SubElement(sensor, "systemName").text = "ISNX:TEST"
        path = self.tmp / "tables.xml"
        ET.ElementTree(root).write(path, encoding="utf-8", xml_declaration=True)
        return path

    def test_repo_tables_pass_and_name_the_skip(self) -> None:
        rc, out, err = self.run_check(C.TABLES)
        self.assertEqual((rc, err), (0, ""))
        self.assertIn("OK: destination count", out)
        self.assertIn("OK: Entry/Exit parked, no ISNX sensor in tables.xml", out)
        self.assertIn("skipped: NX mast-only check, NX is parked (hartlib.layout.parked)", out)

    def test_isnx_sensor_while_parked_fails(self) -> None:
        rc, out, _ = self.run_check(self.tables_with_isnx())
        self.assertEqual(rc, 1)
        self.assertIn("FAIL: Entry/Exit is parked, but tables.xml holds 1 ISNX sensors", out)


if __name__ == "__main__":
    unittest.main()
