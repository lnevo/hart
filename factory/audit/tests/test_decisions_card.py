"""Decision cards (lane T11a of wiki/projects/headquarters.md): card fields, ask-context, info."""

from __future__ import annotations

import contextlib
import io
import json
import os
import shutil
import sys
import tempfile
import unittest
from datetime import datetime, timedelta, timezone
from pathlib import Path
from unittest import mock

sys.path[:0] = [
    str(p / "tools/hartlib/src") for p in Path(__file__).resolve().parents if (p / "tools/hartlib/src").is_dir()
][:1] or sys.exit(f"no tools/hartlib/src above {__file__}")
import hartlib.root  # noqa: E402

hartlib.root.use("factory/agent")
import decisions  # noqa: E402
import decisions_ask  # noqa: E402
import decisions_feed  # noqa: E402
import decisions_side  # noqa: E402
import events  # noqa: E402
import owed  # noqa: E402

hartlib.root.use("factory/repo")
import job_record  # noqa: E402

TZ = timezone(timedelta(hours=-5))
AT = datetime(2026, 12, 19, 13, 30, tzinfo=TZ)
MOCKUP = "https://claude.ai/artifact/0f1e2d3c-4b5a-6978-8a9b-0c1d2e3f4a5b"


def never_private(text: str) -> bool:
    return False


def private_if_secret(text: str) -> bool:
    return "secret words" in text.lower()


class Folders(unittest.TestCase):
    def setUp(self) -> None:
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.dir = Path(tmp.name)
        env = mock.patch.dict(
            os.environ,
            {
                "HART_EVENTS_DIR": str(self.dir / "events"),
                "HART_DECISIONS_FILE": str(self.dir / "decisions" / "answers.jsonl"),
                "HART_SESSIONS_DIR": str(self.dir / "sessions"),
                "HART_TITLES_DIR": str(self.dir / "titles"),
                "HART_CLAUDE_PROJECTS": str(self.dir / "projects"),
                "HART_JOBS_DIR": str(self.dir / "jobs"),
                "CLAUDE_PID": "",
            },
        )
        env.start()
        self.addCleanup(env.stop)
        for name, value in (("name_check", never_private), ("project_page", self.dir)):
            patch = mock.patch.object(decisions, name, return_value=value)
            patch.start()
            self.addCleanup(patch.stop)
        now = mock.patch.object(events, "now", return_value=AT)
        now.start()
        self.addCleanup(now.stop)

    def ask(self, session: str = "hart-7", project: str = "unowned", **card: str) -> str:
        fields = decisions_ask.card_fields(decisions_ask.Given(**card), never_private)
        q = decisions.Question(project, "Show the card page?", ["Yes", "No"], "T11a", session, "", fields or None)
        return str(decisions.ask(q, at=AT, check=never_private)["id"])

    def card(self, did: str) -> dict:
        return next(q["card"] for q in decisions.questions(events.read(AT.date()), never_private) if q["id"] == did)


