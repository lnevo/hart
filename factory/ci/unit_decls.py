"""The one list of test folders (factory/ci/unit_folders.csv), each with its check.sh job kind."""

from __future__ import annotations

import csv
from pathlib import Path

FOLDERS_CSV = Path(__file__).with_name("unit_folders.csv")
TEST_FOLDERS: dict[str, str | None] = {
    row["folder"]: row["job"] or None for row in csv.DictReader(FOLDERS_CSV.read_text(encoding="utf-8").splitlines())
}
