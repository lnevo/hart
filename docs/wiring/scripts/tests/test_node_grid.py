"""node_grid_svg.py: its squares, and --check on a changed workbook."""

from __future__ import annotations

import contextlib
import importlib.util
import io
import tempfile
import unittest
from pathlib import Path
from unittest import mock

SCRIPT = Path(__file__).resolve().parents[1] / "node_grid_svg.py"
SPEC = importlib.util.spec_from_file_location("node_grid", SCRIPT)
assert SPEC and SPEC.loader
NG = importlib.util.module_from_spec(SPEC)
SPEC.loader.exec_module(NG)


class NodeGrid(unittest.TestCase):
    def setUp(self) -> None:
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.folder = Path(tmp.name)

    def grid(self, text: str) -> Path:
        (path := self.folder / "node_grid.csv").write_text(text, encoding="utf-8")
        return path

    def test_the_four_kinds_of_square(self) -> None:
        got = NG.squares(self.grid("row,A,B,C,D\n1,,bench,node 043,live 02\n"))
        self.assertEqual(got, [[(NG.FLOOR, ""), (NG.BENCH, ""), (NG.BENCH, "043"), (NG.LIVE, "02")]])

    def test_a_bad_square_stops_by_row_and_column(self) -> None:
        for text, said in (
            ("row,A\n1,43\n", "row 1 column A: '43' is not"),
            ("row,A\n1,node 083\n", "is not bench"),
            ("row,A\n1,node 043\n2,live 043\n", "row 2 column A: 'live 043' is on the grid already"),
            ("row,A\n2,bench\n", "expected row 1"),
            ("row,A,B\n1,bench\n", "with 2 squares"),
        ):
            with self.subTest(text=text), self.assertRaisesRegex(NG.FactsError, said):
                NG.squares(self.grid(text))

    def test_a_moved_node_makes_the_workbook_stale(self) -> None:
        out = self.folder / NG.OUT.name
        NG.workbook(self.grid("row,A,B\n1,bench,node 043\n")).save(out)
        moved = self.grid("row,A,B\n1,node 043,bench\n")
        said = io.StringIO()
        fresh = NG.workbook(moved)
        with (
            mock.patch.object(NG, "OUT", out),
            mock.patch.object(NG, "workbook", return_value=fresh),
            contextlib.redirect_stdout(said),
        ):
            self.assertEqual(NG.main(["--check"]), 1)
        self.assertIn("stale", said.getvalue())


if __name__ == "__main__":
    unittest.main()
