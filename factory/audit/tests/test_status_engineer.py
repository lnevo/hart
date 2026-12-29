# why: one Sessions row per crew session, from its NOTES.md or its comment on PR #2780; every text here is made up
import contextlib
import io
import json
import subprocess
import sys
import tempfile
import threading
import unittest
from datetime import UTC, datetime, timedelta
from pathlib import Path
from typing import Any
from unittest import mock

sys.path[:0] = [
    str(p / "tools/hartlib/src") for p in Path(__file__).resolve().parents if (p / "tools/hartlib/src").is_dir()
][:1] or sys.exit(f"no tools/hartlib/src above {__file__}")
import hartlib.root  # noqa: E402

hartlib.root.use("factory/status", "factory/agent")
import engineer  # noqa: E402
import gh_gate  # noqa: E402
import job_lanes  # noqa: E402
import work  # noqa: E402
import work_load  # noqa: E402

NOW = datetime(2026, 12, 19, 17, 50, tzinfo=UTC)  # why: 12:50 EST
GOOD = "Context: 52% at 2026-12-19 12:40 EST, Cloud Engineer 2"
SECRET = "made-up-secret"


def comment(body: Any, login: str = "lnevo") -> dict[str, Any]:
    at = "2026-12-19T17:00:00Z"
    return {"author": {"login": login}, "body": body, "createdAt": at, "updatedAt": at}


def github(*comments: Any, notes: str = "", at: str = "2026-12-19T17:30:00Z", more: str = "") -> str:
    # why: the notes are Cloud Engineer 2's; the others have no branch
    target = {"history": {"nodes": [{"committedDate": at}]}, "file": {"object": {"text": notes}}}
    page = {"pageInfo": {"hasNextPage": bool(more), "endCursor": more}, "nodes": comments}
    refs = {"n0": None, "n1": {"target": target} if notes else None, "n2": None, "n3": None}
    return json.dumps({"data": {"repository": {"pullRequest": {"comments": page}, **refs}}})


def line(pct: str = "52", at: str = "2026-12-19 12:40 EST", name: str = "Cloud Engineer 2", tail: str = "") -> str:
    return f"Context: {pct}% at {at}, {name}{tail}"


