from __future__ import annotations

import json
import shutil
import subprocess
import sys
import unittest
from pathlib import Path
from typing import Any
from unittest import mock

sys.path[:0] = [
    str(p / "tools/hartlib/src") for p in Path(__file__).resolve().parents if (p / "tools/hartlib/src").is_dir()
][:1] or sys.exit(f"no tools/hartlib/src above {__file__}")
import hartlib.root  # noqa: E402

hartlib.root.use("factory/status", "factory/agent", "factory/audit/tests")
import lane_eta  # noqa: E402
import lanes  # noqa: E402
import lead_context  # noqa: E402
import work  # noqa: E402
from test_status_job_lanes import projects  # noqa: E402


def note(minute: int, **fields: Any) -> dict[str, Any]:
    return {"at": f"2026-12-11T12:{minute:02}:00-05:00", "kind": "note", "project": "p", **fields}


class ContextArgument(unittest.TestCase):
    def test_a_percent_from_0_to_100_is_an_integer(self) -> None:
        self.assertEqual([lanes.parse_context(x) for x in ("0", "42", " 100 ")], [0, 42, 100])
        self.assertIsNone(lanes.parse_context(""))

    def test_anything_else_is_refused(self) -> None:
        for bad in ("101", "-1", "abc", "4.5", "50%"):
            with self.subTest(bad), self.assertRaises(lanes.LaneError):
                lanes.parse_context(bad)

    def test_a_note_stores_the_percent_and_may_have_no_text(self) -> None:
        with (
            mock.patch.object(lanes.events, "append") as app,
            mock.patch.object(lanes, "require_project", return_value="p"),
        ):
            out = lanes.post_note(lanes.Note("", "p", "", "", "", "", "42"))
        self.assertEqual(app.call_args.kwargs["context"], 42)
        self.assertIn("context 42%", out[0])

    def test_a_context_note_with_no_project_is_refused(self) -> None:
        with self.assertRaises(lanes.LaneError):
            lanes.post_note(lanes.Note("", "", "", "", "", "", "42"))

    def test_a_note_with_no_text_and_no_context_is_refused(self) -> None:
        with self.assertRaises(lanes.LaneError):
            lanes.post_note(lanes.Note(""))

    def test_an_eta_only_or_blocked_only_note_is_accepted(self) -> None:
        for fields in (("", "p", "", "14:00", "", "", ""), ("", "p", "", "", "waits on owner", "", "")):
            with (
                self.subTest(fields),
                mock.patch.object(lanes.events, "append") as app,
                mock.patch.object(lanes, "require_project", return_value="p"),
            ):
                lanes.post_note(lanes.Note(*fields))
            app.assert_called_once()


class EtaText(unittest.TestCase):
    def test_lanes_reads_eta_text_through_lane_eta(self) -> None:
        self.assertIs(lanes.eta_ok, lane_eta.eta_ok)
        self.assertTrue(lane_eta.eta_ok("Thu 14:00"))
        self.assertFalse(lane_eta.eta_ok("25:00"))
        self.assertEqual(lane_eta.eta_at("bad", "2026-12-11T12:00:00-05:00"), "")


class NewestPerProject(unittest.TestCase):
    PAGE = {"p": "# P\n\nStatus: active\n", "q": "# Q\n\nStatus: active\n"}

    def projects(self, evs: list[dict[str, Any]]) -> dict[str, work.Project]:
        return projects([], self.PAGE, evs=evs)

    def test_the_newest_value_and_its_time_are_kept(self) -> None:
        got = self.projects([note(10, context=30), note(40, context=55), note(20, context=99), note(50, text="x")])["p"]
        self.assertEqual((got.lead_context, got.lead_context_at), (55, "2026-12-11T12:40:00-05:00"))

    def test_a_takeover_clears_the_old_leads_reading(self) -> None:
        takeover = {"at": "2026-12-11T12:30:00-05:00", "kind": "coordinator", "project": "p", "name": "new"}
        got = self.projects([note(10, context=78), takeover])["p"]
        self.assertIsNone(got.lead_context)
        got = self.projects([note(10, context=78), takeover, note(40, context=20)])["p"]
        self.assertEqual(got.lead_context, 20)

    def test_a_project_with_no_context_note_has_none(self) -> None:
        got = self.projects([note(10, text="x"), note(11, context="oops")])["p"]
        self.assertEqual((got.lead_context, got.lead_context_at), (None, ""))
        self.assertIsNone(self.projects([])["q"].lead_context)


class NoteContext(unittest.TestCase):
    def test_out_of_range_and_older_events_leave_the_reading(self) -> None:
        p = work.Project(id="p", title="P", status="running", page="wiki/projects/p.md")
        lead_context.note_context(p, note(30, context=40))
        for ev in (note(40, context=101), note(41, context=True), note(20, context=10)):
            lead_context.note_context(p, ev)
        self.assertEqual((p.lead_context, p.lead_context_at), (40, "2026-12-11T12:30:00-05:00"))


@unittest.skipUnless(shutil.which("node"), "node not installed")
class Gauge(unittest.TestCase):
    def gauge(self, pct: Any, at: str) -> str:
        js = (hartlib.root.REPO_ROOT / "factory/status/site/work/projects.js").read_text()
        p = {"lead_context": pct, "lead_context_at": at}
        script = (
            "global.window={};global.Portal={esc:String,short:String,hm:String,ms:Date.parse,when:String,REPO:'',out:()=>''};"
            + js
            + f";console.log(JSON.stringify(window.Work.contextGauge({json.dumps(p)},'2026-12-11T12:00:00-05:00')))"
        )
        return json.loads(subprocess.run(["node", "-e", script], capture_output=True, text=True, check=True).stdout)

    def test_fresh_old_stale_and_absent(self) -> None:
        fresh = self.gauge(42, "2026-12-11T11:48:00-05:00")
        self.assertIn("42% · 12m", fresh)
        self.assertIn("ctxfill good", fresh)
        self.assertNotIn("ctx old", fresh)
        self.assertIn("hand off near 70%", fresh)
        self.assertIn("ctxfill warn", self.gauge(60, "2026-12-11T11:48:00-05:00"))
        self.assertIn("ctxfill bad", self.gauge(71, "2026-12-11T11:48:00-05:00"))
        self.assertIn("ctx old", self.gauge(42, "2026-12-11T11:00:00-05:00"))
        self.assertEqual(self.gauge(42, "2026-12-11T08:30:00-05:00"), "")
        self.assertEqual(self.gauge(None, ""), "")


if __name__ == "__main__":
    unittest.main()