class CardFields(Folders):
    def test_the_fields_go_on_the_ask_event_and_into_the_waiting_list(self) -> None:
        did = self.ask(
            why="It reads on the phone",
            context="Line one\n\n\n\nLine two",
            blocks="T11b",
            links="pr:2819|project:headquarters|https://github.com/x/y",
            confidence="80",
            mockup=MOCKUP,
        )
        self.assertEqual(
            self.card(did),
            {
                "why": "It reads on the phone",
                "context": "Line one\n\nLine two",
                "blocks": "T11b",
                "links": ["pr:2819", "project:headquarters", "https://github.com/x/y"],
                "confidence": "80%",
                "mockup": MOCKUP,
            },
        )
        [ev] = list(events.read(AT.date()))
        self.assertEqual(ev["mockup"], MOCKUP)

    def test_an_ask_with_no_fields_has_an_empty_card(self) -> None:
        self.assertEqual(self.card(self.ask()), {})

    def test_the_filter_refuses_personal_info_addresses_paths_and_keys(self) -> None:
        cases = {
            "email": "Mail someone@example.org first",
            "public IP address": "The site is at 203.0.113.7",
            "public IP address beside a private range": "The site is at 172.32.0.1",
            "local host": "ssh to winbox.lan",
            "local path": "See /Users/someone/notes.md",
            "secret": "password: hunter2",
            "private name": "The secret words again",
        }
        for why, text in cases.items():
            with self.subTest(why=why), self.assertRaises(decisions.DecisionError) as err:
                decisions_ask.card_fields(decisions_ask.Given(context=text), private_if_secret)
            self.assertIn("status data", str(err.exception))
        with self.assertRaises(decisions.DecisionError):
            decisions_ask.card_fields(decisions_ask.Given(why="x"), None)
        self.assertEqual(list(events.read(AT.date())), [])

    def test_private_addresses_pass(self) -> None:
        for net in ("10.1.2", "192.168.4", "172.16.0", "172.31.9", "127.0.0", "169.254.9"):
            text = f"The broker is at {net}.7:1883"
            with self.subTest(text=text):
                got = decisions_ask.card_fields(decisions_ask.Given(context=text, why=text), never_private)
                self.assertEqual(got, {"context": text, "why": text})

    def test_plain_text_passes(self) -> None:
        given = decisions_ask.Given(context="JMRI 5.12, commit 4e5f6a7b, R26 and PR #2819", why="tokens are cheap")
        self.assertEqual(decisions_ask.card_fields(given, never_private)["why"], "tokens are cheap")

    def test_mockup_takes_a_claude_ai_link_only(self) -> None:
        for bad in ("https://example.org/m.html", "/Users/x/mockup.html", "mockup.html", "http://claude.ai/a"):
            with self.subTest(bad=bad), self.assertRaises(decisions.DecisionError) as err:
                decisions_ask.card_fields(decisions_ask.Given(mockup=bad), never_private)
            self.assertIn("claude.ai", str(err.exception))

    def test_links_confidence_and_length_limits(self) -> None:
        bad = [
            decisions_ask.Given(links="pr:12|ftp://x"),
            decisions_ask.Given(links="|".join(f"pr:{n}" for n in range(7))),
            decisions_ask.Given(confidence="sure"),
            decisions_ask.Given(context="x" * 1501),
            decisions_ask.Given(why="x" * 301),
            decisions_ask.Given(context="a", context_file="b"),
        ]
        for given in bad:
            with self.subTest(given=given), self.assertRaises(decisions.DecisionError):
                decisions_ask.card_fields(given, never_private)

    def test_context_file_is_read(self) -> None:
        path = self.dir / "ctx.md"
        path.write_text("From a file\n", encoding="utf-8")
        got = decisions_ask.card_fields(decisions_ask.Given(context_file=str(path)), never_private)
        self.assertEqual(got, {"context": "From a file"})

    def test_make_ask_with_no_context_warns_and_asks_and_prints_the_card(self) -> None:
        out, err = io.StringIO(), io.StringIO()
        argv = ["ask", "--project", "unowned", "--question", "Ship it?", "--options", "Yes|No"]
        with contextlib.redirect_stdout(out), contextlib.redirect_stderr(err):
            self.assertEqual(decisions_ask.main(argv), 0)
        [ev] = list(events.read(AT.date()))
        self.assertIn(decisions.CARD_URL.format(id=ev["id"]), out.getvalue())
        self.assertIn("No context given", err.getvalue())

    def test_make_ask_refuses_a_bad_field_and_logs_nothing(self) -> None:
        argv = ["ask", "--project", "unowned", "--question", "Ship it?", "--options", "Yes|No", "--mockup", "x.html"]
        with contextlib.redirect_stderr(io.StringIO()):
            self.assertEqual(decisions_ask.main(argv), 2)
        self.assertEqual(list(events.read(AT.date())), [])


