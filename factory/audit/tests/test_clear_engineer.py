# why: make clear-engineer with fakes only; no test reaches GitHub or claude
import contextlib
import io
import json
import subprocess
import tempfile
import unittest
from datetime import UTC, datetime, timedelta
from pathlib import Path
from typing import Any
from unittest import mock

import test_status_engineer as crew

import clear_engineer

CLOUD = "Cloud Engineer 2"
NOW = datetime.now(UTC)


def said(line: str, minutes: int = 60, login: str = "lnevo", changed: int | None = None) -> dict[str, Any]:
    at, last = (f"{NOW - timedelta(minutes=m):%Y-%m-%dT%H:%M:%SZ}" for m in (minutes, changed or minutes))
    return {"author": {"login": login}, "body": f"{line}\nmore", "createdAt": at, "updatedAt": last}


class Fake:
    def __init__(self) -> None:
        self.claude = 0
        self.pages: list[str] = []
        self.ran: list[Any] = []

    def __call__(self, cmd: list[str], **kw: Any) -> subprocess.CompletedProcess[str]:
        if cmd[0] == "gh":
            return subprocess.CompletedProcess(cmd, 0, self.pages.pop(0), "")
        self.ran.append(cmd)
        return subprocess.CompletedProcess(cmd, self.claude, "", "")


