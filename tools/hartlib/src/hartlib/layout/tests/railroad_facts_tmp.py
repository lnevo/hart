from __future__ import annotations

import csv
import shutil
import sys
import tempfile
import unittest
from pathlib import Path

sys.path[:0] = [
    str(p / "tools/hartlib/src") for p in Path(__file__).resolve().parents if (p / "tools/hartlib/src").is_dir()
][:1] or sys.exit(f"no tools/hartlib/src above {__file__}")
from hartlib.layout import devices  # noqa: E402
from hartlib.layout import railroad_facts as rf  # noqa: E402


class Tmp(unittest.TestCase):
    """A temporary folder for a test's fact files."""

    def setUp(self) -> None:
        self.tmp = Path(tempfile.mkdtemp())
        self.addCleanup(shutil.rmtree, self.tmp)

    def write(self, name: str, text: str) -> Path:
        p = self.tmp / name
        p.parent.mkdir(parents=True, exist_ok=True)
        p.write_text(text, encoding="utf-8")
        return p

    def write_rows(self, name: str, columns, rows: list[dict], *, dropped=()) -> Path:
        """`dropped`: columns the rows give that the header leaves out on purpose."""
        p = self.tmp / name
        with p.open("w", newline="", encoding="utf-8") as fh:
            w = csv.DictWriter(fh, fieldnames=list(columns), lineterminator="\n")
            w.writeheader()
            for r in rows:
                unknown = set(r) - set(columns) - set(dropped)
                assert not unknown, f"{name}: no such column {sorted(unknown)}"
                w.writerow({c: r.get(c, "") for c in columns})
        return p

    def master(self) -> Path:
        """A two-file device master holding one lower level turnout, Switch 9, with the owner's cells."""
        key = dict(level="1", layer="turnout", user_name="Switch 9", id="switch:9")
        blank = dict.fromkeys(devices.COLUMNS, "")
        (self.tmp / devices.GENERATED_FILE).write_text(
            devices.master_text(
                [blank | key | dict(written_by="build_device_map.py", description="Switch 9's turnout.")]
            ),
            encoding="utf-8",
        )
        (self.tmp / devices.FIELD_FILE).write_text(
            devices.master_text(
                [blank | key | dict(role="turnout", assignment="field", system_name="M2T9", jmri_name="M2T9")]
            ),
            encoding="utf-8",
        )
        return devices.master_path(self.tmp)

    def fails(self, reader, pattern: str) -> None:
        with self.assertRaisesRegex(rf.FactsError, pattern):
            reader()
