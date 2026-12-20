from __future__ import annotations

import json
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
import api_spend  # noqa: E402
import headquarters  # noqa: E402

NOW = datetime(2026, 12, 17, 12, 0, tzinfo=headquarters.NY)


def job(root: Path, name: str, text: str | None) -> None:
    (root / name).mkdir()
    if text is not None:
        (root / name / "log.jsonl").write_text(text, encoding="utf-8")


class ApiSpendLists(unittest.TestCase):
    def run_it(self, root: Path, rows: str) -> dict:
        ledger = root / "ledger.tsv"
        ledger.write_text("id\tagent\tstatus\tcost_usd\tturns\tseconds\n" + rows, encoding="utf-8")
        with patch.dict(os.environ, {"HART_API_JOBS_DIR": str(root), "HART_API_BALANCE": str(root / "none.toml")}):
            return headquarters.api_spend(ledger, NOW)

    def test_an_id_that_climbs_out_of_the_folder_and_a_nested_log_are_safe(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            outside = root / "outside"
            outside.mkdir()
            (outside / "log.jsonl").write_text('{"model":"claude-opus-5"}\n')
            jobs = root / "jobs"
            jobs.mkdir()
            job(jobs, "20261217-110000-deep", "[" * 60000 + "\n")
            got = self.run_it(
                jobs,
                "20261217-120000/../../outside\tadvisor\tok\t1.0\t1\t1\n20261217-110000-deep\tadvisor\tok\t2.0\t1\t1\n",
            )
        self.assertEqual(got["by_model"], [{"name": "unknown", "spent": 3.0}])

    def test_departments_models_and_total(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            job(root, "20261212-100000-a", '{"type":"system"}\n{"model":"claude-opus-4-7"}\n')
            job(root, "20261212-100100-b", '{"model":"claude-sonnet-5-5"}\n')
            job(root, "20261212-100200-c", '{"model":"claude-fable-1"}\n')
            job(root, "20261212-100300-d", '{"model":"gpt-x"}\n')
            job(root, "20261212-100400-e", "{}\n")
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
            self.assertEqual(
                spend["by_department"],
                [
                    {"name": "Engineering", "spent": 3.0, "budget": 90},
                    {"name": "Safety and Training", "spent": 0.0, "budget": 40},
                    {"name": "Reviews", "spent": 4.0, "budget": 40},
                    {"name": "Pages and HQ", "spent": 3.0, "budget": 20},
                    {"name": "Reserve", "spent": 0.0, "budget": 10},
                    {"name": "unknown", "spent": 2.0, "budget": 0},
                ],
            )
            self.assertEqual(
                spend["by_model"],
                [
                    {"name": "opus", "spent": 4.0},
                    {"name": "sonnet", "spent": 3.0},
                    {"name": "fable", "spent": 2.0},
                    {"name": "other", "spent": 1.5},
                    {"name": "unknown", "spent": 1.5},
                ],
            )
            for key in ("by_department", "by_model"):
                self.assertAlmostEqual(sum(r["spent"] for r in spend[key]), spend["spent"])

    def test_no_unknown_row_without_spend(self):
        with tempfile.TemporaryDirectory() as tmp:
            spend = self.run_it(Path(tmp), "20261212-100000-a\tadvisor\tok\t1\t1\t1\n")
            self.assertEqual([r["name"] for r in spend["by_department"]][-1], "Reserve")
            self.assertEqual(spend["by_model"], [{"name": "unknown", "spent": 1.0}])

    def test_first_line_scan_stops_at_bound(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            filler = json.dumps({"pad": "x" * 100}) + "\n"
            late = filler * (api_spend.SCAN_BYTES // len(filler) + 5) + '{"model":"claude-opus-4-7"}\n'
            job(root, "early", filler + '{"model":"claude-sonnet-5-5"}\n' + late)
            job(root, "late", late)
            self.assertEqual(api_spend.model_of(root / "early"), "sonnet")
            self.assertEqual(api_spend.model_of(root / "late"), "unknown")
            self.assertEqual(api_spend.model_of(root / "none"), "unknown")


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
            env = {"HART_API_JOBS_DIR": str(root), "HART_API_BALANCE": str(bal)}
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
                bal.write_text('balance = 60.29\nat = "2026-12-09T10:30"\n', encoding="utf-8")
                self.assertNotIn("left", headquarters.api_spend(ledger, NOW))
                bal.write_text('balance = "x"\nat = "2026-12-17T10:30"\n', encoding="utf-8")
                self.assertNotIn("left", headquarters.api_spend(ledger, NOW))


if __name__ == "__main__":
    unittest.main()
