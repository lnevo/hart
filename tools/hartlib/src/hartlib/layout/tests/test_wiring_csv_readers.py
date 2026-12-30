"""The wiring scripts' CSV readers on hartlib.layout.railroad.read_rows stop on a header without a column they need."""

from __future__ import annotations

import csv
import importlib.util
import sys
import tempfile
import unittest
from pathlib import Path

sys.path[:0] = [
    str(p / "tools/hartlib/src") for p in Path(__file__).resolve().parents if (p / "tools/hartlib/src").is_dir()
][:1] or sys.exit(f"no tools/hartlib/src above {__file__}")
import hartlib.root  # noqa: E402

ROOT = hartlib.root.REPO_ROOT

from hartlib.layout import devices  # noqa: E402
from hartlib.layout.railroad import FactsError  # noqa: E402


def load(name: str, rel: str):
    spec = importlib.util.spec_from_file_location(name, ROOT / rel)
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


AM = load("write_inventory", "docs/wiring/scripts/write_inventory.py")


def plain(path: Path) -> list[dict[str, str]]:
    """The file as csv.DictReader gives it, values stripped: what the readers did before hartlib."""
    with path.open(newline="", encoding="utf-8") as fh:
        return [{k: (v or "").strip() for k, v in row.items() if k} for row in csv.DictReader(fh)]


class Case(unittest.TestCase):
    def setUp(self) -> None:
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.tmp = Path(tmp.name)

    def without(self, source: Path, column: str) -> Path:
        """A copy of `source` with one column taken out of the header and every row."""
        rows = plain(source)
        keep = [c for c in rows[0] if c != column]
        self.assertLess(len(keep), len(rows[0]), f"{source.name} has no column {column}")
        out = self.tmp / (devices.ONE_FILE if source.name == devices.GENERATED_FILE else source.name)  # one file
        with out.open("w", newline="", encoding="utf-8") as fh:
            w = csv.DictWriter(fh, keep, extrasaction="ignore", lineterminator="\n")
            w.writeheader()
            w.writerows(rows)
        return out

    def stops(self, read, source: Path, column: str) -> None:
        with self.assertRaisesRegex(FactsError, rf"^{source.name}: no column {column} \(the header is "):
            read(self.without(source, column))


class BadHeader(Case):
    """A header without a column the script reads stops the read, naming the file and the column."""

    def test_the_master_needs_every_column_the_loader_holds(self) -> None:
        """hartlib.layout.devices is the one reader of the master and holds its whole header: a column gone stops the read."""
        for column in ("level", "layer", "user_name", "system_name", "node", "wiring", "trial_name", "notes"):
            with self.subTest(column), self.assertRaisesRegex(FactsError, "the header is not the master's columns"):
                AM.read_device_rows(self.without(AM.DEVICE_MAP, column))
        with self.assertRaisesRegex(FactsError, "cannot read it"):
            AM.read_device_rows(self.tmp / "missing.csv")

    def test_the_nodes(self) -> None:
        for column in ("node_id", "level", "area", "address"):
            with self.subTest(column):
                self.stops(AM.read_node_rows, AM.NODES, column)
        self.assertEqual(len(AM.read_node_rows(self.without(AM.NODES, "source"))), len(plain(AM.NODES)))

    def test_a_node_level_that_is_no_level_stops(self) -> None:
        bad = self.tmp / "nodes.csv"
        bad.write_text(AM.NODES.read_text(encoding="utf-8") + "node:north-main-z,4,North,62,\n", encoding="utf-8")
        with self.assertRaisesRegex(
            FactsError, r"nodes.csv line \d+: level is 1, 2 or 3 \(lower level, main, upper\), not 4"
        ):
            AM.read_node_rows(bad)

    def test_a_row_longer_than_the_header(self) -> None:
        bad = self.tmp / "nodes.csv"
        bad.write_text("node_id,level,area,address,source\nnode:barn-main-a,2,Barn,31,plan,stray\n", encoding="utf-8")
        with self.assertRaisesRegex(
            FactsError, r"^nodes\.csv line 2: 5 fields \(node_id,level,area,address,source\), not 6$"
        ):
            AM.read_node_rows(bad)


if __name__ == "__main__":
    unittest.main()
