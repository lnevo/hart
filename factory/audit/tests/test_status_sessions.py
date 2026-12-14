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
        rows = sessions.build([ev("aaaaaaaa1", 30, 40), ev("aaaaaaaa1", 5, 55)], NOW, {})
        self.assertEqual([(r["context"], r["name"]) for r in rows], [(55, "aaaaaaaa")])

    def test_cleared_session_is_dropped(self) -> None:
        rows = sessions.build([ev("old", 20, 80), ev("new", 5, 3, lineage=["old"])], NOW, {})
        self.assertEqual([r["session"] for r in rows], ["new"])

    def test_old_id_newer_than_the_clear_stays(self) -> None:
        rows = sessions.build([ev("new", 20, 3, lineage=["old"]), ev("old", 5, 80)], NOW, {})
        self.assertEqual({r["session"] for r in rows}, {"old", "new"})

    def test_stale_reading_is_dropped(self) -> None:
        rows = sessions.build([ev("a", 121, 10), ev("b", 119, 10)], NOW, {})
        self.assertEqual([r["session"] for r in rows], ["b"])

    def test_name_through_lineage_and_projects(self) -> None:
        rows = sessions.build([ev("new", 5, 71, lineage=["old"], projects=["clear-session"])], NOW, {"old": "hart-88"})
        self.assertEqual(rows[0]["name"], "hart-88")
        self.assertEqual(rows[0]["projects"], ["clear-session"])

    def test_bad_events_are_skipped(self) -> None:
        bad = [{**ev("a", 5, 10), "context": 101}, {**ev("b", 5, 10), "context": True}, {**ev("c", 5, 10), "at": "x"}]
        self.assertEqual(sessions.build(bad, NOW, {}), [])

    def test_names_read_registry_then_titles(self) -> None:
        with tempfile.TemporaryDirectory() as d:
            reg, titles = Path(d, "reg"), Path(d, "titles")
            reg.mkdir()
            titles.mkdir()
            reg.joinpath("1.json").write_text(json.dumps({"pid": 1, "name": "hart-10", "sessionId": "s1"}))
            titles.joinpath("a.json").write_text(json.dumps({"title": "T", "session": "s1", "pid": 1, "name": "x"}))
            titles.joinpath("b.json").write_text(json.dumps({"title": "Tab", "session": "s2", "pid": 2}))
            self.assertEqual(sessions.names(reg, titles), {"s1": "hart-10", "s2": "Tab"})


if __name__ == "__main__":
    unittest.main()