class CrewRows(unittest.TestCase):
    def none(self, *bodies: Any, now: datetime = NOW) -> None:
        for body in bodies:
            with self.subTest(body=body):
                self.assertEqual(engineer.rows([comment(body)], now), [])

    def test_each_name_gives_one_row_in_the_shape_of_the_sessions_rows(self) -> None:
        names = ["Windows Engineer", "Cloud Engineer 3", "Cloud Engineer 1", "Cloud Engineer 2"]
        got = engineer.rows([comment(line(name=n)) for n in names], NOW)
        self.assertEqual([r["name"] for r in got], sorted(names))
        self.assertEqual(
            got[1],
            {
                "session": "cloud-engineer-2",
                "name": "Cloud Engineer 2",
                "model": "",
                "projects": [],
                "context": 52,
                "at": "2026-12-19T12:40:00-05:00",
            },
        )

    def test_a_model_may_follow_the_name(self) -> None:
        (r,) = engineer.rows([comment(line(tail=", model claude-opus-5.6"))], NOW)
        self.assertEqual(
            r["model"], "Opus 5.6"
        )  # why: the words of the other sessions' rows; an id runs under the bars
        ids = ("claude-sonnet-5-6", "claude-haiku-4-5-20251001", "claude-opus-5-20260101", "gpt-6")
        got = [engineer.rows([comment(line(tail=f", model {i}"))], NOW)[0]["model"] for i in ids]
        self.assertEqual(got, ["Sonnet 5.6", "Haiku 4.5", "claude-opus-5-20260101", "gpt-6"])
        self.none(line(tail=", model <b>x</b>"), line(tail=", model a b"), line(tail=", model " + "a" * 41))

    def test_utc_and_summer_time_are_read(self) -> None:
        (r,) = engineer.rows([comment(line(at="2026-12-19 17:45 UTC"))], NOW)
        self.assertEqual((r["context"], r["at"]), (52, "2026-12-19T12:45:00-05:00"))
        (r,) = engineer.rows([comment(line(at="2026-07-01 12:00 EDT"))], datetime(2026, 7, 1, 16, 30, tzinfo=UTC))
        self.assertEqual((r["context"], r["at"]), (52, "2026-07-01T12:00:00-04:00"))

    def test_an_unknown_name_gives_no_row(self) -> None:
        self.none(line(name="Cloud Engineer 4"), line(name="Engineer"), line(name="cloud engineer 2"))

    def test_another_account_gives_no_row(self) -> None:
        for login in ("someone", "lnevo2", "Lnevo", ""):
            self.assertEqual(engineer.rows([comment(GOOD, login)], NOW), [], login)

    def test_only_the_first_line_is_read_and_all_of_it_must_match(self) -> None:
        self.none(f"Hello\n{GOOD}", f"\n{GOOD}", f" {GOOD}", f"> {GOOD}", f"{GOOD} ", f"{GOOD} {SECRET}", f"x{GOOD}")
        self.assertEqual(len(engineer.rows([comment(f"{GOOD}\r\nContext: 9% {SECRET}")], NOW)), 1)
        self.assertNotIn(SECRET, repr(engineer.rows([comment(f"{GOOD}\n{SECRET}")], NOW)))

    def test_only_ascii_digits_are_read(self) -> None:
        self.none(line(pct="٥"), line(at="2026-12-19 1٢:40 EST"))

    def test_the_newest_time_wins_for_one_name(self) -> None:
        old, new = comment(line("40", "2026-12-19 12:00 EST")), comment(line("41", "2026-12-19 17:30 UTC"))
        for pair in ([old, new], [new, old]):
            self.assertEqual([r["context"] for r in engineer.rows(pair, NOW)], [41])

    def test_a_reading_keeps_its_number_and_time_for_24_hours_then_the_row_goes(self) -> None:
        (r,) = engineer.rows([comment(line(at="2026-12-19 05:50 EST"))], NOW)
        self.assertEqual((r["context"], r["at"]), (52, "2026-12-19T05:50:00-05:00"))
        (r,) = engineer.rows([comment(line(at="2026-12-18 12:50 EST"))], NOW)
        self.assertEqual(r["context"], 52)
        self.none(line(at="2026-12-18 12:49 EST"), line(at="2026-12-18 11:50 EST"))

    def test_a_future_time_gives_no_row_and_hides_no_other(self) -> None:
        self.none(line(at="2026-12-19 12:51 EST"), line(at="2099-12-31 23:59 EST"))
        got = engineer.rows([comment(GOOD), comment(line("1", "2026-12-19 13:00 EST"))], NOW)
        self.assertEqual([r["context"] for r in got], [52])

    def test_a_wrong_zone_gives_no_row(self) -> None:
        self.none(*(line(at=f"2026-12-19 12:40 {z}") for z in ("PST", "+05:00", "est", "")))
        self.none(line(at="2026-12-19 12:40 EDT"))
        self.none(line(at="2026-07-01 11:00 EST"), now=datetime(2026, 7, 1, 16, 30, tzinfo=UTC))

    def test_a_percentage_over_100_or_an_impossible_date_gives_no_row(self) -> None:
        self.none(
            line("101"), line("152"), line("-5"), line(at="2026-13-45 12:40 EST"), line(at="0001-01-01 00:00 EDT")
        )
        self.assertEqual(engineer.rows([comment(line("100"))], NOW)[0]["context"], 100)

    def test_odd_comments_are_passed_over(self) -> None:
        odd = [None, 7, "x", {}, {"author": None, "body": GOOD}, {"author": "lnevo", "body": GOOD}, comment(None)]
        self.assertEqual(len(engineer.rows([*odd, comment(GOOD)], NOW)), 1)


