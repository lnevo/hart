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
hartlib.root.use("factory/agent")
hartlib.root.use("factory/status")
hartlib.root.use("factory/repo")
import decisions  # noqa: E402
import decisions_ask  # noqa: E402
import decisions_pick  # noqa: E402
import events  # noqa: E402
import summary  # noqa: E402
import work  # noqa: E402

hartlib.root.use("factory/audit/tests")
from host_case import fake_worktrees  # noqa: E402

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
            "an email address": ("Mail someone@example.org?", never_private),
            "an email address in an option": ("Where?", never_private),
            "a name check that cannot load": ("Plain question?", None),
        }
        for why, (q, check) in cases.items():
            with self.subTest(why=why):
                options = ("someone@example.org", "nowhere") if "option" in why else ("Yes", "No")
                with mock.patch.object(decisions, "name_check", return_value=None):
                    with self.assertRaises(decisions.DecisionError) as err:
                        decisions.ask(decisions.Question("process-reset", q, list(options)), at=AT, check=check)
                self.assertIn("public status portal", str(err.exception))
        self.assertEqual(self.logged(), [])

    def test_an_ask_may_name_a_private_address_and_the_news_feed_may_not(self) -> None:
        for text in ("Move the broker to 192.168.77.20?", "at 10.77.0.9", "172.20.3.4", "169.254.1.1:80", "100.64.1.2"):
            with self.subTest(text=text):
                self.assertEqual(decisions.ask_problem({"text": text, "options": [text]}, never_private), "")
                self.assertEqual(decisions.public_problem(text, never_private), "it holds a LAN address")
        for text in ("JMRI 5.10.2.1 or 5.12?", "Use 8.8.8.8 for DNS?", "Bump 100.2.3.4 build?", "Pin 172.32.0.1?"):
            with self.subTest(text=text):
                self.assertEqual(decisions.public_problem(text, never_private), "")
        self.ask("Move the broker to 192.168.77.20?", ("10.9.8.5", "Stay"))
        self.assertEqual(len(self.logged()), 1)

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

    def test_unowned_work_asks_without_a_page(self) -> None:
        ev = decisions.ask(
            decisions.Question("unowned", "Keep the one-off?", ["Yes", "No"]), at=AT, check=never_private
        )
        self.assertEqual(ev["project"], "unowned")
        [listed] = decisions.questions(self.logged(), never_private)
        self.assertEqual((listed["id"], listed["project"]), (ev["id"], "unowned"))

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
        recipe = (ROOT / "factory/mk/work.mk").read_text().split("\nanswer:", 1)[1].splitlines()[1]
        self.assertEqual(
            recipe.strip(), '@$(PY) factory/agent/decisions.py answer --id "$$ID" --pick "$$PICK" --note "$$NOTE"'
        )

    def test_the_block_names_the_decision_and_the_pick(self) -> None:
        ev = self.ask()
        text = decisions.block(ev["id"], "process-reset", "P-L27", "A", "Yes, one file")
        self.assertEqual(
            text,
            f"Owner decision {ev['id']} (process-reset P-L27): A. Yes, one file\nmake answer ID={ev['id']} PICK=A",
        )

    def test_the_cli_records_a_pick_and_says_whom_to_tell(self) -> None:
        ev = self.ask()
        out = io.StringIO()
        with contextlib.redirect_stdout(out):
            self.assertEqual(decisions.main(["answer", "--id", ev["id"], "--pick", "B"]), 0)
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

    def test_an_ask_that_fails_the_public_checks_now_is_kept_and_flagged_with_its_text_held_back(self) -> None:
        did = self.ask("Rename the Secret Words page?")["id"]
        [shown] = decisions.waiting(self.logged(), private_if_secret)
        self.assertEqual((shown["id"], shown["flag"]), (did, "it holds the private name"))
        self.assertEqual(shown["options"], ["Option A", "Option B"])
        self.assertNotIn("Secret Words", json.dumps(shown))
        [real] = decisions.questions(self.logged(), private_if_secret)
        self.assertEqual((real["text"], real["flag"]), ("Rename the Secret Words page?", "it holds the private name"))
        lines = decisions.question_lines([real], decisions.ORIENT_HEAD)
        self.assertIn(f"{did} (process-reset P-L27): Rename the Secret Words page? [flagged", lines[1])
        self.assertEqual(lines[2], "    A. Yes, one file | B. One per project")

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
        spec = importlib.util.spec_from_file_location("hart_orient_decisions_test", ROOT / "factory/repo/orient.py")
        assert spec is not None and spec.loader is not None
        orient = importlib.util.module_from_spec(spec)
        sys.modules[spec.name] = orient
        self.addCleanup(sys.modules.pop, spec.name, None)
        spec.loader.exec_module(orient)
        with fake_worktrees(orient, [(str(ROOT), "0" * 40, "agent/claude/p-l27")]):
            lines = orient.report(short=True, here=str(ROOT))
        self.assertNotIn(f"  {did} process-reset P-L27: A. Yes, one file", lines)
        self.assertIn(f"Owner answers: 1 in {decisions.ANSWER_DAYS} days; make answer lists them", lines)

    def test_short_orient_gives_one_summary_line_and_none_when_empty(self) -> None:
        self.assertEqual(decisions.orient_lines(short=True), [])
        for i in range(2):
            did = self.ask(f"Question {i}?")["id"]
            decisions.answer(decisions.Pick(did, "A", "note"), now=AT)
        got = decisions.orient_lines(now=AT + timedelta(hours=1), short=True)
        self.assertEqual(got, [f"Owner answers: 2 in {decisions.ANSWER_DAYS} days; make answer lists them"])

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