class InfoAndContext(Folders):
    def info(self, did: str, seq: int = 1, text: str = "Which yard?") -> bool:
        return decisions_ask.record_info({"type": "info", "id": did, "text": text, "seq": seq, "at": "t"}, AT)

    def running(self, *names: str) -> None:
        # why: a session counts as running when its pid is alive; these three always are
        folder = self.dir / "sessions"
        folder.mkdir()
        for name, pid in zip(names, (os.getpid(), os.getppid(), 1)):
            rec = {"pid": pid, "name": name, "sessionId": f"id-{name}"}
            (folder / f"{pid}.json").write_text(json.dumps(rec), encoding="utf-8")

    def shown(self, name: str) -> tuple[list[str], list[str]]:
        """What the session sees at its start, and on a prompt."""
        with mock.patch.object(decisions, "sync_pages"):
            return owed.bulletin_lines(f"id-{name}", AT), decisions.nudge(f"id-{name}", now=AT)

    def line(self, did: str) -> str:
        return (
            f'Owner wants more info on {did} (Show the card page?): "Which yard?" '
            f'To answer: make ask-context ID={did} CONTEXT="..."'
        )

    def answered(self, did: str) -> None:
        with contextlib.redirect_stdout(io.StringIO()):
            self.assertEqual(decisions_ask.main(["context", "--id", did, "--context", "The east yard"]), 0)

    def test_the_session_that_asked_sees_the_request_until_context_is_added(self) -> None:
        self.running("hart-7", "hart-8")
        did = self.ask()
        self.assertTrue(self.info(did))
        self.assertFalse(self.info(did))  # why: the same feed line again adds nothing
        self.assertEqual(self.shown("hart-7"), ([self.line(did)], [self.line(did)]))
        self.assertEqual(self.shown("hart-8"), ([], []))
        self.assertIn(f"{self.line(did)} [shown to hart-7]", decisions.orient_lines(now=AT))
        self.assertNotIn(did, "\n".join(decisions.orient_lines(now=AT, short=True)))
        self.answered(did)
        self.assertEqual(self.shown("hart-7"), ([], []))

    def test_an_ask_whose_session_is_gone_goes_to_the_project_lead(self) -> None:
        self.running("hart-8", "hart-9")
        job_record.take_lead(job_record.Lead("rerail", "hart-9", AT.isoformat(), "id-hart-9"))
        for session in ("", "hart-7"):
            with self.subTest(session=session):
                did = self.ask(session, project="rerail")
                self.info(did)
                self.assertEqual(self.shown("hart-9"), ([self.line(did)], [self.line(did)]))
                self.assertEqual(self.shown("hart-8"), ([], []))
                self.answered(did)
                self.assertEqual(self.shown("hart-9"), ([], []))
            for name in ("events", "decisions"):  # why: an equal question that still waits is not asked again
                shutil.rmtree(self.dir / name)

    def retitle(self, title: str) -> None:
        folder = self.dir / "titles"
        folder.mkdir(exist_ok=True)
        rec = {"title": title, "pid": os.getpid(), "session": "id-hart-7", "name": "hart-7", "at": "t"}
        (folder / f"{os.getpid()}.json").write_text(json.dumps(rec), encoding="utf-8")

    def test_the_session_that_asked_still_sees_the_request_after_a_new_title(self) -> None:
        self.running("hart-7", "hart-8")
        self.retitle("Chief Engineer")
        argv = ["ask", "--project", "unowned", "--question", "Show the card page?", "--options", "Yes|No"]
        quiet = io.StringIO()
        with mock.patch.dict(os.environ, {"CLAUDE_PID": str(os.getpid())}):
            with contextlib.redirect_stdout(quiet), contextlib.redirect_stderr(quiet):
                self.assertEqual(decisions_ask.main(argv), 0)
            self.assertEqual(decisions_ask.own_id("hart-8"), "")
        [ev] = list(events.read(AT.date()))
        self.assertEqual(ev["session"], "Chief Engineer")
        self.retitle("Ways of working")
        self.info(ev["id"])
        self.assertEqual(self.shown("hart-7"), ([self.line(ev["id"])], [self.line(ev["id"])]))
        self.assertEqual(self.shown("hart-8"), ([], []))

    def test_a_request_on_an_answered_decision_is_listed_unless_context_came_after_it(self) -> None:
        did = self.ask()
        decisions.answer(decisions.Pick(did, "A"), now=AT)
        self.info(did, text="Only the trim")
        want = f'  {did} (Show the card page?) [answered A. Yes]: "Only the trim"'
        self.assertIn(want, decisions.orient_lines(now=AT))
        short = decisions.orient_lines(now=AT, short=True)
        self.assertIn("Owner info requests on closed decisions: 1; make orient lists them", short)
        self.assertNotIn(want, decisions.orient_lines(now=AT + timedelta(days=4)))
        later = {"id": did, "at": (AT + timedelta(minutes=5)).isoformat(), "context": "The trim is brown"}
        decisions_side.append_once(decisions_side.side_file("context.jsonl"), later, lambda old: False)
        self.assertNotIn(want, decisions.orient_lines(now=AT + timedelta(hours=1)))

    def test_with_no_session_and_no_running_lead_every_session_sees_it_at_its_start(self) -> None:
        self.running("hart-8", "hart-9")
        job_record.take_lead(job_record.Lead("rerail", "hart-3", AT.isoformat(), "id-hart-3"))
        did = self.ask("", project="rerail")
        self.info(did)
        for name in ("hart-8", "hart-9", "not-in-the-registry"):
            self.assertEqual(self.shown(name), ([self.line(did)], []))
        self.assertIn(f"{self.line(did)} [shown to every session at its start]", decisions.orient_lines(now=AT))
        self.answered(did)
        self.assertEqual(self.shown("hart-8"), ([], []))

    def test_a_long_request_is_cut_to_one_short_line_that_names_make_orient(self) -> None:
        self.running("hart-7")
        did = self.ask()
        self.info(did, text="word " * 150)
        [line] = self.shown("hart-7")[0]
        self.assertIn("make orient has the rest", line)
        self.assertLess(len(line), 550)

    def test_the_session_that_answers_is_named_when_it_gives_no_name(self) -> None:
        self.running("hart-8")
        did = self.ask()
        with mock.patch.dict(os.environ, {"CLAUDE_PID": str(os.getpid())}):
            self.answered(did)
        self.assertEqual(self.card(did)["context_added"]["session"], "hart-8")

    def test_context_added_replaces_the_card_context_and_ends_the_request(self) -> None:
        did = self.ask(context="old")
        self.info(did)
        later = AT + timedelta(minutes=5)
        rec = decisions_ask.add_context(did, decisions_ask.Given(context="the new context"), "hart-9", now=later)
        card = self.card(did)
        self.assertEqual(card["context"], "the new context")
        self.assertEqual(card["context_added"], {"at": rec["at"], "session": "hart-9"})
        self.assertNotIn("info", card)
        self.assertEqual(decisions_ask.info_lines(decisions.questions(events.read(AT.date()), never_private)), [])

    def test_ask_context_refuses_an_unknown_or_answered_decision_and_filters(self) -> None:
        did = self.ask()
        with self.assertRaises(decisions.DecisionError):
            decisions_ask.add_context("D1219-0000", decisions_ask.Given(context="x"))
        with self.assertRaises(decisions.DecisionError):
            decisions_ask.add_context(did, decisions_ask.Given(context="mail a@b.org"))
        with self.assertRaises(decisions.DecisionError):
            decisions_ask.add_context(did, decisions_ask.Given())
        decisions.answer(decisions.Pick(did, "A"), now=AT)
        with self.assertRaises(decisions.DecisionError) as err:
            decisions_ask.add_context(did, decisions_ask.Given(context="late"))
        self.assertIn("answered", str(err.exception))


