# why: the GM page's Up next order (factory/status/up_next.py) and the Sessions rows' no-reading case (lane L12 of gm-pages)
import os
import sys
import tempfile
import unittest
import unittest.mock
from datetime import date, datetime, UTC
from pathlib import Path

sys.path[:0] = [
    str(p / "tools/hartlib/src") for p in Path(__file__).resolve().parents if (p / "tools/hartlib/src").is_dir()
][:1] or sys.exit(f"no tools/hartlib/src above {__file__}")
import hartlib.root  # noqa: E402

hartlib.root.use("factory/status", "factory/agent")
import events  # noqa: E402
import lanes  # noqa: E402
import sessions  # noqa: E402
import up_next  # noqa: E402

NOW = datetime(2026, 12, 19, 12, 0, tzinfo=UTC)


def lane(
    lid: str, eta_at: str = "", prio: int | None = None, status: str = "running", prs: list[int] | None = None
) -> dict:
    return {
        "id": lid,
        "status": status,
        "eta": eta_at[11:],
        "eta_at": eta_at,
        "prio": prio,
        "prs": prs or [],
        "what": lid,
    }


def ids(projects: list[dict], prs: list[dict] | None = None) -> list[str]:
    return [r["lane"] for r in up_next.build(projects, prs or [])]


PAGE_TEXT = """## Lanes

| Lane | What | Starts after | State |
|---|---|---|---|
| Z1 | one | | Running |
| B2 | two | Z1 | Queued |
| B3 | three | | Queued, after B9; split from Z1 |
| B4 | four | Z1, B3 | Queued |
| B5 | five | the owner's go | Queued |
| B9 | nine | | Queued |
"""


class UpNext(unittest.TestCase):
    def rows(self, first: dict) -> list[dict]:
        begun = lane("Z1-2") | {"started": "2026-12-19T09:00:00+00:00"} | first
        lanes = [begun, *(lane(i, status="queued") for i in ("X9", "B5", "B4", "B3", "B2"))]
        projects = [{"id": i, "status": "running", "lanes": lanes} for i in ("b", "a")]
        return up_next.build(projects, [], dict.fromkeys("ab", PAGE_TEXT), NOW)

    def test_rows_go_by_project_then_the_pages_order_with_a_part_at_its_row(self) -> None:
        want = list(enumerate(["Z1-2", "B2", "B3", "B4", "B5", "X9"]))
        got = [(r["project"], r["order"], r["lane"]) for r in self.rows({})]
        self.assertEqual(got, [(p, n, lid) for p in "ab" for n, lid in want])

    def test_a_start_is_a_time_or_what_the_lane_waits_for_and_never_now(self) -> None:
        soon, past = "2026-12-19T15:00:00+00:00", "2026-12-19T11:00:00+00:00"
        for first, b2 in (
            ({}, ("", "after Z1")),
            ({"id": "Z1", "eta_at": soon}, (soon, "")),
            ({"id": "Z1", "eta_at": past}, ("", "after Z1")),
            ({"id": "Z1", "status": "merged"}, ("", "start not known")),
        ):
            with self.subTest(first=first):
                got = {r["lane"]: (r["start_at"], r["start_text"]) for r in self.rows(first) if r["project"] == "a"}
                self.assertEqual(got["B2"], b2)
                self.assertEqual((got["B3"], got["B5"]), (("", "after B9"), ("", "start not known")))
                self.assertEqual(got["B4"], ("", "after B3" if first.get("status") else "after Z1, B3"))
                self.assertEqual(got.get("Z1-2", ("2026-12-19T09:00:00+00:00", "")), ("2026-12-19T09:00:00+00:00", ""))

    def test_finished_lanes_and_idle_projects_are_left_out(self) -> None:
        projects = [
            {"id": "a", "status": "running", "lanes": [lane("m", status="merged"), lane("q", status="queued")]},
            {"id": "b", "status": "done", "lanes": [lane("z")]},
        ]
        self.assertEqual(ids(projects), ["q"])

    def test_link_is_the_open_pr_else_the_ledger(self) -> None:
        projects = [{"id": "a", "status": "running", "lanes": [lane("w", prs=[7], status="review"), lane("v")]}]
        rows = {r["lane"]: r["url"] for r in up_next.build(projects, [{"number": 7, "url": "https://example/pr/7"}])}
        self.assertEqual(rows, {"w": "https://example/pr/7", "v": up_next.PAGE})


class PrioNote(unittest.TestCase):
    def test_prio_is_logged_as_a_number_for_one_lane(self) -> None:
        with tempfile.TemporaryDirectory() as tmp, unittest.mock.patch.dict(os.environ, {"HART_EVENTS_DIR": tmp}):
            got = lanes.post_note(lanes.Note("", "process-reset", "P-L1", prio="2"))
            self.assertEqual(got, ["noted process-reset P-L1: PRIO 2"])
            self.assertEqual(
                [(e["lane"], e["prio"]) for e in events.read(date(2000, 1, 1), Path(tmp), ("note",))], [("P-L1", 2)]
            )
            for note in (lanes.Note("", "process-reset", "P-L1", prio="first"), lanes.Note("", "", "", prio="1")):
                self.assertRaises(lanes.LaneError, lanes.post_note, note)


class NoReading(unittest.TestCase):
    def test_running_session_without_a_reading_has_null_context(self) -> None:
        rows = sessions.build([], NOW, {"sid1": "Superintendent"}, {"sid1": 1})
        self.assertEqual([(r["name"], r["context"], r["at"]) for r in rows], [("Superintendent", None, "")])


if __name__ == "__main__":
    unittest.main()