ACTIVE_PAGE = """# Paint job

Status: active

## Waiting on the owner

- Pick the fascia colour? Options: grey | green
- Move the yard lights before the open house
- ~~Order the decals~~ done
"""


class Pages(Folders):
    def setUp(self) -> None:
        super().setUp()
        self.repo = Path(self.answers).parent.parent / "repo"
        (self.repo / "wiki/projects").mkdir(parents=True)
        (self.repo / "wiki/projects/paint-job.md").write_text(ACTIVE_PAGE)
        (self.repo / "wiki/projects/old-job.md").write_text(ACTIVE_PAGE.replace("active", "done (2026-12-01)"))

    def test_each_waiting_item_of_an_active_page_becomes_one_ask(self) -> None:
        added = decisions.sync_pages(repo=self.repo, now=AT)
        self.assertEqual(len(added), 2)
        self.assertEqual(decisions.sync_pages(repo=self.repo, now=AT + timedelta(hours=1)), [])
        got = decisions.questions(self.logged(), never_private)
        self.assertEqual([q["id"] for q in got], added)
        self.assertEqual((got[0]["project"], got[0]["text"]), ("paint-job", "Pick the fascia colour?"))
        self.assertEqual(got[0]["options"], ["grey", "green"])
        self.assertEqual(got[1]["options"], decisions.PAGE_DEFAULT)

    def test_an_answered_page_item_is_not_asked_again_and_closes_a_twin_ask(self) -> None:
        first, _ = decisions.sync_pages(repo=self.repo, now=AT)
        [twin] = [e for e in self.logged() if e["id"] == first]
        events.append(
            "ask", twin["text"], at=AT, id="D1205-0bad", **{k: twin[k] for k in ("project", "options", "key")}
        )
        self.assertEqual(len(decisions.questions(self.logged(), never_private)), 2)
        decisions.answer(decisions.Pick(first, "A"), now=AT + timedelta(minutes=1))
        self.assertEqual(decisions.sync_pages(repo=self.repo, now=AT + timedelta(minutes=2)), [])
        left = decisions.questions(self.logged(), never_private)
        self.assertEqual([q["text"] for q in left], ["Move the yard lights before the open house"])

    def test_two_bullets_with_the_same_text_and_other_options_get_two_ids(self) -> None:
        long = "Keep the old fascia " * 30
        page = ACTIVE_PAGE.replace(
            "- Move the yard lights",
            f"- Pick the fascia colour? Options: red | blue\n- {long}one\n- {long}two\n- Move the yard lights",
        )
        (self.repo / "wiki/projects/paint-job.md").write_text(page)
        added = decisions.sync_pages(repo=self.repo, now=AT)
        self.assertEqual(len(set(added)), 5, added)
        got = decisions.questions(self.logged(), never_private)
        self.assertEqual(sorted(q["id"] for q in got), sorted(added))
        options = [q["options"] for q in got if q["text"] == "Pick the fascia colour?"]
        self.assertEqual(sorted(options), [["grey", "green"], ["red", "blue"]])