class FeedLines(Folders):
    def test_pull_records_an_info_line_and_skips_the_macs_own_chat_line(self) -> None:
        did = self.ask()
        lines = [
            {"seq": 1, "type": "answer", "id": did, "pick": "A", "where": "chat", "at": "t"},
            {"seq": 2, "type": "info", "id": did, "text": "More please", "at": "t"},
        ]
        with (
            mock.patch.object(decisions_feed, "read_secret", return_value="s"),
            mock.patch.object(decisions_feed, "fetch_feed", return_value=(lines, 2)),
            mock.patch.dict(os.environ, {"HART_DECISIONS_FEED_SEQ_FILE": str(self.dir / "seq")}),
        ):
            self.assertEqual(decisions_feed.pull(now=AT), [])
        self.assertEqual(decisions.recorded(), [])
        self.assertEqual(decisions.refused_ids(AT), [])
        self.assertEqual(self.card(did)["info"]["text"], "More please")


class SideFiles(Folders):
    def test_side_files_keep_the_last_three_days_and_append_once(self) -> None:
        path = decisions_side.side_file("tickets.jsonl")
        old = {"id": "T1215-000001", "at": (AT - timedelta(days=4)).isoformat(), "text": "old"}
        new = {"id": "T1219-000002", "at": AT.isoformat(), "text": "new"}
        for rec in (old, new, new):
            decisions_side.append_once(path, rec, lambda o, r=rec: o == r)
        self.assertEqual(len(decisions_side.read_jsonl(path)), 2)
        self.assertEqual(decisions_side.ticket_ids(AT), ["T1219-000002"])
        self.assertEqual(decisions_side.ticket_lines(AT)[1], "  T1219-000002 2026-12-19T13:30: new")
        self.assertIs(decisions.side_file, decisions_side.side_file)  # why: callers of decisions.<name> keep working

    def test_closed_ticket_is_skipped_and_unknown_id_refused(self) -> None:
        path = decisions_side.side_file("tickets.jsonl")
        for n in (1, 2):
            decisions_side.append_once(
                path, {"id": f"T1219-00000{n}", "at": AT.isoformat(), "text": "t"}, lambda o: False
            )
        self.assertTrue(decisions_side.close_ticket("T1219-000001", "done", AT))
        self.assertFalse(decisions_side.close_ticket("T1219-000001", "again", AT))
        self.assertEqual(decisions_side.ticket_ids(AT), ["T1219-000002"])
        self.assertNotIn("T1219-000001", "\n".join(decisions_side.ticket_lines(AT)))
        with self.assertRaises(ValueError):
            decisions_side.close_ticket("T1219-ffffff", "", AT)


