"""A hand list's text with switch numbers and IDs in place of its permanent numbers, for a test to edit by them."""

import csv
import io
from pathlib import Path

from hartlib.layout import devices, layer_files, permanent_numbers


def filled_text(path: Path) -> str:
    if path.suffix == ".json":
        return layer_files.dumps(layer_files.read_file(path.stem, path.parent))
    with path.open(newline="", encoding="utf-8") as fh:
        table = csv.DictReader(fh)
        if path.name == devices.FIELD_FILE:
            rows = permanent_numbers.with_ids(table, permanent_numbers.read(permanent_numbers.beside(path.parent)))
        else:
            rows = [row for _line, row in permanent_numbers.filled_rows(path, enumerate(table, 2))]
        return permanent_numbers.csv_text(table.fieldnames or (), rows)


def filled_rows(path: Path) -> list[dict[str, str]]:
    return list(csv.DictReader(io.StringIO(filled_text(path))))
