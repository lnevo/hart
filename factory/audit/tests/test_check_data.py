"""factory/repo/check_data.py: each sidecar rule passes and fails, and the pair master."""

from __future__ import annotations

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
SPEC = importlib.util.spec_from_file_location("check_data", ROOT / "factory/repo/check_data.py")
C = importlib.util.module_from_spec(SPEC)
SPEC.loader.exec_module(C)

HEAD = "column,description,type,required,key,refs,values\n"


class Base(unittest.TestCase):
    def setUp(self) -> None:
        self._tmp = tempfile.TemporaryDirectory()
        self.tmp = Path(self._tmp.name)
        self.addCleanup(self._tmp.cleanup)

    def write(self, name: str, text: str) -> Path:
        p = self.tmp / name
        p.parent.mkdir(parents=True, exist_ok=True)
        p.write_text(text, encoding="utf-8")
        return p

    def problems(self, sidecar_rows: str, master: str, name: str = "t") -> list[str]:
        side = self.write(f"{name}.columns.csv", HEAD + sidecar_rows)
        self.write(f"{name}.csv", master)
        return C.Checker().check(side)

    def passes(self, sidecar_rows: str, master: str) -> None:
        self.assertEqual(self.problems(sidecar_rows, master), [])

    def fails(self, sidecar_rows: str, master: str, pattern: str) -> None:
        found = self.problems(sidecar_rows, master)
        self.assertTrue(found, "expected a problem")
        self.assertRegex(" | ".join(found), pattern)


class Types(Base):
    def test_int(self) -> None:
        self.passes("n,x,int,,,,\n", 'n\n1\n-4\n""\n')
        self.fails("n,x,int,,,,\n", "n\n1\n2.5\n", r"'2.5' is not an integer")

    def test_float(self) -> None:
        self.passes("n,x,float,,,,\n", "n\n1\n2.5\n.5\n1e3\n")
        self.fails("n,x,float,,,,\n", "n\nabc\n", r"'abc' is not a number")

    def test_bool(self) -> None:
        self.passes("b,x,bool,,,,\n", 'b\nyes\nno\n""\n')
        self.fails("b,x,bool,,,,\n", "b\ntrue\n", r"'true' is not yes or no")

    def test_enum(self) -> None:
        self.passes("e,x,enum,,,,L;R\n", "e\nL\nR\n")
        self.fails("e,x,enum,,,,L;R\n", "e\nX\n", r"'X' is not one of L;R")

    def test_id_list(self) -> None:
        self.passes("l,x,id-list,,,,\n", "l\na;b\nc\n")
        self.fails("l,x,id-list,,,,\n", "l\na;;b\n", r"empty or padded item")
        self.fails("l,x,id-list,,,,\n", "l\na; b\n", r"empty or padded item")
        self.fails("l,x,id-list,,,,\n", "l\na;a\n", r"names an item twice")


class Required(Base):
    def test_condition(self) -> None:
        rows = "lv,x,,,,,\nh,x,,lv=2;3,,,\n"
        self.passes(rows, "lv,h\n1,\n2,x\n3,y\n")
        self.fails(rows, "lv,h\n1,\n3,\n", r"h is required where lv is 2\|3: t.csv line 3")


class Keys(Base):
    def test_composite_key_with_a_condition(self) -> None:
        rows = "lv,x,,,lv=1;2,,\nid,x,,,lv=1;2,,\n"
        self.passes(rows, "lv,id\n1,a\n2,a\n,\n,\n")  # (1,a) and (2,a) differ; level-less rows are out
        self.fails(rows, "lv,id\n1,a\n1,a\n", r"key lv,id is not unique: 1/a")


class Refs(Base):
    def test_values_and_list_items_must_exist(self) -> None:
        self.write("places.csv", "name\nBrick\nBarn\n")
        rows = "p,x,,,,places.csv:name,\nps,x,id-list,,,places.csv:name,\n"
        old, C.ROOT = C.ROOT, self.tmp
        try:
            self.passes(rows, "p,ps\nBrick,Brick;Barn\n,\n")
            self.fails(rows, "p,ps\nPlane,Brick\n", r"p names what is not in .*'Plane'")
            self.fails(rows, "p,ps\nBrick,Brick;Mill\n", r"ps names what is not in .*'Mill'")
        finally:
            C.ROOT = old


class Pair(Base):
    RULES = (
        "column,file,description,type,required,key,refs,values\n"
        "level,field,x,enum,,level=1;2,,1;2\nid,field,x,,level=1;2,level=1;2,,\n"
        "role,field,x,enum,level=1;2,,,a;b\nname,field,x,,yes,level=,,\n"
    )

    def test_field_cells_win_and_unmatched_field_rows_are_added(self) -> None:
        side = self.write("dev.columns.csv", self.RULES)
        self.write("dev_generated.csv", "level,id,role,name\n1,x,,X\n2,x,b,X2\n")
        self.write("dev_field.csv", "level,id,role,name\n1,x,a,\n,,,Loose\n")
        checker = C.Checker()
        self.assertEqual(checker.check(side), [])
        _, _, rows, _ = checker.master(side)
        self.assertEqual(
            [(r["level"], r["role"], r["name"]) for r in rows], [("1", "a", "X"), ("2", "b", "X2"), ("", "", "Loose")]
        )

    def test_a_rule_the_merge_breaks_fails(self) -> None:
        side = self.write("dev.columns.csv", self.RULES)
        self.write("dev_generated.csv", "level,id,role,name\n1,x,,X\n")
        self.write("dev_field.csv", "level,id,role,name\n1,x,c,\n")
        self.assertRegex(" | ".join(C.Checker().check(side)), r"role \(enum\): 1/x/X 'c'")


if __name__ == "__main__":
    unittest.main()
