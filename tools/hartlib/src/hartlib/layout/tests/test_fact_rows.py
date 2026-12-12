import sys
import tempfile
import unittest
from pathlib import Path

sys.path[:0] = [
    str(p / "tools/hartlib/src") for p in Path(__file__).resolve().parents if (p / "tools/hartlib/src").is_dir()
][:1] or sys.exit(f"no tools/hartlib/src above {__file__}")
from hartlib.layout import railroad_facts as rf  # noqa: E402
import hartlib.layout.fact_rows as fact_rows  # noqa: E402
from hartlib.core.errors import FactsError  # noqa: E402


class ReadRows(unittest.TestCase):
    def file(self, text: str) -> Path:
        path = Path(self.enterContext(tempfile.TemporaryDirectory())) / "facts.csv"
        path.write_text(text)
        return path

    def test_railroad_facts_gives_the_same_names(self) -> None:
        for name in ("_int", "_level", "_where", "master_at", "natural", "read_rows"):
            self.assertIs(getattr(rf, name), getattr(fact_rows, name), name)

    def test_the_required_and_optional_columns_stripped(self) -> None:
        path = self.file("a,b,extra\n 1 ,2,x\n\n3,4,y\n")
        self.assertEqual(
            fact_rows.read_rows(path, ["a"], optional=["b", "c"]),
            [(2, {"a": "1", "b": "2", "c": ""}), (4, {"a": "3", "b": "4", "c": ""})],
        )

    def test_a_row_is_named_by_its_first_line(self) -> None:
        path = self.file('# from a sheet\na,b\n"1\n2",x\n3,y\n')
        self.assertEqual([line for line, _ in fact_rows.read_rows(path, ["a", "b"], note=True)], [3, 5])

    def test_what_stops_the_read(self) -> None:
        cases = {
            "a,b\n1\n": "facts.csv line 2: 2 fields (a,b), not 1",
            "a,b\n1,2,3\n": "facts.csv line 2: 2 fields (a,b), not 3",
            "a\n1\n": "facts.csv: no column b (the header is a)",
        }
        for text, message in cases.items():
            with self.subTest(text=text):
                with self.assertRaises(FactsError) as ctx:
                    fact_rows.read_rows(self.file(text), ["a", "b"])
                self.assertIn(message, str(ctx.exception))
        with self.assertRaisesRegex(FactsError, "the note line"):
            fact_rows.read_rows(self.file("a,b\n1,2\n"), ["a", "b"], note=True)
        with self.assertRaisesRegex(FactsError, "cannot read it"):
            fact_rows.read_rows(Path(self.enterContext(tempfile.TemporaryDirectory())) / "none.csv", ["a"])

    def test_the_cell_parsers(self) -> None:
        self.assertEqual(fact_rows._int("12", "w", "node"), 12)
        with self.assertRaisesRegex(FactsError, "w: node is a whole number, not 'x'"):
            fact_rows._int("x", "w", "node")
        self.assertEqual(sorted(["Switch 101", "Switch 9"], key=fact_rows.natural), ["Switch 9", "Switch 101"])


if __name__ == "__main__":
    unittest.main()
