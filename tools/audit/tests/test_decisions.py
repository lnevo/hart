"""Owner decisions waiting (lane P-L27 of wiki/projects/process-reset.md): make ask, make answer, the portal list."""

from __future__ import annotations

import contextlib
import importlib.util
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

ROOT = hartlib.root.REPO_ROOT
hartlib.root.use("tools/agent")
hartlib.root.use("tools/status")
hartlib.root.use("tools/ops")
import decisions  # noqa: E402
import events  # noqa: E402
import summary  # noqa: E402
import work  # noqa: E402

TZ = timezone(timedelta(hours=-5))
AT = datetime(2026, 12, 5, 22, 30, tzinfo=TZ)


def never_private(text: str) -> bool:
    return False


def private_if_secret(text: str) -> bool:
    return "secret words" in text.lower()


class Folders(unittest.TestCase):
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

    def ask(
        self, q: str = "Keep one answers file?", options: tuple[str, ...] = ("Yes, one file", "One per project"), **kw
    ):
        return decisions.ask(
            decisions.Question("wiki/projects/process-reset.md", q, list(options), "P-L27", "hart-43", "agent/claude/p-l27"),
            at=kw.pop("at", AT), check=kw.pop("check", never_private), **kw,
        )  # fmt: skip

    def logged(self) -> list[dict]:
        return list(events.read(AT.date() - timedelta(days=1)))


class Ask(Folders):
    def test_an_ask_is_one_event_with_an_id_the_options_and_the_page_slug(self) -> None:
        ev = self.ask()
        self.assertRegex(ev["id"], r"^D1205-[0-9a-f]{4}$")
        [logged] = self.logged()
        self.assertEqual(
            {k: logged[k] for k in ("kind", "id", "project", "lane", "session", "text", "options")},
            {
                "kind": "ask",
                "id": ev["id"],
                "project": "process-reset",
                "lane": "P-L27",
                "session": "hart-43",
                "text": "Keep one answers file?",
                "options": ["Yes, one file", "One per project"],
            },
        )

    def test_text_the_public_portal_may_not_show_is_refused_and_nothing_is_logged(self) -> None:
        cases = {
            "the private name": ("Rename the secret words page?", private_if_secret),
            "a LAN address": ("Move the broker to 192.168.77.20?", never_private),
            "a LAN address in an option": ("Where?", never_private),
            "an email address": ("Mail someone@example.org?", never_private),
            "a name check that cannot load": ("Plain question?", None),
        }
        for why, (q, check) in cases.items():
            with self.subTest(why=why):
                options = ("10.9.8.5", "nowhere") if "option" in why else ("Yes", "No")
                with mock.patch.object(decisions, "name_check", return_value=None):
                    with self.assertRaises(decisions.DecisionError) as err:
                        decisions.ask(decisions.Question("process-reset", q, list(options)), at=AT, check=check)
                self.assertIn("public status portal", str(err.exception))
        self.assertEqual(self.logged(), [])

    def test_public_addresses_and_version_numbers_pass(self) -> None:
        for text in ("JMRI 5.10.2.1 or 5.12?", "Use 8.8.8.8 for DNS?", "Bump 100.2.3.4 build?", "Pin 172.32.0.1?"):
            with self.subTest(text=text):
                self.assertEqual(decisions.public_problem(text, never_private), "")
        for text in ("at 10.77.0.9", "172.20.3.4", "169.254.1.1:80", "100.64.1.2"):
            with self.subTest(text=text):
                self.assertEqual(decisions.public_problem(text, never_private), "it holds a LAN address")

    def test_the_repo_name_check_loads_and_finds_nothing_in_plain_text(self) -> None:
        check = decisions.name_check(ROOT)
        self.assertIsNotNone(check)
        self.assertFalse(check("Keep one answers file?"))

    def test_a_project_needs_a_wiki_page_so_a_typo_makes_no_phantom_project(self) -> None:
        with self.assertRaises(decisions.DecisionError) as err:
            decisions.ask(decisions.Question("proces-reset", "Q?", ["A", "B"]), at=AT, check=never_private)
        self.assertIn("no page in wiki/projects", str(err.exception))
        self.assertEqual(self.logged(), [])
        with tempfile.TemporaryDirectory() as repo:
            page = Path(repo) / "archive/history/wiki/projects/old-job.md"
            page.parent.mkdir(parents=True)
            page.write_text("# Old job\n")
            self.assertEqual(decisions.project_page("old-job", Path(repo)), page)
            self.assertIsNone(decisions.project_page("process-reset", Path(repo)))

    def test_options_must_be_two_to_six_and_not_empty(self) -> None:
        for options in (("only one",), ("A", ""), tuple("ABCDEFG")):
            with self.subTest(options=options), self.assertRaises(decisions.DecisionError):
                self.ask(options=options)
        with self.assertRaises(decisions.DecisionError):
            decisions.ask(decisions.Question("", "Q?", ["A", "B"]), at=AT, check=never_private)