class Nudge(Pages):
    def test_a_waiting_question_prints_nothing_at_a_prompt_but_waits_in_the_list_and_the_count(self) -> None:
        did = self.ask("Keep one answers file?")["id"]
        self.assertEqual(decisions.nudge("session-1", now=AT, repo=self.repo), [])
        self.assertIn(did, (self.answers.parent / "shown/session-1").read_text().split())
        short = decisions.orient_lines(now=AT + timedelta(minutes=1), short=True)
        self.assertEqual(short, ["Owner questions waiting: 3; make decisions-waiting lists them"])
        with mock.patch.object(decisions.events, "now", return_value=AT + timedelta(minutes=1)):
            with mock.patch.object(decisions, "sync_pages"), contextlib.redirect_stdout(io.StringIO()) as out:
                self.assertEqual(decisions.main(["waiting"]), 0)
        self.assertIn(f"  {did} (process-reset P-L27): Keep one answers file?\n    A. ", out.getvalue())

    def test_only_the_waiting_list_records_a_question_as_printed(self) -> None:
        did = self.ask("Keep one answers file?")["id"]
        decisions.nudge("session-1", now=AT, repo=self.repo)
        printed = self.answers.parent / "printed.txt"
        self.assertFalse(printed.exists())
        want = {q["id"] for q in decisions.recent_questions(AT)}
        with mock.patch.object(decisions.events, "now", return_value=AT), mock.patch.object(decisions, "sync_pages"):
            for _ in range(2):
                with contextlib.redirect_stdout(io.StringIO()):
                    self.assertEqual(decisions.main(["waiting"]), 0)
        self.assertIn(did, want)
        self.assertEqual(sorted(printed.read_text().split()), sorted(want))

    def test_the_long_orient_records_the_questions_it_prints_and_the_short_one_none(self) -> None:
        ids = [self.ask(f"Question {i}?")["id"] for i in range(2)]
        printed = self.answers.parent / "printed.txt"
        when = AT + timedelta(minutes=1)
        decisions.orient_lines(now=when, short=True)
        self.assertFalse(printed.exists())
        lines = decisions.orient_lines(now=when)
        self.assertTrue(all(any(did in line for line in lines) for did in ids))
        self.assertEqual(sorted(printed.read_text().split()), sorted(ids))

    def test_a_failed_write_of_the_printed_ids_does_not_stop_the_long_orient(self) -> None:
        did = self.ask("Keep one answers file?")["id"]
        (self.answers.parent / "printed.txt").mkdir(parents=True)
        lines = decisions.orient_lines(now=AT + timedelta(minutes=1))
        self.assertTrue(any(did in line for line in lines))

    def damaged_printed(self, old: str = "D0000-0000") -> Path:
        self.answers.parent.mkdir(parents=True, exist_ok=True)
        printed = self.answers.parent / "printed.txt"
        printed.write_bytes(f"{old}\n".encode() + b"\xff\xfe damaged\n")
        return printed

    def test_a_printed_file_with_invalid_utf8_does_not_stop_the_long_orient(self) -> None:
        did = self.ask("Keep one answers file?")["id"]
        printed = self.damaged_printed()
        lines = decisions.orient_lines(now=AT + timedelta(minutes=1))
        self.assertTrue(any(did in line for line in lines))
        self.assertIn(did, printed.read_bytes().decode("utf-8", "replace").split())

    def test_a_printed_file_with_invalid_utf8_does_not_stop_the_waiting_list(self) -> None:
        did = self.ask("Keep one answers file?")["id"]
        printed = self.damaged_printed()
        with mock.patch.object(decisions.events, "now", return_value=AT), mock.patch.object(decisions, "sync_pages"):
            with contextlib.redirect_stdout(io.StringIO()) as out:
                self.assertEqual(decisions.main(["waiting"]), 0)
        self.assertIn(did, out.getvalue())
        self.assertIn(did, printed.read_bytes().decode("utf-8", "replace").split())

    def test_an_id_recorded_after_a_damaged_printed_file_is_read_back_as_recorded(self) -> None:
        printed = self.damaged_printed()
        decisions.record_printed(["D0000-0000", "D1111-1111"])
        decisions.record_printed(["D1111-1111", "D2222-2222"])
        ids = printed.read_bytes().decode("utf-8", "replace").split()
        self.assertEqual(ids.count("D0000-0000"), 1)
        self.assertEqual(ids.count("D1111-1111"), 1)
        self.assertEqual(ids.count("D2222-2222"), 1)

    def test_a_shown_file_another_session_removes_mid_cleanup_does_not_stop_the_hook(self) -> None:
        self.ask("Keep one answers file?")
        shown = self.answers.parent / "shown"
        shown.mkdir(parents=True)
        gone = shown / "old-session"
        gone.write_text("D1101-0000\n")
        real_stat = Path.stat

        def racing_stat(path: Path, *, follow_symlinks: bool = True) -> os.stat_result:
            if path == gone:
                path.unlink()  # why: stands in for another session's hook removing the same expired file
            return real_stat(path, follow_symlinks=follow_symlinks)

        with mock.patch.object(Path, "stat", racing_stat):
            self.assertEqual(decisions.nudge("session-1", now=AT, repo=self.repo), [])
        self.assertFalse(gone.exists())

    def test_orient_lists_the_waiting_questions_and_not_an_answered_one(self) -> None:
        did = self.ask("Keep one answers file?")["id"]
        lines = decisions.orient_lines(now=AT + timedelta(minutes=1))
        self.assertTrue(lines[0].startswith("Owner questions waiting (1;"), lines)
        self.assertIn(f"  {did} (process-reset P-L27): Keep one answers file?", lines)
        decisions.answer(decisions.Pick(did, "B"), now=AT + timedelta(minutes=2))
        lines = decisions.orient_lines(now=AT + timedelta(minutes=3))
        self.assertTrue(lines[0].startswith("Owner answers"), lines)

    def test_the_hook_payload_names_the_session_and_a_bad_payload_is_taken(self) -> None:
        self.ask("Keep one answers file?")
        with mock.patch.dict(os.environ, {"HART_REPO": str(self.repo)}):
            for raw in ('{"session_id": "abc/../x"}', "not json"):
                with self.subTest(raw=raw), contextlib.redirect_stdout(io.StringIO()) as out:
                    self.assertEqual(decisions.hook(raw), 0)
                self.assertEqual(out.getvalue(), "")
        self.assertEqual(sorted(p.name for p in (self.answers.parent / "shown").iterdir()), ["abc_.._x", "unknown"])