class ClearEngineer(unittest.TestCase):
    def setUp(self) -> None:
        self.fake = Fake()
        self.pushed = NOW - timedelta(minutes=5)
        self.context = f"Context: 81% at {NOW - timedelta(minutes=6):%Y-%m-%d %H:%M} UTC"
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        ids = Path(tmp.name) / "engineers.json"
        ids.write_text(json.dumps({CLOUD: "session_abc", "Cloud Engineer 3": "--help"}), encoding="utf-8")
        for patch in (
            mock.patch.object(clear_engineer, "IDS", ids),
            mock.patch.object(clear_engineer.engineer.gh_gate, "run", lambda cmd, real, **kw: real(cmd, **kw)),
        ):
            patch.start()
            self.addCleanup(patch.stop)

    def clear(self, *pages: list[dict[str, Any]], name: str = CLOUD, jobs: str = "Open jobs: none", idle: str = "yes"):
        notes = f"{self.context}, {name}\nGoal: x\n{jobs}\n"
        self.fake.ran, self.fake.pages = [], []
        for i, page in enumerate(pages or ([said(f"JOB 9 RESULT ({name})")],), 1):
            more = "next" if i < len(pages) else ""
            body = json.loads(crew.github(*page, notes=notes, at=self.pushed.isoformat(), more=more))
            repo = body["data"]["repository"]
            repo[f"n{clear_engineer.engineer.NAMES.index(name)}"] = repo["n1"]
            self.fake.pages.append(json.dumps(body) if page else "")  # why: an empty page stands for a failed read
        text = io.StringIO()
        with contextlib.redirect_stdout(text), contextlib.redirect_stderr(text):
            code = clear_engineer.main(["--name", name, "--idle", idle], self.fake)
        return code, text.getvalue()

    def refused(self, want: str, *pages: list[dict[str, Any]], typed: int = 0, **kw: Any) -> None:
        code, text = self.clear(*pages, **kw)
        self.assertEqual((code, len(self.fake.ran)), (1, typed), text)
        self.assertIn(want, text)

    def test_a_cloud_engineer_is_cleared_and_not_called_proven(self) -> None:
        code, text = self.clear()
        self.assertEqual((code, self.fake.ran), (0, [["claude", "-p", "/clear", "--cloud", "session_abc"]]), text)
        self.assertIn("NOT PROVEN. Its reading before was 81%", text)

    def test_one_open_jobs_line_must_say_none(self) -> None:
        self.assertEqual(self.clear(jobs="- Open jobs: None.")[0], 0)
        for jobs in (
            "Open jobs: JOB 92",
            "Open jobs: none. A draft waits",
            "Open jobs: JOB 92\nOpen jobs: none",
            "Open jobs: none\nOpen jobs: none",
            "",
        ):
            with self.subTest(jobs=jobs):
                self.refused('one "Open jobs:" line', jobs=jobs)

    def test_a_cloud_engineer_needs_the_word_that_no_order_was_sent(self) -> None:
        self.refused("IDLE=yes", idle="")

    def test_a_newer_comment_for_it_that_is_not_its_result_refuses(self) -> None:
        for line in (
            "## JOB 94 BRIEF: Cloud Engineer 2: speed",
            "JOB 65 BRIEF, FOR ENGINEER 2 (read-only)",
            "**ORDER check time, to CLOUD ENGINEER 2** (Dispatcher)",
            "**Job brief for Cloud Engineer 2** (Dispatcher)",
            "## Change to JOB 92 (Cloud Engineer 2) and JOB 93 (Windows Engineer)",
            "JOB 72 BRIEF (THIRD READ, read-only)",
            "ORDERS for tonight",
            "ALL ENGINEERS: stop",
            "CLOUD ENGINEERS: stop",
            "ACK JOB 92 (817), Cloud Engineer 2, 22:35 EST. RESULT later",
            "## JOB 95 ACK: Cloud Engineer 2",
            "JOB 94 BRIEF: Cloud Engineer 2: post the RESULT here",
            "JOB 9 (Cloud Engineer 2): RESULT follows",
            "JOB 94 BRIEF — send RESULT to Cloud Engineer 2",
            "Job 94 brief",
            "JOB 9 RESULT: Cloud Engineer 2",
            "JOB 9 RESULT (Engineer 2)",
            "CHECK TIME PART 1 RESULT (Cloud Engineer 2; crew report)",
        ):
            with self.subTest(line=line):
                self.refused("not its result", [said(line, 30), said("JOB 9 RESULT (Cloud Engineer 2)")])

    def test_comments_for_others_do_not_stop_it_nor_do_its_result_forms(self) -> None:
        mine = said("JOB 9 RESULT (Cloud Engineer 2)")
        for line in (
            "## JOB 94 BRIEF: Cloud Engineer 1: speed",
            "**ORDER ship tests, to WINDOWS ENGINEER** (Dispatcher)",
            "Context: 47% at 2026-12-28 22:46 EST, Cloud Engineer 2",
            "ACK the addition, one helper takes the brief",
            "A note of the Chief Engineer",
        ):
            with self.subTest(line=line):
                self.assertEqual(self.clear([said(line, 30), mine])[0], 0)
        self.assertEqual(self.clear([said("JOB 94 BRIEF: Cloud Engineer 2", 30, "someone"), mine])[0], 0)
        for line in (
            "## JOB 88 RESULT (Cloud Engineer 2): deploy tests speed",
            "JOB 87 RESULT, corrected (Cloud Engineer 2; crew report, not owner approval)",
        ):
            with self.subTest(line=line):
                self.assertEqual(self.clear([said(line)])[0], 0)

    def test_a_delayed_result_does_not_hide_the_brief_of_a_later_job(self) -> None:
        late = said("JOB 93 RESULT (Cloud Engineer 2)", 5)
        for line in (
            "JOB 94 BRIEF: Cloud Engineer 2",
            "Job 94 brief for engineer 2",
            "JOB 94 BRIEF (read-only)",
            "JOB 94 (read-only) BRIEF: Cloud Engineer 2",
            "Brief: JOB 94 for Engineer 2",
        ):
            with self.subTest(line=line):
                self.refused("JOB 94 has a brief", [late, said(line, 30)])
        first = said("JOB 94 RESULT (Cloud Engineer 2)", 5)
        for jobs in ("94 and 95", "94, 95", "93, 94, and 95", "94 & 95", "94-95", "93 to 95", "94/95", "94+95"):
            with self.subTest(jobs=jobs):
                self.refused("JOB 95 has a brief", [first, said(f"ORDER, JOBS {jobs}, to CLOUD ENGINEER 2", 30)])
        self.assertEqual(self.clear([first, said("ORDER, JOBS 93 and 94, to CLOUD ENGINEER 2", 30)])[0], 0)
        self.assertEqual(self.clear([late, said("JOB 94 BRIEF: Cloud Engineer 1", 30)])[0], 0)

    def test_every_page_is_read_and_a_page_not_read_refuses(self) -> None:
        # why: JOB 93 was briefed again after JOB 94, so its own brief does not end the search
        day = 24 * 60
        page = [said("JOB 93 RESULT (Cloud Engineer 2)", 5), said("JOB 93 BRIEF: Cloud Engineer 2", 2 * day)]
        self.refused("JOB 94 has a brief", page, [said("JOB 94 BRIEF: Cloud Engineer 2", 3 * day)])
        self.assertEqual(self.clear(page, [said("JOB 92 BRIEF: Cloud Engineer 2", 3 * day)])[0], 0)
        self.refused("could not be read", page, [])

    def test_a_result_newer_than_the_notes_passes_and_an_older_brief_changed_later_does_not_hide_it(self) -> None:
        self.assertEqual(self.clear([said("JOB 9 RESULT (Cloud Engineer 2)", 1)])[0], 0)
        brief = said("JOB 9 BRIEF: Cloud Engineer 2", 90, changed=2)
        self.assertEqual(self.clear([brief, said("JOB 9 RESULT (Cloud Engineer 2)")])[0], 0)

    def test_older_pages_are_read_until_its_newest_comment_is_known(self) -> None:
        day = 24 * 60
        page = [said("other", 30), said("other", 2 * day)]
        self.refused("not its result", page, [said("JOB 9 BRIEF: Cloud Engineer 2", 3 * day)])
        self.assertEqual(self.clear(page, [said("JOB 9 RESULT (Cloud Engineer 2)", 3 * day)])[0], 0)
        self.refused("no brief or result", page)
        # why: an old result edited lately comes first; a newer brief may be on the next page
        edited = said("JOB 8 RESULT (Cloud Engineer 2)", 5 * day, changed=1)
        self.refused("not its result", [edited, *page], [said("JOB 9 BRIEF: Cloud Engineer 2", 3 * day)])

    def test_old_or_missing_notes_refuse(self) -> None:
        self.context = "Context: about 35%"
        self.refused("line 1")
        with mock.patch.object(clear_engineer.engineer, "ask", return_value=None):
            self.refused("could not be read")

    def test_an_unknown_id_or_a_refusal_by_claude_stops_there(self) -> None:
        self.refused("no session id", name="Cloud Engineer 1")
        self.refused("not a session id", name="Cloud Engineer 3")
        self.fake.claude = 1
        self.refused("tell the Superintendent", typed=1)


if __name__ == "__main__":
    unittest.main()
