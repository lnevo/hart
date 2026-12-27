# why: an owner-decision ask or answer names a free-text lane and must not open a lane on the status portal
import sys
import unittest
from datetime import datetime, timezone
from pathlib import Path

sys.path[:0] = [
    str(p / "tools/hartlib/src") for p in Path(__file__).resolve().parents if (p / "tools/hartlib/src").is_dir()
][:1] or sys.exit(f"no tools/hartlib/src above {__file__}")
import hartlib.root  # noqa: E402

hartlib.root.use("factory/status", "factory/agent", "factory/audit/tests")
import reconcile  # noqa: E402
from test_status_job_lanes import job, projects  # noqa: E402

NOW = datetime(2026, 12, 14, 12, 0, tzinfo=timezone.utc)


def ev(kind: str, lane: str, minute: int, **fields) -> dict:
    return {
        "at": f"2026-12-14T11:{minute:02d}:00+00:00",
        "kind": kind,
        "project": "unowned",
        "lane": lane,
        "branch": "main",
        **fields,
    }


class OwnerAskLanes(unittest.TestCase):
    def test_ask_and_answer_open_no_lane(self) -> None:
        evs = [ev("ask", "X-free", 1, project="p"), ev("answer", "X-free", 2, project="p")]
        p = projects([], {"p": "# P\n\nStatus: active\n"}, evs=evs)["p"]
        self.assertEqual(([e["kind"] for e in p.timeline], p.lanes), (["ask", "answer"], []))
        no_page = [ev("ask", "X-free", 1), ev("answer", "X-free", 2)]
        other = projects([], {}, [job("7")], no_page)["unowned"]
        self.assertEqual((other.title, other.timeline, [ln.id for ln in other.lanes]), ("Other", no_page, ["U-7"]))

    def test_ask_leaves_an_existing_lane_status(self) -> None:
        found = projects([], {}, [job("7")], [ev("ask", "U-7", 5, text="q")])
        self.assertEqual({ln.id: ln.status for ln in found["unowned"].lanes}, {"U-7": "running"})

    def test_reconcile_opens_no_draft_for_an_ask(self) -> None:
        rp = reconcile.replay([ev("ask", "X-free", 1)], NOW)
        self.assertEqual(rp.drafts, {})


if __name__ == "__main__":
    unittest.main()