class Answer(Folders):
    def test_an_answer_goes_to_the_local_file_and_the_event_names_the_decision_only(self) -> None:
        did = self.ask()["id"]
        rec = decisions.answer(decisions.Pick(did, "b", "Owner's own words"), now=AT + timedelta(minutes=5))
        self.assertEqual((rec["pick"], rec["option"], rec["session"]), ("B", "One per project", "hart-43"))
        [stored] = [json.loads(line) for line in self.answers.read_text().splitlines()]
        self.assertEqual((stored["id"], stored["pick"], stored["note"]), (did, "B", "Owner's own words"))
        self.assertEqual(self.answers.stat().st_mode & 0o777, 0o600)
        answer_ev = self.logged()[-1]
        self.assertEqual(answer_ev["kind"], "answer")
        self.assertEqual(answer_ev["id"], did)
        self.assertNotIn("One per project", json.dumps(answer_ev))
        self.assertNotIn("Owner's own words", json.dumps(answer_ev))
        self.assertNotIn("pick", answer_ev)

    def test_unknown_ids_and_picks_outside_the_options_are_refused(self) -> None:
        did = self.ask()["id"]
        for bad_id, pick in (("D1205-0000", "A"), ("not-an-id", "A"), (did, "C"), (did, "AB")):
            with self.subTest(id=bad_id, pick=pick), self.assertRaises(decisions.DecisionError):
                decisions.answer(decisions.Pick(bad_id, pick), now=AT)
        self.assertFalse(self.answers.exists())

    def test_an_answered_decision_is_refused_and_the_file_keeps_one_line(self) -> None:
        did = self.ask()["id"]
        decisions.answer(decisions.Pick(did, "A"), now=AT)
        with self.assertRaises(decisions.DecisionError) as err:
            decisions.answer(decisions.Pick(did, "B"), now=AT + timedelta(minutes=1))
        self.assertIn("already answered", str(err.exception))
        self.assertEqual(len(self.answers.read_text().splitlines()), 1)
        self.assertEqual(decisions.recorded()[0]["pick"], "A")

    def test_a_retry_after_a_failed_event_write_adds_no_second_line(self) -> None:
        did = self.ask()["id"]
        with mock.patch.object(decisions.events, "append", side_effect=OSError("disk full")):
            with self.assertRaises(OSError):
                decisions.answer(decisions.Pick(did, "B", "why"), now=AT)
        self.assertEqual(decisions.waiting(self.logged(), never_private)[0]["id"], did)
        decisions.answer(decisions.Pick(did, "B", "why"), now=AT + timedelta(minutes=1))
        self.assertEqual(len(self.answers.read_text().splitlines()), 1)
        self.assertEqual(decisions.waiting(self.logged(), never_private), [])

    def test_the_cli_refuses_a_pick_or_note_without_an_id_and_lists_answers_with_neither(self) -> None:
        for argv in (["answer", "--pick", "B"], ["answer", "--note", "fine"]):
            with self.subTest(argv=argv), contextlib.redirect_stderr(io.StringIO()) as err:
                self.assertEqual(decisions.main(argv), 2)
                self.assertIn("ID= is missing; nothing recorded", err.getvalue())
        self.assertFalse(self.answers.exists())
        with contextlib.redirect_stdout(io.StringIO()) as out:
            self.assertEqual(decisions.main(["answer", "--id", "", "--pick", "", "--note", ""]), 0)
        self.assertIn("no answers in the last", out.getvalue())

    def test_make_answer_passes_id_pick_and_note_to_the_cli(self) -> None:
        recipe = (ROOT / "Makefile").read_text().split("\nanswer:", 1)[1].splitlines()[1]
        self.assertEqual(
            recipe.strip(), '@python3 tools/agent/decisions.py answer --id "$$ID" --pick "$$PICK" --note "$$NOTE"'
        )

    def test_the_block_names_the_decision_and_the_pick_and_parses_back(self) -> None:
        ev = self.ask()
        text = decisions.block(ev["id"], "process-reset", "P-L27", "A", "Yes, one file")
        self.assertEqual(
            text,
            f"Owner decision {ev['id']} (process-reset P-L27): A. Yes, one file\nmake answer ID={ev['id']} PICK=A",
        )
        self.assertEqual(decisions.parse_block("pasted:\n" + text + "\n"), (ev["id"], "A"))
        with self.assertRaises(decisions.DecisionError):
            decisions.parse_block("Owner decision, no command line")

    def test_the_cli_records_a_pasted_block_and_says_whom_to_tell(self) -> None:
        ev = self.ask()
        out = io.StringIO()
        block = decisions.block(ev["id"], "process-reset", "P-L27", "B", "One per project")
        with contextlib.redirect_stdout(out):
            self.assertEqual(decisions.main(["answer", "--block", block]), 0)
        self.assertIn("Tell hart-43: SendMessage to hart-43", out.getvalue())
        self.assertEqual(decisions.recorded()[0]["pick"], "B")
        with contextlib.redirect_stderr(io.StringIO()):
            self.assertEqual(decisions.main(["answer", "--id", ev["id"], "--pick", "Z"]), 2)


