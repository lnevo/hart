"""factory/ci/shards.py stale: the weights table is checked for age and for drift from measured runs."""

from __future__ import annotations

import datetime
import sys
import tempfile
import unittest
from pathlib import Path

sys.path[:0] = [
    str(p / "tools/hartlib/src") for p in Path(__file__).resolve().parents if (p / "tools/hartlib/src").is_dir()
][:1] or sys.exit(f"no tools/hartlib/src above {__file__}")
import hartlib.root  # noqa: E402

hartlib.root.use("factory/ci")
import shards  # noqa: E402

DAY = datetime.date(2026, 12, 19)


def log(**secs: int) -> str:
    return "".join(f"check shard 1/3: x\tUNKNOWN STEP\t2026-12-19T00:00:00Z --- {n} ({s}s)\n" for n, s in secs.items())


class Stale(unittest.TestCase):
    def table(self, header_day: str | None, **secs: int) -> Path:
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        path = Path(tmp.name) / "w.tsv"
        head = f"# generated: {header_day}\n" if header_day else ""
        path.write_text(head + "".join(f"{n}\t{s}\n" for n, s in secs.items()), encoding="utf-8")
        return path

    def test_a_fresh_table_matching_the_runs_is_current(self) -> None:
        path = self.table("2026-12-10", a=100, b=5)
        self.assertEqual([], shards.stale({"r1": log(a=110, b=7)}, DAY, path))

    def test_a_table_older_than_the_limit_is_stale(self) -> None:
        path = self.table("2026-10-01", a=100)
        found = shards.stale({}, DAY, path)
        self.assertEqual(1, len(found))
        self.assertIn("79 days ago", found[0])

    def test_a_table_without_a_date_is_stale(self) -> None:
        found = shards.stale({}, DAY, self.table(None, a=100))
        self.assertIn("no '# generated", found[0])

    def test_a_job_far_from_its_listed_seconds_is_named(self) -> None:
        path = self.table("2026-12-18", panels_tables=3, steady=50)
        found = shards.stale({"r1": log(panels_tables=215, steady=52)}, DAY, path)
        self.assertIn("panels_tables: table 3 s, measured 215 s", found[0])
        self.assertEqual(2, len(found))
        self.assertIn("1 job(s) off", found[1])

    def test_a_small_absolute_difference_is_not_drift(self) -> None:
        path = self.table("2026-12-18", quick=2)
        self.assertEqual([], shards.stale({"r1": log(quick=9)}, DAY, path))

    def test_a_job_missing_from_the_table_counts_as_the_default(self) -> None:
        path = self.table("2026-12-18", a=1)
        found = shards.stale({"r1": log(new_job=60)}, DAY, path)
        self.assertIn("new_job: table 3.5 s, measured 60 s", found[0])

    def test_the_written_table_carries_the_date_stale_reads(self) -> None:
        text = shards.weights_tsv({"r1": log(a=4)}, DAY)
        self.assertIn("# generated: 2026-12-19\n", text)
        path = self.table(None)
        path.write_text(text, encoding="utf-8")
        self.assertEqual([], shards.stale({}, DAY, path))

    def test_the_committed_table_has_a_date(self) -> None:
        self.assertRegex(shards.WEIGHTS.read_text(encoding="utf-8"), shards.GENERATED)


if __name__ == "__main__":
    unittest.main()
