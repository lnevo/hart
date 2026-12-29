from __future__ import annotations

import io
import json
import os
import sys
import tempfile
import unittest
from datetime import datetime, timedelta
from pathlib import Path
from typing import Any
from unittest import mock

sys.path[:0] = [
    str(p / "tools/hartlib/src") for p in Path(__file__).resolve().parents if (p / "tools/hartlib/src").is_dir()
][:1] or sys.exit(f"no tools/hartlib/src above {__file__}")
import hartlib.root  # noqa: E402

hartlib.root.use("factory/agent", "factory/repo")
import events  # noqa: E402
import lanes  # noqa: E402
import lead_takeover  # noqa: E402
import session_line  # noqa: E402
import session_registry  # noqa: E402
import tab_title  # noqa: E402

NOW = datetime(2026, 12, 14, 4, 0).astimezone()
PAGE = "# Naming\n\nStatus: active\nLead: hart-43, since 2026-12-13 19:20\n\nGoal: x.\n"


class Base(unittest.TestCase):
    def setUp(self) -> None:
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root = Path(os.path.realpath(tmp.name))
        self.titles, self.registry = self.root / "titles", self.root / "sessions"
        self.registry.mkdir()
        self.me, self.other = os.getpid(), os.getppid()
        self.entry(self.me, "hart-12", "cc55ab76-me")
        self.entry(self.other, "hart-30", "0badf00d-other")
        env = {
            "HART_TITLES_DIR": str(self.titles),
            "HART_SESSIONS_DIR": str(self.registry),
            "HART_EVENTS_DIR": str(self.root / "events"),
            "CLAUDE_PID": str(self.me),
            "CLAUDE_CODE_SESSION_ID": "cc55ab76-me",
        }
        patch = mock.patch.dict(os.environ, env)
        patch.start()  # why: never touch this machine's real title records, registry or events
        self.addCleanup(patch.stop)

    def entry(self, pid: int, name: str, sid: str) -> None:
        (self.registry / f"{pid}.json").write_text(json.dumps({"pid": pid, "name": name, "sessionId": sid}))

    def claim(self, title: str, pid: int, sid: str) -> None:
        env = {"CLAUDE_PID": str(pid), "CLAUDE_CODE_SESSION_ID": sid, "HART_TITLES_DIR": str(self.titles)}
        tab_title.claim(title, env, self.registry)


class StartLine(Base):
    def project(self, lead: str) -> Path:
        pages = self.root / "project" / "wiki" / "projects"
        pages.mkdir(parents=True)
        (pages / "naming.md").write_text(PAGE.replace("hart-43", lead))
        return pages.parents[1]

    def test_the_title_comes_first_with_the_listagents_name_beside_it(self) -> None:
        self.claim("naming lead", self.me, "cc55ab76-me")
        got = session_line.line("cc55ab76-me", self.project("naming lead"), None, self.registry, self.titles)
        self.assertTrue(
            got.startswith("This session: naming lead [cc55ab76] (ListAgents name hart-12), lead of naming")
        )
        self.assertNotIn("make tab TITLE", got)

    def test_with_no_title_the_name_is_shown_with_the_advice_to_set_one(self) -> None:
        got = session_line.line("cc55ab76-me", self.project("hart-12"), None, self.registry, self.titles)
        self.assertTrue(got.startswith("This session: hart-12 [cc55ab76], lead of naming ("), got)
        self.assertIn('make tab TITLE="..."', got)
        self.assertIn("/exit and a restart (/clear is not enough)", got)

    def test_a_clear_forgets_the_old_title(self) -> None:
        self.claim("naming lead", self.me, "cc55ab76-me")
        log = {"HART_SESSION_EVENTS": str(self.root / "log")}
        with mock.patch.object(tab_title, "set_title"):
            session_line.started("new-id", "clear", {**os.environ, **log}, self.registry)
        self.assertEqual("", session_registry.find("").title)


