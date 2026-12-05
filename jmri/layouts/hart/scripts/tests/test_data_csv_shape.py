from __future__ import annotations

import csv
import unittest
from pathlib import Path

import sys
sys.path[:0] = [str(p / "tools/hartlib/src") for p in Path(__file__).resolve().parents
                if (p / "tools/hartlib/src").is_dir()][:1] or sys.exit(f"no tools/hartlib/src above {__file__}")
import hartlib.root  # noqa: E402

DATA = hartlib.root.REPO_ROOT / "jmri/layouts/hart/data"


class DataCsvShapeTest(unittest.TestCase):
    """A comma in an unquoted note adds a column, and DictReader then hands the
    extra text to a None key that breaks loaders (layout facts, 2026-11-12)."""

    def test_every_row_has_the_header_column_count(self):
        ragged = {}
        for path in sorted(DATA.rglob("*.csv")):
            with path.open(encoding="utf-8", newline="") as fh:
                rows = list(csv.reader(fh))
            if rows and rows[0] and rows[0][0].startswith("# "):
                rows = rows[1:]          # a provenance note line (a file read once)
            if not rows:
                continue
            width = len(rows[0])
            bad = [n for n, row in enumerate(rows, start=1) if row and len(row) != width]
            if bad:
                ragged[str(path.relative_to(DATA))] = bad
        self.assertEqual({}, ragged)


if __name__ == "__main__":
    unittest.main()
