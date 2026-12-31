"""A reworded templated comment rebuilds: wiki/decisions/ADR-029 (a writer does not read the old merged view)."""

from __future__ import annotations

import shutil
import sys
import tempfile
import unittest
from pathlib import Path

sys.path[:0] = [
    str(p / "tools/hartlib/src") for p in Path(__file__).resolve().parents if (p / "tools/hartlib/src").is_dir()
][:1] or sys.exit(f"no tools/hartlib/src above {__file__}")
from hartlib.layout import devices, paths  # noqa: E402

KEY = ("1", "os:9")
WORDS = "Reworded test words, Switch 9; {occupancy}"


def reword(field: Path) -> None:
    rows = [dict(r) for r in devices.field_rows(devices.Files.under(field.parent))]
    (row,) = [r for r in rows if (r["level"], r["id"]) == KEY]
    old, row["jmri_comment"] = row["jmri_comment"], WORDS
    assert devices.OCCUPANCY_MARK in old, old
    field.write_text(devices.master_text(rows), encoding="utf-8")


class ARewordedTemplatedComment(unittest.TestCase):
    def test_the_names_view_reads_and_keeps_the_names(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            data = Path(tmp) / "data"
            shutil.copytree(paths.LAYOUT_DATA, data)
            reword(devices.field_path(data))
            self.assertEqual(devices.user_names(devices.Files.under(data))[KEY], "OS Switch 9")


if __name__ == "__main__":
    unittest.main()
# timing run 1
# timing run 2
# timing run 3
# timing run 4
