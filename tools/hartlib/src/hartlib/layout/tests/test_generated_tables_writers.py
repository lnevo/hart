"""A script that once edited tables.xml by hand refuses to write it since R9c (ADR-029): it is generated
(jmri/build/schematic/build_tables.py), so hartlib.layout.tables_build.refuse_generated stops naming the generator. Another
tables file may still be written."""

from __future__ import annotations

import shutil
import sys
import tempfile
import unittest
from pathlib import Path

sys.path[:0] = [
    str(p / "tools/hartlib/src") for p in Path(__file__).resolve().parents if (p / "tools/hartlib/src").is_dir()
][:1] or sys.exit(f"no tools/hartlib/src above {__file__}")
from hartlib.layout import paths  # noqa: E402
from hartlib.layout import tables_build as tb  # noqa: E402


class GeneratedTablesRefused(unittest.TestCase):
    def test_refuse_generated_names_only_the_repo_file(self) -> None:
        with self.assertRaisesRegex(tb.GeneratedTablesError, "x.py: not writing .*build_tables.py"):
            tb.refuse_generated(paths.REPO_TABLES_XML, "x.py")
        with tempfile.TemporaryDirectory() as tmp:
            link = Path(tmp) / "tables.xml"
            link.symlink_to(paths.REPO_TABLES_XML)
            with self.assertRaises(tb.GeneratedTablesError):
                tb.refuse_generated(link, "x.py")  # through a link too
            other = Path(tmp) / "other.xml"
            shutil.copy(paths.REPO_TABLES_XML, other)
            tb.refuse_generated(other, "x.py")  # another tables file may be written