class ChatPick(Folders):
    def test_make_answer_records_locally_and_makes_no_network_call(self) -> None:
        did = self.ask()
        out = io.StringIO()
        with (
            mock.patch("urllib.request.urlopen") as urlopen,
            contextlib.redirect_stdout(out),
        ):
            self.assertEqual(decisions.main(["answer", "--id", did, "--pick", "A", "--note", "go"]), 0)
        urlopen.assert_not_called()
        self.assertNotIn("Posted", out.getvalue())
        lines = [json.loads(x) for x in decisions.answers_file().read_text().splitlines()]
        self.assertEqual([(r["id"], r["pick"], r["note"]) for r in lines], [(did, "A", "go")])

    def test_make_answer_prints_the_recorded_block_and_the_tell_line(self) -> None:
        did = self.ask()
        out = io.StringIO()
        with contextlib.redirect_stdout(out):
            decisions.main(["answer", "--id", did, "--pick", "B"])
        self.assertIn("Recorded in", out.getvalue())
        self.assertIn(did, out.getvalue())

    def test_a_second_pick_on_an_answered_decision_is_refused_locally(self) -> None:
        did = self.ask()
        decisions.answer(decisions.Pick(did, "A", ""), now=AT)
        with self.assertRaises(decisions.DecisionError):
            decisions.answer(decisions.Pick(did, "B", ""), now=AT)


if __name__ == "__main__":
    unittest.main()
