from __future__ import annotations

import os
import sys
import tempfile
import unittest
from datetime import datetime
from pathlib import Path
from unittest.mock import patch

sys.path[:0] = [
    str(p / "tools/hartlib/src") for p in Path(__file__).resolve().parents if (p / "tools/hartlib/src").is_dir()
][:1] or sys.exit(f"no tools/hartlib/src above {__file__}")
import hartlib.root  # noqa: E402

hartlib.root.use("factory/status", "factory/agent")
import headquarters  # noqa: E402

NOW = datetime(2026, 12, 17, 12, 0, tzinfo=headquarters.NY)


class ApiSpendLists(unittest.TestCase):
    def run_it(self, root: Path, rows: str) -> dict:
        ledger = root / "ledger.tsv"
        ledger.write_text("id\tagent\tstatus\tcost_usd\tturns\tseconds\n" + rows, encoding="utf-8")
        with patch.dict(os.environ, {"HART_API_BALANCE": str(root / "none.toml")}):
            return headquarters.api_spend(ledger, NOW)

    def test_total(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            rows = (
                "20261212-100000-a\tadvisor\tok\t4\t1\t1\n"
                "20261212-100100-b\ttool-fixer\tok\t3\t1\t1\n"
                "20261212-100200-c\tsite-builder\tok\t2\t1\t1\n"
                "20261212-100300-d\t\tok\t1.5\t1\t1\n"
                "20261212-100400-e\tmystery\tok\t0.5\t1\t1\n"
                "20261212-100500-nofolder\tdocs-keeper\tok\t1\t1\t1\n"
                "20261201-100000-old\tadvisor\tok\t70\t1\t1\n"
                "20261212-100600-nan\tadvisor\tok\tnan\t1\t1\n"
            )
            spend = self.run_it(root, rows)
            self.assertEqual(spend["spent"], 12.0)


class ApiLeft(unittest.TestCase):
    def test_reading_minus_ledger_spend_since_it(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            ledger = root / "ledger.tsv"
            ledger.write_text(
                "id\tagent\tstatus\tcost_usd\tturns\tseconds\n"
                "20261217-100000-before\ta\tok\t5\t1\t1\n"
                "20261217-110000-after\ta\tok\t1.5\t1\t1\n"
                "20261217-120500-future\ta\tok\t9\t1\t1\n",
                encoding="utf-8",
            )
            bal = root / "api-balance.toml"
            env = {"HART_API_BALANCE": str(bal)}
            with patch.dict(os.environ, env):
                self.assertNotIn("left", headquarters.api_spend(ledger, NOW))
                bal.write_text('balance = 60.29\nat = "2026-12-17T10:30"\n', encoding="utf-8")
                got = headquarters.api_spend(ledger, NOW)
                self.assertEqual(got["left"], 58.79)
                self.assertEqual(got["reading"], 60.29)
                self.assertTrue(got["estimate"])
                self.assertEqual(
                    got["read_at"], int(datetime(2026, 12, 17, 10, 30, tzinfo=headquarters.NY).timestamp())
                )
                bal.write_text('balance = 60.29\nat = "2026-12-18T10:30"\n', encoding="utf-8")
                self.assertNotIn("left", headquarters.api_spend(ledger, NOW))
                bal.write_text('balance = 60.29\nat = "2026-11-20T23:59"\n', encoding="utf-8")
                self.assertNotIn("left", headquarters.api_spend(ledger, NOW))
                bal.write_text('balance = "x"\nat = "2026-12-17T10:30"\n', encoding="utf-8")
                self.assertNotIn("left", headquarters.api_spend(ledger, NOW))

    def test_reading_holds_for_the_grant_month(self):
        # why: the Thursday 19:00 week reset does not drop it; the next grant, on the 21st, does
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            ledger = root / "ledger.tsv"
            ledger.write_text(
                "id\tagent\tstatus\tcost_usd\tturns\tseconds\n"
                "20261226-100000-a\ta\tok\t2\t1\t1\n"
                "20270108-100000-b\ta\tok\t3\t1\t1\n",
                encoding="utf-8",
            )
            bal = root / "api-balance.toml"
            bal.write_text('balance = 190\nat = "2026-12-25T21:26"\n', encoding="utf-8")
            with patch.dict(os.environ, {"HART_API_BALANCE": str(bal), "HART_API_SESSIONS": str(root / "s.tsv")}):
                last = datetime(2027, 1, 20, 23, 59, tzinfo=headquarters.NY)
                self.assertEqual(headquarters.api_spend(ledger, last)["left"], 185.0)
                new_grant = datetime(2027, 1, 21, 0, 0, tzinfo=headquarters.NY)
                self.assertNotIn("left", headquarters.api_spend(ledger, new_grant))


if __name__ == "__main__":
    unittest.main()
