# why: a session's automatic summary is never its name on the public page (factory/status/sessions.py)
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


class SessionRows(unittest.TestCase):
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
            at = (NOW - timedelta(minutes=5)).isoformat()
            event = {"at": at, "kind": "context", "session": "s4aaaaaaaa", "context": 10}
            rows = sessions.build([event], NOW, sessions.names(reg, titles), None)
            self.assertEqual(rows[0]["name"], "untitled")


if __name__ == "__main__":
    unittest.main()
