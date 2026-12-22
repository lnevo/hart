"""Owner picks in the AskUserQuestion dialog get a D-id (decision 4 of wiki/projects/housekeeping-rest.md)."""

from __future__ import annotations

import contextlib
import io
import json
import os
import subprocess
import sys
import tempfile
import unittest
from datetime import datetime, timedelta, timezone
from pathlib import Path
from typing import Any
from unittest import mock

sys.path[:0] = [
    str(p / "tools/hartlib/src") for p in Path(__file__).resolve().parents if (p / "tools/hartlib/src").is_dir()
][:1] or sys.exit(f"no tools/hartlib/src above {__file__}")
import hartlib.root  # noqa: E402

ROOT = hartlib.root.REPO_ROOT
hartlib.root.use("factory/agent")
hartlib.root.use("factory/status")
import decisions  # noqa: E402
import decisions_pick  # noqa: E402
import events  # noqa: E402
import news  # noqa: E402
from decisions_side import picks_file  # noqa: E402

TZ = timezone(timedelta(hours=-5))
AT = datetime(2026, 12, 21, 21, 0, tzinfo=TZ)
OPTIONS = ("Shadow 7 days (Recommended)", "Land at the floor", "Rescale the history")
FILE_OPTIONS = ["Yes, one file", "One per project"]


def never_private(text: str) -> bool:
    return False


def payload(question: str, answer: str, options: tuple[str, ...] = OPTIONS, notes: str = "") -> dict[str, Any]:
    asked = [{"question": question, "header": "Pick", "multiSelect": False,
              "options": [{"label": o, "description": f"about {o}"} for o in options]}]  # fmt: skip
    return {
        "tool_name": "AskUserQuestion",
        "session_id": "0123456789abcdef",
        "tool_input": {"questions": asked},
        "tool_response": {
            "questions": asked,
            "answers": {question: answer},
            "annotations": {question: {"notes": notes}} if notes else {},
        },
    }