class ChatDecision(Folders):
    def run_decided(self, *argv: str) -> tuple[int, str]:
        with contextlib.redirect_stdout(io.StringIO()) as out, contextlib.redirect_stderr(io.StringIO()):
            code = decisions_pick.main(list(argv))
        return code, out.getvalue()

    def test_decided_is_recorded_on_this_machine_and_reaches_no_event_and_no_news(self) -> None:
        code, out = self.run_decided("--project", "rerail", "--question", "Which desk?", "--decision", "The left")
        self.assertEqual(code, 0)
        self.assertRegex(out, r"^Recorded D\d{4}-[0-9a-f]{4} \(rerail\): The left")
        self.assertEqual(list(self.events.glob("**/*.jsonl")), [])
        self.assertEqual(decisions.recorded(), [])  # why: news.py reads this file
        [rec] = decisions.all_recorded()
        self.assertEqual((rec["project"], rec["question"], rec["option"]), ("rerail", "Which desk?", "The left"))

    def test_decided_without_a_question_or_a_decision_is_refused(self) -> None:
        for q, d in (("", "The left"), ("Which desk?", "  ")):
            with self.subTest(q=q, d=d):
                self.assertEqual(self.run_decided("--question", q, "--decision", d)[0], 2)
        self.assertEqual(decisions.all_recorded(), [])

    def test_the_search_finds_an_old_pick_an_answer_and_a_ruling(self) -> None:
        old = decisions_pick.Context(AT - timedelta(days=400), "hart-1", "b")
        pick = decisions_pick.decided("rerail", "Old zebra question?", "keep it", old)
        did = self.ask()["id"]
        decisions.answer(decisions.Pick(did, "A"), now=AT)
        rulings = self.answers.parent / "rulings.toml"
        rulings.write_text('[[ruling]]\nid = "R9999"\ndate = "2026-01-02"\ntext = "No zebra on the layout."\n')
        got = decisions.find_lines("ZEBRA", rulings)
        self.assertEqual([x.split()[0] for x in got], [pick["id"], "R9999"])
        self.assertEqual(decisions.find_lines(did, rulings)[0].split()[:2], [did, AT.date().isoformat()])
        self.assertTrue(decisions.find_lines("R74"), "the real rulings file is searched")


