from __future__ import annotations

import io
import json
import os
import shutil
import subprocess
import sys
import tempfile
import unittest
from datetime import datetime, timedelta
from pathlib import Path
from types import SimpleNamespace
from typing import Any
from unittest import mock

sys.path[:0] = [
    str(p / "tools/hartlib/src") for p in Path(__file__).resolve().parents if (p / "tools/hartlib/src").is_dir()
][:1] or sys.exit(f"no tools/hartlib/src above {__file__}")
import hartlib.root  # noqa: E402

hartlib.root.use("factory/status", "factory/agent")
import events  # noqa: E402
import lanes  # noqa: E402
import lead_context  # noqa: E402
import statusline_context as sl  # noqa: E402

SCRIPT = hartlib.root.REPO_ROOT / "factory/agent/statusline_context.py"
# why: the owner's user-level statusline before F32, so the new line can be checked against it
JQ_FILTER = (
    '[(.model.display_name // empty), ((.workspace.current_dir // .cwd // empty) | split("/") | .[-1]), '
    '(.context_window.used_percentage | if . != null then "ctx " + (round|tostring) + "%" else empty end), '
    '(.rate_limits.five_hour.used_percentage | if . != null then "5h " + (round|tostring) + "%" else empty end), '
    '(.rate_limits.seven_day.used_percentage | if . != null then "7d " + (round|tostring) + "%" else empty end), '
    '(.rate_limits.spend_limit.used_percentage | if . != null then "spend " + (round|tostring) + "%" else empty end)]'
    ' | join(" | ")'
)
LEAD = "11111111-aaaa-4bbb-8ccc-222222222222"
OTHER = "33333333-dddd-4eee-8fff-444444444444"
T0 = datetime.fromisoformat("2026-12-11T12:00:00-05:00")

SAMPLES: list[dict[str, Any]] = [
    {
        "session_id": LEAD,
        "model": {"display_name": "Opus 5.5"},
        "workspace": {"current_dir": "/home/u/hart/.claude/worktrees/f32"},
        "cwd": "/tmp",
        "context_window": {"used_percentage": 42.5},
        "rate_limits": {
            "five_hour": {"used_percentage": 12.49},
            "seven_day": {"used_percentage": 3},
            "spend_limit": {"used_percentage": 0.5},
        },
    },
    {"model": {"display_name": "Sonnet"}, "cwd": "/home/u/hart", "context_window": {"used_percentage": None}},
    {"workspace": {}, "cwd": "/", "rate_limits": {"seven_day": {"used_percentage": 99.5}}},
    {"model": {}, "context_window": {"used_percentage": 0}},
    {},
]
EXPECTED = [
    "Opus 5.5 | f32 | ctx 43% | 5h 12% | 7d 3% | spend 1%",
    "Sonnet | hart",
    " | 7d 100%",
    "ctx 0%",
    "",
]


def payload(pct: float, session: str = LEAD) -> dict[str, Any]:
    return {"session_id": session, "context_window": {"used_percentage": pct}}