class CrewCall(unittest.TestCase):
    def setUp(self) -> None:
        gh_gate.reset()
        self.addCleanup(gh_gate.reset)
        self.calls: list[tuple[list[str], dict[str, Any]]] = []

    def read(self, out: str = "[]", code: int = 0, err: str = "", raises: Exception | None = None):
        def real(cmd: list[str], **kw: Any) -> subprocess.CompletedProcess[str]:
            self.calls.append((cmd, kw))
            if raises is not None:
                raise raises
            return subprocess.CompletedProcess(cmd, code, out, err)

        said = io.StringIO()
        with contextlib.redirect_stderr(said), contextlib.redirect_stdout(said):
            got = engineer.read(NOW, real)
        return got, said.getvalue()

    def test_one_call_asks_for_the_notes_and_the_last_changed_comments(self) -> None:
        got, said = self.read(github(comment("a report"), comment(GOOD)))
        self.assertEqual(([r["context"] for r in got], said), ([52], ""))
        ((cmd, kw),) = self.calls
        self.assertEqual((cmd[:4], kw["timeout"]), (["gh", "api", "graphql", "-f"], 20))
        for name in ("cloud-engineer-1", "cloud-engineer-2", "cloud-engineer-3", "windows-engineer"):
            self.assertIn(f'"refs/heads/agent/cloud/notes-{name}"', cmd[4])

    def test_pages_are_read_until_one_ends_before_the_window(self) -> None:
        old = {**comment("old"), "updatedAt": "2026-12-18T17:49:59Z"}
        asked: list[list[str]] = []

        def real(cmd: list[str], **_kw: Any) -> subprocess.CompletedProcess[str]:
            asked.append(cmd[5:])
            pages = [github(comment("a report"), more="c1"), github(comment(GOOD), old, more="c2")]
            return subprocess.CompletedProcess(cmd, 0, pages[len(asked) - 1], "")

        self.assertEqual([r["context"] for r in engineer.read(NOW, real)], [52])
        self.assertEqual(asked, [[], ["-f", "after=c1"]])

    def test_the_newer_of_the_notes_and_the_comment_wins_and_loose_notes_give_no_reading(self) -> None:
        for notes, want in (
            (line("7", "2026-12-19 12:45 EST"), [7]),
            (line("7", "2026-12-19 12:35 EST"), [52]),
            ("# Notes\n- Context: 7% at 2026-12-19 12:45 EST", [52]),
        ):
            with self.subTest(notes=notes):
                got, _ = self.read(github(comment(GOOD), notes=notes + "\nOpen jobs: none"))
                self.assertEqual([r["context"] for r in got], want)

    def test_a_failed_late_or_odd_answer_gives_no_rows_and_repeats_none_of_it(self) -> None:
        offline = f"error connecting to api.github.com {SECRET}"
        for case in (
            {"code": 1, "out": github(comment(GOOD)), "err": SECRET},
            {"code": 1, "err": offline},
            {"raises": subprocess.TimeoutExpired(["gh", SECRET], 20, SECRET)},
            {"raises": OSError(SECRET)},
            {"raises": UnicodeDecodeError("utf-8", SECRET.encode(), 0, 1, SECRET)},
            {"out": f"<html>{SECRET}"},
            {"out": ""},
            {"out": json.dumps({"message": SECRET})},
        ):
            with self.subTest(case=case):
                self.assertEqual(self.read(**case), ([], "work: crew notes not read\n"))
                # why: the build's other GitHub reads still run after this one fails
                self.assertEqual(gh_gate.down(), "")

    def test_an_answer_nested_too_deep_gives_no_rows(self) -> None:
        # why: the depth that makes the parser raise differs by python version, so the parser is stood in for
        with mock.patch.object(engineer.json, "loads", side_effect=RecursionError):
            self.assertEqual(self.read(), ([], "work: crew notes not read\n"))

    def test_no_call_is_made_when_github_is_already_down(self) -> None:
        gh_gate.mark_down("test")
        self.assertEqual(self.read()[0], [])
        self.assertEqual(self.calls, [])


