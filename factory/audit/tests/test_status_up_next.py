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


class UpNext(unittest.TestCase):
    def test_prio_then_eta_then_unranked_last(self) -> None:
        lanes = [
            lane("none-early", "2026-12-19 09:00"),
            lane("p2-late", "2026-12-19 15:00", 2),
            lane("p2-early", "2026-12-19 10:00", 2),
            lane("p1-late", "2026-12-19 18:00", 1),
            lane("none-noeta"),
            lane("p3-noeta", prio=3),
        ]
        got = ids([{"id": "x", "status": "running", "lanes": lanes}])
        self.assertEqual(got, ["p1-late", "p2-early", "p2-late", "p3-noeta", "none-early", "none-noeta"])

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