class PrintedLine(unittest.TestCase):
    def test_the_line_for_sample_json(self) -> None:
        self.assertEqual([sl.status_line(s) for s in SAMPLES], EXPECTED)

    @unittest.skipUnless(shutil.which("jq"), "jq is not installed")
    def test_the_line_matches_the_jq_statusline(self) -> None:
        for sample in SAMPLES:
            with self.subTest(sample):
                jq = subprocess.run(
                    ["jq", "-r", JQ_FILTER], input=json.dumps(sample), capture_output=True, text=True, check=True
                )
                self.assertEqual(sl.status_line(sample), jq.stdout.rstrip("\n"))

    def test_bad_json_prints_a_line_and_exits_0(self) -> None:
        for raw in ("", "{not json", "[1, 2]", '"text"', "null"):
            with self.subTest(raw):
                out = io.StringIO()
                self.assertEqual(sl.main(io.StringIO(raw), out), 0)
                self.assertEqual(out.getvalue(), sl.UNREADABLE + "\n")

    def test_odd_values_are_left_out(self) -> None:
        line = sl.status_line({"context_window": {"used_percentage": "40"}, "rate_limits": "x", "cwd": 5})
        self.assertEqual(line, "")

    def test_the_script_runs_with_no_events_and_exits_0_posting_only_the_session_reading(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            env = {**os.environ, "HART_EVENTS_DIR": tmp + "/ev", "HART_STATUSLINE_DIR": tmp + "/st"}
            for raw in (json.dumps(SAMPLES[0]), "garbage"):
                run = subprocess.run(
                    [sys.executable, str(SCRIPT)], input=raw, capture_output=True, text=True, env=env, timeout=30
                )
                self.assertEqual(run.returncode, 0)
                self.assertEqual(run.stderr, "")
                self.assertEqual(len(run.stdout.splitlines()), 1)
            (day,) = Path(tmp, "ev").glob("*.jsonl")
            (ev,) = [json.loads(line) for line in day.read_text(encoding="utf-8").splitlines()]
            self.assertEqual((ev["kind"], ev["session"], ev["context"], ev["projects"]), ("context", LEAD, 43, []))


class LeadReading(unittest.TestCase):
    def setUp(self) -> None:
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.events = Path(tmp.name) / "events"
        env = {"HART_EVENTS_DIR": str(self.events), "HART_STATUSLINE_DIR": str(Path(tmp.name) / "state")}
        patcher = mock.patch.dict(os.environ, env)
        patcher.start()
        self.addCleanup(patcher.stop)

    def takeover(self, project: str, session: str, at: datetime) -> None:
        events.append("coordinator", f"x takes over {project}", at=at, project=project, name="x", session=session)

    def readings(self) -> list[dict[str, Any]]:
        return [e for e in events.read(T0.date() - timedelta(days=1)) if e["kind"] == "context"]

    def notes(self) -> list[dict[str, Any]]:
        return [e for e in events.read(T0.date() - timedelta(days=1)) if e["kind"] == "note"]

    def test_a_lead_session_writes_the_make_note_context_event(self) -> None:
        self.takeover("pf", LEAD, T0)
        self.assertEqual(sl.record(payload(41.6), T0 + timedelta(minutes=1)), ["pf"])
        (ev,) = self.notes()
        self.assertEqual(
            {k: ev[k] for k in ("kind", "project", "context", "text", "source")},
            {"kind": "note", "project": "pf", "context": 42, "text": sl.TEXT, "source": sl.SOURCE},
        )
        p = SimpleNamespace(lead_context=None, lead_context_at="")
        for e in events.read(T0.date()):
            lead_context.note_context(p, e)
        self.assertEqual(p.lead_context, 42)

    def test_a_reading_is_no_lane_activity_for_the_close_project_warning(self) -> None:
        self.takeover("pf", LEAD, T0)
        merged = T0 - timedelta(hours=7)
        done = [lanes.Lane("pf", "P-L1", "merged", [1], merged.isoformat())]
        self.assertEqual(sl.record(payload(42), T0), ["pf"])
        evs = self.notes()
        self.assertEqual(lanes.last_activity("pf", done, evs), merged)
        evs.append({"kind": "note", "project": "pf", "lane": "P-L2", "at": T0.isoformat(), "text": "started"})
        self.assertEqual(lanes.last_activity("pf", done, evs), T0, "a lane's own note still counts")

    def test_a_session_that_leads_nothing_writes_only_its_own_reading(self) -> None:
        self.takeover("pf", OTHER, T0)
        self.assertEqual(sl.record(payload(50), T0 + timedelta(minutes=1)), [])
        self.assertEqual(self.notes(), [])
        self.assertEqual([(e["session"], e["context"]) for e in self.readings()], [(LEAD, 50)])

    def test_the_session_reading_has_the_lead_throttle_and_names_its_projects(self) -> None:
        self.takeover("pf", LEAD, T0)
        at = T0 + timedelta(minutes=1)
        for pct, minute in ((30, 0), (34, 1), (35, 3), (36, 12), (36, 13)):
            sl.record(payload(pct), at + timedelta(minutes=minute))
        self.assertEqual([e["context"] for e in self.readings()], [30, 35, 36])
        self.assertEqual({tuple(e["projects"]) for e in self.readings()}, {("pf",)})

    def test_a_later_takeover_by_another_session_ends_the_lead(self) -> None:
        self.takeover("pf", LEAD, T0)
        self.takeover("pf", OTHER, T0 + timedelta(minutes=5))
        self.assertEqual(sl.record(payload(50), T0 + timedelta(minutes=6)), [])

    def test_each_led_project_gets_a_reading(self) -> None:
        self.takeover("pf", LEAD, T0)
        self.takeover("rt", LEAD, T0)
        self.assertEqual(sl.record(payload(30), T0 + timedelta(minutes=1)), ["pf", "rt"])

    def test_the_throttle(self) -> None:
        self.takeover("pf", LEAD, T0)
        at = T0 + timedelta(minutes=1)
        steps = [
            (30, 0, ["pf"]),
            (34, 1, []),
            (26, 2, []),
            (35, 3, ["pf"]),
            (36, 12, []),
            (36, 13, ["pf"]),
        ]
        for pct, minute, wrote in steps:
            with self.subTest(pct=pct, minute=minute):
                self.assertEqual(sl.record(payload(pct), at + timedelta(minutes=minute)), wrote)
        self.assertEqual([e["context"] for e in self.notes()], [30, 35, 36])

    def test_a_new_takeover_by_the_same_session_writes_at_once(self) -> None:
        self.takeover("pf", LEAD, T0)
        sl.record(payload(30), T0 + timedelta(minutes=1))
        self.takeover("pf", LEAD, T0 + timedelta(minutes=2))  # why: it clears the portal's reading
        self.assertEqual(sl.record(payload(31), T0 + timedelta(minutes=3)), ["pf"])

    def test_no_session_or_no_percent_writes_nothing(self) -> None:
        self.takeover("pf", LEAD, T0)
        for data in (
            {"context_window": {"used_percentage": 40}},
            {"session_id": "../x", "context_window": {"used_percentage": 40}},
            {"session_id": LEAD},
            payload(140),
        ):
            with self.subTest(data):
                self.assertEqual(sl.record(data, T0 + timedelta(minutes=1)), [])
        self.assertEqual(self.notes(), [])

    def test_events_off_writes_nothing(self) -> None:
        self.takeover("pf", LEAD, T0)
        with mock.patch.dict(os.environ, {"HART_EVENTS_DIR": "off"}):
            self.assertEqual(sl.record(payload(40), T0 + timedelta(minutes=1)), [])

    def test_a_broken_log_line_or_state_file_does_not_stop_it(self) -> None:
        self.takeover("pf", LEAD, T0)
        with (self.events / f"{T0.date()}.jsonl").open("a", encoding="utf-8") as fh:
            fh.write('{"kind": "coordinator", broken\n')
        state = Path(os.environ["HART_STATUSLINE_DIR"])
        state.mkdir()
        (state / f"{LEAD}.json").write_text("not json", encoding="utf-8")
        self.assertEqual(sl.record(payload(40), T0 + timedelta(minutes=1)), ["pf"])

    def test_an_error_while_recording_still_prints_and_exits_0(self) -> None:
        out = io.StringIO()
        with mock.patch.object(sl, "record", side_effect=RuntimeError("boom")):
            self.assertEqual(sl.main(io.StringIO(json.dumps(SAMPLES[0])), out), 0)
        self.assertEqual(out.getvalue(), EXPECTED[0] + "\n")


if __name__ == "__main__":
    unittest.main()
