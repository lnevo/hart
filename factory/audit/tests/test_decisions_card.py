"""Decision cards (lane T11a of wiki/projects/headquarters.md): card fields, ask-context, info, chat posts."""

from __future__ import annotations

import contextlib
import io
import json
import os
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
import decisions_post  # noqa: E402
import decisions_side  # noqa: E402
import events  # noqa: E402
import session_inbox  # noqa: E402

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
                "HART_CACHE": str(self.dir / "cache"),
            },
        )
        env.start()
        self.addCleanup(env.stop)
        for target, value in ((decisions, "name_check"), (decisions, "project_page")):
            patch = mock.patch.object(target, value, return_value=never_private if value == "name_check" else None)
            patch.start()
            self.addCleanup(patch.stop)
        now = mock.patch.object(events, "now", return_value=AT)
        now.start()
        self.addCleanup(now.stop)

    def ask(self, session: str = "hart-7", **card: str) -> str:
        fields = decisions_ask.card_fields(decisions_ask.Given(**card), never_private)
        q = decisions.Question("unowned", "Show the card page?", ["Yes", "No"], "T11a", session, "", fields or None)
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
            "IP address": "The site is at 203.0.113.7",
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

    def test_an_info_request_tickets_the_asking_session_and_shows_on_the_card(self) -> None:
        did = self.ask()
        self.assertTrue(self.info(did))
        self.assertFalse(self.info(did))  # why: the same feed line again adds nothing
        [line] = session_inbox.lines_of("hart-7")
        self.assertIn(f"make ask-context ID={did}", line)
        self.assertEqual(self.card(did)["info"]["to"], "hart-7")
        lines = decisions.orient_lines(now=AT)
        self.assertIn(f"  {did} to hart-7: Which yard?", lines)

    def test_an_ask_with_no_session_goes_to_the_superintendent(self) -> None:
        did = self.ask(session="")
        self.info(did)
        [line] = session_inbox.lines_of(decisions_ask.SUPERINTENDENT)
        self.assertIn("assign it", line)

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


class ChatPost(Folders):
    def answered(self) -> decisions.Answer:
        did = self.ask()
        return decisions.answer(decisions.Pick(did, "A", "go"), now=AT)

    def test_a_scratch_answers_file_never_posts(self) -> None:
        rec = self.answered()
        with mock.patch.object(decisions_post, "send") as send:
            self.assertIn("scratch answers file", decisions_post.post_chat(rec))
            self.assertEqual(decisions_post.post_pending(), [])
        send.assert_not_called()

    def test_a_failed_post_is_queued_and_sent_once_later(self) -> None:
        rec = self.answered()
        with mock.patch.dict(os.environ, {"HART_DECISIONS_POST_URL": "https://site.example/feed"}):
            with mock.patch.object(decisions_post, "send", side_effect=decisions.DecisionError("down")):
                self.assertIn("tries again", decisions_post.post_chat(rec))
            with mock.patch.object(decisions_post, "send") as send:
                self.assertEqual(decisions_post.post_pending(), [rec["id"]])
                self.assertEqual(decisions_post.post_pending(), [])
            self.assertEqual(send.call_count, 1)
            self.assertEqual(send.call_args.args[0]["note"], "go")

    def test_send_signs_the_body_it_sends(self) -> None:
        rec = self.answered()
        seen = {}

        class Reply:
            def __enter__(self) -> Reply:
                return self

            def __exit__(self, *a: object) -> None:
                return None

            def read(self, _n: int) -> bytes:
                return b'{"ok": true}'

        def opener(req: object, timeout: int) -> Reply:
            seen["req"] = req
            return Reply()

        with (
            mock.patch.object(decisions_feed, "read_secret", return_value="ab" * 32),
            mock.patch("urllib.request.urlopen", opener),
        ):
            decisions_post.send(rec, "https://site.example/feed", now=1_800_000_000)
        req = seen["req"]
        body = req.data  # type: ignore[attr-defined]
        self.assertEqual(json.loads(body)["pick"], "A")
        self.assertEqual(
            req.get_header("X-hart-sig"),  # type: ignore[attr-defined]
            decisions_post.post_signature("ab" * 32, 1_800_000_000, body),
        )


if __name__ == "__main__":
    unittest.main()