class LeadLine(Base):
    def run_takeover(self, title: str) -> str:
        (self.root / "wiki/projects").mkdir(parents=True)
        page = self.root / "wiki/projects/naming.md"
        page.write_text(PAGE)
        change = lanes.Takeover("naming", "hart-12", NOW, "cc55ab76-me", title)
        with (
            mock.patch.object(lead_takeover, "is_main_checkout", return_value=False),
            mock.patch.object(lead_takeover.home_projects, "write", return_value=False),
        ):
            lanes.takeover(change, self.root, [])
        return page.read_text()

    def logged(self) -> list[dict[str, Any]]:
        return list(events.read(NOW.date() - timedelta(days=1), self.root / "events"))

    def test_the_lead_line_holds_the_title_and_the_event_keeps_the_name_and_id(self) -> None:
        text = self.run_takeover("naming lead")
        self.assertIn("\nLead: naming lead, since 2026-12-14 04:00\n", text)
        ev = self.logged()[0]
        self.assertEqual((ev["name"], ev["title"], ev["session"]), ("hart-12", "naming lead", "cc55ab76-me"))

    def test_a_title_with_a_comma_falls_back_to_the_name(self) -> None:
        self.assertIn("\nLead: hart-12, since ", self.run_takeover("naming, lead"))

    def takeover_main(self) -> mock.Mock:
        with (
            mock.patch.object(lanes, "takeover", return_value=[]) as took,
            mock.patch.object(lanes, "require_project", side_effect=str),
            mock.patch.object(tab_title, "set_title") as titled,
            mock.patch.object(sys, "stdout", io.StringIO()),
        ):
            self.assertEqual(lanes.main(["takeover", "naming"]), 0)
        self.titled = titled
        return took

    def test_make_takeover_keeps_the_name_a_named_session_has_as_its_title(self) -> None:
        took = self.takeover_main()
        self.assertEqual("hart-12", took.call_args.args[0].title)
        self.assertEqual(("hart-12",), self.titled.call_args.args)
        self.assertEqual("hart-12", lanes.lead_title("naming", "hart-12"))

    def test_make_takeover_numbers_a_name_another_running_session_holds_as_its_title(self) -> None:
        self.claim("hart-12", self.other, "0badf00d-other")
        self.assertEqual("hart-12 2", lanes.lead_title("naming", "hart-12"))
        took = self.takeover_main()
        self.assertEqual("hart-12 2", took.call_args.args[0].title)
        self.assertEqual(("hart-12 2",), self.titled.call_args.args)

    def test_make_takeover_gives_a_session_with_no_name_the_numbered_slug_lead_title(self) -> None:
        self.claim("naming lead", self.other, "0badf00d-other")
        (self.registry / f"{self.me}.json").write_text(json.dumps({"pid": self.me, "sessionId": "cc55ab76-me"}))
        self.assertEqual("naming lead 2", lanes.lead_title("naming", ""))
        with mock.patch.object(lanes, "lead_name", return_value=""):
            took = self.takeover_main()
        self.assertEqual("naming lead 2", took.call_args.args[0].title)
        self.assertEqual(("naming lead 2",), self.titled.call_args.args)
        self.assertEqual("naming lead 2", session_registry.find("").title)


class LeadsLine(Base):
    def test_a_lead_named_by_listagents_name_shows_its_title_and_ref(self) -> None:
        self.claim("naming lead", self.other, "0badf00d-other")
        live = tab_title.live_records(self.titles, self.registry)
        self.assertEqual("naming lead [0badf00d]", tab_title.label("hart-30", True, live))
        self.assertEqual("naming lead [0badf00d]", tab_title.label("naming lead", True, live))
        self.assertEqual("hart-43", tab_title.label("hart-43", True, live))

    def test_a_rename_after_make_tab_is_read_from_the_registry(self) -> None:
        self.claim("naming lead", self.other, "0badf00d-other")
        self.entry(self.other, "renamed", "0badf00d-other")
        live = tab_title.live_records(self.titles, self.registry)
        self.assertEqual("naming lead", tab_title.label("renamed", records=live))


if __name__ == "__main__":
    unittest.main()