class Portal(Folders):
    def test_waiting_lists_unanswered_asks_oldest_first_and_drops_answered_ones(self) -> None:
        first = self.ask("First?", at=AT)["id"]
        second = self.ask("Second?", at=AT + timedelta(minutes=1))["id"]
        decisions.answer(decisions.Pick(first, "A"), now=AT + timedelta(minutes=2))
        got = decisions.waiting(self.logged(), never_private)
        self.assertEqual([d["id"] for d in got], [second])
        self.assertEqual(got[0]["options"], ["Yes, one file", "One per project"])

    def test_waiting_leaves_out_an_ask_that_fails_the_public_checks_now(self) -> None:
        self.ask("Rename the Secret Words page?")
        with contextlib.redirect_stderr(io.StringIO()) as err:
            self.assertEqual(decisions.waiting(self.logged(), private_if_secret), [])
        self.assertIn("not shown on the portal", err.getvalue())

    def test_the_feed_leaves_out_an_ask_that_fails_the_public_checks_now(self) -> None:
        self.ask("Rename the Secret Words page?")
        plain = self.ask("Plain?", at=AT + timedelta(minutes=1))["id"]
        with contextlib.redirect_stderr(io.StringIO()):
            data = work.build(
                work.Logs(self.logged(), [], {}, []), AT + timedelta(minutes=3), name_check=private_if_secret
            )
        self.assertEqual([e.get("id") for e in data["events"]], [plain])
        self.assertNotIn("Secret Words", json.dumps(data))

    def test_an_unanswered_ask_stays_listed_for_the_answer_window_not_the_page_window(self) -> None:
        old = AT - timedelta(days=work.DAYS + 5)
        did = self.ask(at=old)["id"]
        asked = list(events.read((AT - timedelta(days=decisions.LOOKBACK_DAYS)).date()))
        recent = list(events.read((AT - timedelta(days=work.DAYS)).date()))
        self.assertEqual(recent, [])
        data = work.build(work.Logs(recent, [], {}, [], asked=asked), AT, name_check=never_private)
        self.assertEqual([d["id"] for d in data["decisions"]], [did])
        self.assertEqual(decisions.answer(decisions.Pick(did, "A"), now=AT)["id"], did)

    def test_work_json_and_summary_json_carry_the_decisions(self) -> None:
        did = self.ask()["id"]
        evs = self.logged()
        data = work.build(work.Logs(evs, [], {}, []), AT + timedelta(minutes=3), name_check=never_private)
        self.assertEqual([d["id"] for d in data["decisions"]], [did])
        data["projects"] = [{"id": "process-reset", "title": "Process reset", "status": "proposed", "lanes": []}]
        [shown] = summary.build(data, None, AT)["decisions"]
        self.assertEqual((shown["id"], shown["title"], shown["text"]), (did, "Process reset", "Keep one answers file?"))
        self.assertNotIn("branch", shown)