class Funnel(Pages):
    def status(self, did: str) -> str:
        with mock.patch.object(decisions.events, "now", return_value=AT + timedelta(minutes=30)):
            with contextlib.redirect_stdout(io.StringIO()) as out:
                self.assertEqual(decisions.main(["status", "--id", did]), 0)
        return out.getvalue()

    def test_an_equal_question_waiting_returns_the_existing_id_and_logs_no_second_ask(self) -> None:
        did = self.ask("Keep one answers file?")["id"]
        with self.assertRaises(decisions.AlreadyAsked) as err:
            self.ask("  keep ONE answers   file ", at=AT + timedelta(minutes=5))
        self.assertEqual((err.exception.state.id, err.exception.state.state), (did, "waiting"))
        self.assertEqual(str(err.exception), f"already asked: {did} waiting (make answer-status ID={did})")
        self.assertEqual(len([e for e in self.logged() if e["kind"] == "ask"]), 1)
        self.ask("Keep two answers files?", at=AT + timedelta(minutes=6))  # why: another question still asks

    def test_an_equal_question_answered_within_three_days_returns_the_pick_and_later_asks_again(self) -> None:
        did = self.ask()["id"]
        decisions.answer(decisions.Pick(did, "B"), now=AT + timedelta(minutes=1))
        with self.assertRaises(decisions.AlreadyAsked) as err:
            self.ask(at=AT + timedelta(days=2))
        self.assertEqual(str(err.exception), f"already answered: {did} = B. One per project")
        again = self.ask(at=AT + timedelta(days=decisions.ANSWER_DAYS, hours=1))
        self.assertNotEqual(again["id"], did)

    def test_a_re_ask_after_the_window_is_listed_and_not_closed_by_the_old_answer(self) -> None:
        old = self.ask()["id"]
        decisions.answer(decisions.Pick(old, "B"), now=AT + timedelta(minutes=1))
        later = AT + timedelta(days=decisions.ANSWER_DAYS, hours=1)
        new = self.ask(at=later)["id"]
        evs = self.logged()
        self.assertEqual([w["id"] for w in decisions.questions(evs)], [new])
        self.assertEqual(decisions.state_of(new, evs, []).state, "waiting")
        self.assertEqual(decisions.state_of(old, evs, []).state, "answered")

    def test_an_ask_logged_before_keys_still_counts_as_the_same_question(self) -> None:
        events.append("ask", "Keep one answers file?", at=AT, id="D1205-0abc", project="process-reset",
                      options=["Yes", "No"])  # fmt: skip
        with self.assertRaises(decisions.AlreadyAsked) as err:
            self.ask(at=AT + timedelta(minutes=1))
        self.assertEqual(err.exception.state.id, "D1205-0abc")

    def test_the_cli_prints_the_existing_id_and_exits_zero(self) -> None:
        did = self.ask()["id"]
        argv = ["ask", "--project", "process-reset", "--question", "Keep one answers file?", "--options", "Yes|No"]
        with mock.patch.object(decisions, "name_check", return_value=never_private):
            with contextlib.redirect_stdout(io.StringIO()) as out:
                self.assertEqual(decisions_ask.main(argv), 0)
        self.assertEqual(out.getvalue().strip(), f"already asked: {did} waiting (make answer-status ID={did})")

    def test_answer_status_prints_waiting_answered_or_none(self) -> None:
        did = self.ask()["id"]
        self.assertEqual(self.status(did), "waiting\n")
        self.assertEqual(self.status("D1205-ffff"), "none\n")
        decisions.answer(decisions.Pick(did, "A"), now=AT + timedelta(minutes=2))
        self.assertEqual(self.status(did), "answered A. Yes, one file\n")
        with contextlib.redirect_stderr(io.StringIO()):
            self.assertEqual(decisions.main(["status", "--id", "nope"]), 2)

    def test_answer_status_gives_the_words_of_a_decision_recorded_in_chat(self) -> None:
        ctx = decisions_pick.Context(AT, "hart-9", "")
        did = decisions_pick.decided("unowned", "Which made-up color?", "paint it plaid", ctx)["id"]
        self.assertEqual(self.logged(), [])
        self.assertEqual(self.status(did), "recorded in chat: paint it plaid\n")
        self.assertEqual(self.status("D1205-ffff"), "none\n")

    def test_answer_status_follows_a_twin_of_the_same_key_and_a_pick_kept_on_another_machine(self) -> None:
        first, _ = decisions.sync_pages(repo=self.repo, now=AT)
        [twin] = [e for e in self.logged() if e["id"] == first]
        events.append(
            "ask", twin["text"], at=AT, id="D1205-0bad", **{k: twin[k] for k in ("project", "options", "key")}
        )
        decisions.answer(decisions.Pick(first, "B"), now=AT + timedelta(minutes=1))
        self.assertEqual(self.status("D1205-0bad"), "answered B. green\n")
        self.answers.unlink()
        self.assertEqual(self.status(first), "answered (the pick is not in this machine's answers file)\n")

    def test_make_answer_status_passes_the_id(self) -> None:
        recipe = (ROOT / "factory/mk/work.mk").read_text().split("\nanswer-status:", 1)[1].splitlines()[1]
        self.assertEqual(recipe.strip(), '@$(PY) factory/agent/decisions.py status --id "$$ID"')

    def test_the_list_head_names_answer_status(self) -> None:
        self.assertIn("make answer-status ID=<id>", decisions.ORIENT_HEAD)

    def test_a_question_answered_elsewhere_is_told_once_to_each_session_that_saw_it(self) -> None:
        did = self.ask()["id"]
        decisions.nudge("s-1", now=AT, repo=self.repo)
        decisions.answer(decisions.Pick(did, "A"), now=AT + timedelta(minutes=1))
        lines = decisions.nudge("s-1", now=AT + timedelta(minutes=2), repo=self.repo)
        self.assertEqual(lines, [decisions.CLOSED_HEAD, f"  closed elsewhere: {did} = A. Yes, one file"])
        self.assertEqual(decisions.nudge("s-1", now=AT + timedelta(minutes=3), repo=self.repo), [])
        fresh = decisions.nudge("s-2", now=AT + timedelta(minutes=4), repo=self.repo)
        self.assertFalse(any("closed elsewhere" in ln or did in ln for ln in fresh), fresh)


class RepoRoot(unittest.TestCase):
    def test_the_checkout_and_the_main_checkout_from_git_or_hart_repo(self) -> None:
        with mock.patch.dict(os.environ, {"HART_REPO": ""}):
            top, main = decisions.repo_root(), decisions.repo_root(main=True)
            with mock.patch.object(decisions.git_cmd.subprocess, "run", side_effect=FileNotFoundError("git")):
                self.assertEqual((decisions.repo_root(), decisions.repo_root(main=True)), (None, None))
        assert top is not None and main is not None
        self.assertTrue((main / ".git").is_dir(), main)
        self.assertTrue(top == main or (top / ".git").is_file(), (top, main))  # why: a worktree's .git is a file
        with mock.patch.dict(os.environ, {"HART_REPO": "/r"}):
            self.assertEqual((decisions.repo_root(), decisions.repo_root(main=True)), (Path("/r"), Path("/r")))


if __name__ == "__main__":
    unittest.main()
