from __future__ import annotations

import sys
import unittest
from datetime import datetime, timedelta, timezone
from pathlib import Path
from typing import Any

sys.path[:0] = [
    str(p / "tools/hartlib/src") for p in Path(__file__).resolve().parents if (p / "tools/hartlib/src").is_dir()
][:1] or sys.exit(f"no tools/hartlib/src above {__file__}")
import hartlib.root  # noqa: E402

hartlib.root.use("factory/status", "factory/agent")
import lane_waits  # noqa: E402
import work  # noqa: E402

TZ = timezone(timedelta(hours=-5))
NOW = datetime(2026, 12, 11, 15, 0, tzinfo=TZ)
PAGE = """## Lanes

| Lane | Work | Starts after | State |
|---|---|---|---|
| H0 Drift | first | this page | done |
| H1 | second | H0 | planned |
| H2 | third | H1, H9 | planned |
| H3 | fourth | Z7 | planned |
| H4 | fifth | H1 | planned |
"""


def lane(lid: str, status: str, **kw: Any) -> dict[str, Any]:
    return {"id": lid, "status": status, "prs": [], "started": "", "updated": "", "eta_at": "", **kw}


def run(lanes: list[dict[str, Any]]) -> dict[str, Any]:
    starts = {"p": work.lane_cells(PAGE, work.STARTS_COLUMNS)}
    return lane_waits.annotate([{"id": "p", "lanes": lanes}], [], starts, NOW)[0]


class StartsAfterColumn(unittest.TestCase):
    def test_reads_the_column(self) -> None:
        cells = work.lane_cells(PAGE, work.STARTS_COLUMNS)
        self.assertEqual(cells["H2"], "H1, H9")
        self.assertEqual(work.lane_whats(PAGE)["H1"], "second")

    def test_page_without_the_column(self) -> None:
        self.assertEqual(work.lane_cells("| Lane | Work |\n|---|---|\n| A | x |\n", work.STARTS_COLUMNS), {})


class PlannedStart(unittest.TestCase):
    def test_real_start_kept(self) -> None:
        got = run([lane("H1", "running", started="2026-12-11T10:00:00-05:00")])["lanes"][0]
        self.assertNotIn("planned_start", got)
        self.assertEqual(got["started"], "2026-12-11T10:00:00-05:00")

    def test_planned_lane_starts_at_the_eta_of_the_lane_it_follows(self) -> None:
        first = lane("H1", "running", started="2026-12-11T10:00:00-05:00", eta_at="2026-12-11T17:00:00-05:00")
        p = run([first, lane("H4", "queued")])
        by = {ln["id"]: ln for ln in p["lanes"]}
        self.assertEqual(by["H4"]["planned_start"], "2026-12-11T17:00:00-05:00")
        self.assertEqual(by["H4"]["started"], "")

    def test_latest_of_several_lanes_and_unknown_ones_ignored(self) -> None:
        p = run([lane("H1", "running", eta_at="2026-12-11T17:00:00-05:00"), lane("H2", "queued")])
        self.assertEqual({ln["id"]: ln for ln in p["lanes"]}["H2"]["planned_start"], "2026-12-11T17:00:00-05:00")

    def test_unknown_lane_falls_back_to_now(self) -> None:
        p = run([lane("H3", "queued")])
        self.assertEqual(p["lanes"][0]["planned_start"], NOW.isoformat(timespec="seconds"))

    def test_lane_with_a_pr_or_start_is_not_planned(self) -> None:
        p = run([lane("H3", "queued", prs=[5])])
        self.assertNotIn("planned_start", p["lanes"][0])


class MergedSpan(unittest.TestCase):
    def test_merged_lanes_make_one_summary(self) -> None:
        p = run(
            [
                lane("H0", "merged", started="2026-12-10T09:00:00-05:00", updated="2026-12-10T12:00:00-05:00"),
                lane("H1", "done", started="2026-12-10T11:00:00-05:00", updated="2026-12-11T08:00:00-05:00"),
                lane("H2", "running", started="2026-12-11T09:00:00-05:00"),
            ]
        )
        self.assertEqual(
            p["merged_span"], {"n": 2, "start": "2026-12-10T09:00:00-05:00", "end": "2026-12-11T08:00:00-05:00"}
        )

    def test_no_merged_lanes(self) -> None:
        self.assertEqual(run([lane("H1", "running")])["merged_span"], {"n": 0, "start": "", "end": ""})


if __name__ == "__main__":
    unittest.main()