class Picks(unittest.TestCase):
    def setUp(self) -> None:
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.events = Path(tmp.name) / "events"
        self.answers = Path(tmp.name) / "decisions" / "answers.jsonl"
        env = mock.patch.dict(
            os.environ, {"HART_EVENTS_DIR": str(self.events), "HART_DECISIONS_FILE": str(self.answers)}
        )
        env.start()
        self.addCleanup(env.stop)

    def run_pick(self, data: dict[str, Any]) -> list[decisions_pick.Result]:
        ctx = decisions_pick.Context(AT, "hart-12", "agent/claude/x")
        return decisions_pick.record(decisions_pick.picks(data), ctx)

    def make_ask(self, q: str = "Keep one answers file?", **kw: Any) -> str:
        asked = decisions.Question("unowned", q, FILE_OPTIONS, **kw)
        return str(decisions.ask(asked, at=AT - timedelta(hours=1), check=never_private)["id"])

    def logged(self) -> list[dict[str, Any]]:
        return list(events.read(AT.date() - timedelta(days=1)))

    def test_a_label_pick_becomes_a_new_decision_with_an_id_that_make_answer_lists(self) -> None:
        [got] = self.run_pick(payload("Which baseline?", OPTIONS[1], notes="only for now"))
        self.assertRegex(got.id, r"^D1221-[0-9a-f]{4}$")
        self.assertEqual((got.pick, got.option, got.how), ("B", "Land at the floor", "new decision"))
        ask, ans = self.logged()
        self.assertEqual((ask["kind"], ask["id"], ask["project"]), ("ask", got.id, "unowned"))
        self.assertEqual((ans["kind"], ans["id"]), ("answer", got.id))
        self.assertEqual(decisions.state_of(got.id, self.logged()).state, "answered")
        lines = decisions.answer_lines(now=AT + timedelta(hours=1))
        self.assertIn(f"  {got.id} unowned: B. Land at the floor", lines)
        self.assertIn("    asked by hart-12, agent/claude/x; note: only for now", lines)
        self.assertIn("    question: Which baseline?", lines)

    def test_the_dialog_text_stays_off_the_public_event_log_and_the_news_feed(self) -> None:
        self.run_pick(payload("Point the deploy at the far host?", "keep it local", notes="host detail"))
        ask, ans = self.logged()
        public = json.dumps([ask, ans])
        for text in ("far host", "keep it local", "host detail", OPTIONS[0]):
            self.assertNotIn(text, public)
        self.assertEqual(ask["options"], ["Option A", "Option B", "Option C", "Option D"])
        self.assertEqual(decisions.recorded(), [])  # why: news.py reads this file
        self.assertEqual(news.from_decisions(None, never_private), [])
        self.assertEqual(decisions.recorded(picks_file())[0]["question"], "Point the deploy at the far host?")

    def test_the_owners_own_words_are_the_other_option_with_the_words_in_the_note(self) -> None:
        [got] = self.run_pick(payload("Which baseline?", "show me mockups first"))
        self.assertEqual((got.pick, got.option), ("D", decisions_pick.OTHER))
        [rec] = decisions.all_recorded()
        self.assertEqual(rec["note"], "show me mockups first")

    def test_a_multi_select_answer_records_every_picked_letter_even_labels_with_commas(self) -> None:
        [got] = self.run_pick(payload("Which ones?", f"{OPTIONS[0]}, {OPTIONS[2]}"))
        self.assertEqual((got.pick, got.option), ("A,C", f"{OPTIONS[0]}, {OPTIONS[2]}"))
        both = ("Yes, one file", "Shadow 7 days")
        [got] = self.run_pick(payload("Which two?", "Yes, one file, Shadow 7 days", both))
        self.assertEqual(got.pick, "A,B")

    def test_a_question_naming_a_waiting_decision_answers_that_decision(self) -> None:
        did = self.make_ask(session="hart-9")
        [got] = self.run_pick(payload(f"{did}: Keep one answers file?", "Per project", ("One file", "Per project")))
        self.assertEqual((got.id, got.pick, got.option), (did, "B", "One per project"))
        self.assertEqual(got.how, "answer to the waiting decision")
        self.assertEqual([e["kind"] for e in self.logged()], ["ask", "answer"])
        self.assertEqual(decisions.recorded()[0]["session"], "hart-9")

    def test_a_reordered_option_list_is_not_read_by_position(self) -> None:
        did = self.make_ask()
        [got] = self.run_pick(payload(f"{did}: Keep one?", "Per project (Recommended)", ("Per project", "Single file")))
        self.assertEqual(got.left, did)
        self.assertEqual(decisions.state_of(did, self.logged()).state, "waiting")

    def test_a_question_naming_an_answered_decision_records_nothing(self) -> None:
        did = self.make_ask()
        decisions.answer(decisions.Pick(did, "A"), now=AT - timedelta(minutes=30))
        [got] = self.run_pick(payload(f"{did}: Keep one answers file?", "One per project", tuple(FILE_OPTIONS)))
        self.assertEqual((got.id, got.how), (did, "already answered"))
        self.assertEqual(len(decisions.all_recorded()), 1)

    def test_a_twin_closed_by_its_answered_twin_is_not_answered_again(self) -> None:
        first = self.make_ask()
        events.append("ask", "Keep one answers file?", at=AT - timedelta(minutes=50), id="D1221-beef",
                      project="unowned", options=FILE_OPTIONS, key=decisions.ask_key("unowned", "Keep one answers file?"))  # fmt: skip
        decisions.answer(decisions.Pick(first, "A"), now=AT - timedelta(minutes=40))
        [got] = self.run_pick(payload("Keep one answers file?", "One per project", tuple(FILE_OPTIONS)))
        self.assertEqual(got.how, "new decision")
        self.assertNotIn("D1221-beef", {r["id"] for r in decisions.all_recorded()})

    def test_the_same_wording_as_a_waiting_ask_answers_it_and_free_words_leave_it_open(self) -> None:
        did = self.make_ask()
        [got] = self.run_pick(payload("keep one answers file", "not sure yet", tuple(FILE_OPTIONS)))
        self.assertEqual(got.how, "new decision")
        self.assertEqual(got.left, did)
        self.assertEqual(decisions.state_of(did, self.logged()).state, "waiting")
        self.assertIn(f"make answer ID={did} PICK=<letter>", "\n".join(decisions_pick.lines([got])))

    def test_other_tools_and_payloads_with_no_answers_record_nothing(self) -> None:
        for data in ({"tool_name": "Bash"}, {"tool_name": "AskUserQuestion", "tool_response": "x"}, [], "x"):
            self.assertEqual(decisions_pick.picks(data), [])
        out, err = io.StringIO(), io.StringIO()
        with contextlib.redirect_stdout(out), contextlib.redirect_stderr(err):
            self.assertEqual(decisions_pick.hook("{not json"), 0)
            self.assertEqual(decisions_pick.hook(json.dumps({"tool_name": "Bash"})), 0)
        self.assertEqual(out.getvalue(), "")
        self.assertIn("not JSON", err.getvalue())
        self.assertEqual(self.logged(), [])

    def test_the_hook_script_records_the_pick_and_tells_the_session_its_id(self) -> None:
        env = {k: v for k, v in os.environ.items() if k != "CLAUDE_PID"}
        env["CLAUDE_PROJECT_DIR"] = str(ROOT)
        done = subprocess.run(
            [sys.executable, str(ROOT / ".claude/hooks/owner_picks.py")],
            input=json.dumps(payload("Which baseline?", OPTIONS[0])), capture_output=True, text=True, env=env,
            timeout=60, check=False,
        )  # fmt: skip
        self.assertEqual(done.returncode, 0, done.stderr)
        said = json.loads(done.stdout)["hookSpecificOutput"]
        self.assertEqual(said["hookEventName"], "PostToolUse")
        [rec] = decisions.all_recorded()
        self.assertIn(f"Owner pick recorded as {rec['id']} (new decision): A. {OPTIONS[0]}", said["additionalContext"])
        self.assertEqual(rec["session"], "session 01234567")


if __name__ == "__main__":
    unittest.main()