class Orient(Folders):
    def test_recent_answers_are_listed_with_the_asking_session_and_old_ones_drop_off(self) -> None:
        did = self.ask()["id"]
        decisions.answer(decisions.Pick(did, "A", "fine"), now=AT)
        lines = decisions.orient_lines(now=AT + timedelta(hours=1), branch="agent/claude/p-l27")
        self.assertEqual(lines[1], f"  {did} process-reset P-L27: A. Yes, one file")
        self.assertEqual(lines[2], "    asked by hart-43, agent/claude/p-l27 (this branch); note: fine")
        self.assertEqual(decisions.orient_lines(now=AT + timedelta(days=decisions.ANSWER_DAYS, hours=1)), [])

    def test_orient_short_shows_the_answers(self) -> None:
        did = self.ask()["id"]
        decisions.answer(decisions.Pick(did, "A"))
        spec = importlib.util.spec_from_file_location("hart_orient_decisions_test", ROOT / "tools/ops/orient.py")
        assert spec is not None and spec.loader is not None
        orient = importlib.util.module_from_spec(spec)
        sys.modules[spec.name] = orient
        self.addCleanup(sys.modules.pop, spec.name, None)
        spec.loader.exec_module(orient)
        lines = orient.report(short=True, here=str(ROOT))
        self.assertIn(f"  {did} process-reset P-L27: A. Yes, one file", lines)

    def test_a_missing_or_broken_file_gives_no_lines(self) -> None:
        self.assertEqual(decisions.orient_lines(), [])
        self.answers.parent.mkdir(parents=True)
        self.answers.write_text("not json\n{}\n")
        self.assertEqual(decisions.orient_lines(), [])

    def test_an_answer_with_a_bad_or_naive_time_is_skipped(self) -> None:
        self.answers.parent.mkdir(parents=True)
        good = {"id": "D1205-0001", "at": AT.isoformat(), "pick": "A", "option": "x"}
        lines = [
            {"id": "D1205-0002", "at": "garbage", "pick": "A", "option": "x"},
            {"id": "D1205-0003", "at": "2026-12-05T10:00:00", "pick": "A", "option": "x"},
            good,
        ]
        self.answers.write_text("".join(json.dumps(r) + "\n" for r in lines))
        self.assertEqual([r["id"] for r in decisions.recorded()], ["D1205-0001"])
        self.assertEqual(decisions.orient_lines(now=AT + timedelta(hours=1))[1], "  D1205-0001: A. x")


if __name__ == "__main__":
    unittest.main()
