# why: the Sessions table's rows (factory/status/sessions.py): latest reading, cleared sessions, stale readings, names
import json
import sys
import tempfile
import unittest
from datetime import datetime, timedelta, UTC
from pathlib import Path

sys.path[:0] = [
    str(p / "tools/hartlib/src") for p in Path(__file__).resolve().parents if (p / "tools/hartlib/src").is_dir()
][:1] or sys.exit(f"no tools/hartlib/src above {__file__}")
import hartlib.root  # noqa: E402

hartlib.root.use("factory/status", "factory/agent")
import sessions  # noqa: E402

NOW = datetime(2026, 12, 14, 14, 0, tzinfo=UTC)


def ev(sid: str, ago_min: int, pct: int, lineage: list[str] | None = None, projects: list[str] | None = None) -> dict:
    at = (NOW - timedelta(minutes=ago_min)).isoformat()
    return {
        "at": at,
        "kind": "context",
        "session": sid,
        "lineage": lineage or [],
        "projects": projects or [],
        "context": pct,
    }


class SessionRows(unittest.TestCase):
    def test_latest_reading_per_session(self) -> None:
        rows = sessions.build([ev("aaaaaaaa1", 30, 40), ev("aaaaaaaa1", 5, 55)], NOW, {}, None)
        self.assertEqual([(r["context"], r["name"]) for r in rows], [(55, "untitled")])

    def test_cleared_session_is_dropped(self) -> None:
        rows = sessions.build([ev("old", 20, 80), ev("new", 5, 3, lineage=["old"])], NOW, {}, None)
        self.assertEqual([r["session"] for r in rows], ["new"])

    def test_old_id_newer_than_the_clear_stays(self) -> None:
        rows = sessions.build([ev("new", 20, 3, lineage=["old"]), ev("old", 5, 80)], NOW, {}, None)
        self.assertEqual({r["session"] for r in rows}, {"old", "new"})

    def test_stale_reading_is_dropped(self) -> None:
        rows = sessions.build([ev("a", 121, 10), ev("b", 119, 10)], NOW, {}, None)
        self.assertEqual([r["session"] for r in rows], ["b"])

    def test_name_through_lineage_and_projects(self) -> None:
        rows = sessions.build(
            [ev("new", 5, 71, lineage=["old"], projects=["clear-session"])], NOW, {"old": "hart-88"}, None
        )
        self.assertEqual(rows[0]["name"], "hart-88")
        self.assertEqual(rows[0]["projects"], ["clear-session"])

    def test_a_session_whose_process_ended_is_dropped(self) -> None:
        evs = [ev("gone", 5, 7), ev("here", 5, 40), ev("new", 5, 3, lineage=["old"])]
        rows = sessions.build(evs, NOW, {}, {"here": 1, "old": 2})  # why: running_sessions keys ids and lineage
        self.assertEqual({r["session"] for r in rows}, {"here", "new"})

    def test_bad_events_are_skipped(self) -> None:
        bad = [{**ev("a", 5, 10), "context": 101}, {**ev("b", 5, 10), "context": True}, {**ev("c", 5, 10), "at": "x"}]
        self.assertEqual(sessions.build(bad, NOW, {}, None), [])

    def test_name_order_title_then_short_name_never_the_summary(self) -> None:
        with tempfile.TemporaryDirectory() as d:
            reg, titles = Path(d, "reg"), Path(d, "titles")
            reg.mkdir()
            titles.mkdir()
            for pid, sid, name in ((1, "s1", "hart-10"), (2, "s2", "Scoring split for areas"), (3, "s3", "hart-88")):
                reg.joinpath(f"{pid}.json").write_text(json.dumps({"pid": pid, "name": name, "sessionId": sid}))
            titles.joinpath("a.json").write_text(json.dumps({"title": "Dispatcher", "session": "s1", "pid": 1}))
            titles.joinpath("b.json").write_text(json.dumps({"title": "Tab", "session": "s2", "pid": 2, "name": "x"}))
            known = sessions.names(reg, titles)
            self.assertEqual(known, {"s1": "Dispatcher", "s2": "Tab", "s3": "hart-88"})
            reg.joinpath("2.json").write_text(json.dumps({"pid": 2, "name": "Scoring split", "sessionId": "s4"}))
            titles.joinpath("b.json").unlink()
            self.assertNotIn("s4", sessions.names(reg, titles))
            rows = sessions.build([ev("s4aaaaaaaa", 5, 10)], NOW, sessions.names(reg, titles), None)
            self.assertEqual(rows[0]["name"], "untitled")


if __name__ == "__main__":
    unittest.main()