class CrewInTheBuild(unittest.TestCase):
    def sessions(self, sample: bool = False, reads: Any = None, **crew: Any) -> tuple[list[dict[str, Any]], bool]:
        answer = reads or (lambda value: lambda *_a, **_kw: value)
        gh_gate.reset()
        self.addCleanup(gh_gate.reset)
        with (
            tempfile.TemporaryDirectory() as tmp,
            contextlib.redirect_stderr(io.StringIO()),
            mock.patch.object(work.events, "now", return_value=NOW),
            mock.patch.object(work.events, "read", return_value=[]),
            mock.patch.object(work, "wiki_pages", return_value={}),
            mock.patch.object(work, "pull_requests", side_effect=answer([])),
            mock.patch.object(work, "main_ci", side_effect=answer(None)),
            mock.patch.object(work, "read_flow", side_effect=answer(None)),
            mock.patch.object(work, "hook_blocks", return_value=[]) as blocks,
            mock.patch.object(work.job_lanes, "read", side_effect=answer(job_lanes.Jobs([]))),
            mock.patch.object(work.sessions, "build", return_value=[]),
            mock.patch.object(work.decisions, "name_check", return_value=lambda _t: None),
            mock.patch.object(engineer.subprocess, "run", **crew),
        ):
            out = Path(tmp) / "work.json"
            self.assertEqual(work.main([str(out), *([] if sample else ["--no-sample"])]), 0)
            text = out.read_text(encoding="utf-8")
        blocks.assert_called_once_with(since=NOW - timedelta(days=7))
        self.assertNotIn(SECRET, text)
        data = json.loads(text)
        return data["sessions"], data["github"]

    def test_the_rows_are_in_work_json_and_nothing_else_of_the_comment(self) -> None:
        answer = github(comment(f"{GOOD}\n{SECRET}"))
        rows, _ = self.sessions(return_value=subprocess.CompletedProcess([], 0, answer, ""))
        self.assertEqual([(r["name"], r["context"]) for r in rows], [("Cloud Engineer 2", 52)])

    def test_the_call_waits_side_by_side_with_the_other_reads(self) -> None:
        together = threading.Barrier(6, timeout=5)  # why: the logs, four GitHub reads and the job records at once

        def meet(answer: Any) -> Any:
            return lambda *_a, **_kw: (together.wait(), answer)[1]

        with (
            mock.patch.object(work_load, "sample", side_effect=meet({})),
            mock.patch.object(work.events, "append"),
        ):
            rows, ok = self.sessions(
                sample=True,
                reads=meet,
                side_effect=meet(subprocess.CompletedProcess([], 0, github(comment(GOOD)), "")),
            )
        self.assertEqual((len(rows), ok), (1, True))

    def test_a_late_ps_loses_only_the_minute_s_load_sample(self) -> None:
        def late(cmd: list[str], **_: Any) -> Any:
            raise subprocess.TimeoutExpired(cmd, 10)

        real = work_load.sample
        with (
            mock.patch.object(work_load, "sample", side_effect=lambda repo: real(repo, late)),
            mock.patch.object(work.events, "append") as append,
        ):
            answer = subprocess.CompletedProcess([], 0, github(comment(GOOD)), "")
            rows, ok = self.sessions(sample=True, return_value=answer)
        self.assertEqual((len(rows), ok), (1, True))
        append.assert_not_called()

    def test_a_late_answer_leaves_the_rest_of_the_build(self) -> None:
        self.assertEqual(self.sessions(side_effect=subprocess.TimeoutExpired(["gh"], 20, SECRET)), ([], True))


if __name__ == "__main__":
    unittest.main()
