"""hartlib.hand_tables: the railroad's names come from the key and name columns of each CSV master in entities.csv
(items of a cell split, plain values left out)."""
from __future__ import annotations

import sys
import tempfile
import unittest
from pathlib import Path

sys.path[:0] = [str(p / "tools/hartlib/src") for p in Path(__file__).resolve().parents
                if (p / "tools/hartlib/src").is_dir()][:1] or sys.exit(f"no tools/hartlib/src above {__file__}")
from hartlib import hand_tables  # noqa: E402


class Names(unittest.TestCase):
    def setUp(self) -> None:
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name)

    def write(self, rel: str, text: str) -> Path:
        path = self.root / rel
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(text, encoding="utf-8")
        return path

    def test_key_and_name_columns_of_csv_masters(self):
        entities = self.write("e.csv", "kind,key,master\ntrain,train_symbol,t.csv\nspot,industry_id + spot number,"
                                       "s.csv\npage,path,p.json (a note)\n")
        self.write("t.csv", "train_symbol,train_name,engine\nD749,Neville Turn,1993\nX,Extra;Work Train,7\n")
        self.write("s.csv", "industry_id,Spot #,Usage\naristech,12,coal\n")
        self.write("p.json", "{}")
        names = hand_tables.railroad_names(entities, self.root)
        self.assertEqual(names["D749"], "train (t.csv)")
        self.assertIn("Work Train", names)               # a cell's items are split
        self.assertNotIn("X", names)                     # too plain alone
        self.assertNotIn("1993", names)                  # engine is not a name column
        self.assertIn("aristech", names)                 # a word of the key cell
        self.assertNotIn("coal", names)
        self.assertEqual(hand_tables.masters(entities, self.root)[0][0], "train")


if __name__ == "__main__":
    unittest.main()
