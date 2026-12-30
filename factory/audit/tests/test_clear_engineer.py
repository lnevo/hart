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


def said(line: str, minutes: int = 60) -> dict[str, Any]:
    at = f"{NOW - timedelta(minutes=minutes):%Y-%m-%dT%H:%M:%SZ}"
    return {"author": {"login": "lnevo"}, "body": f"{line}\nmore", "createdAt": at, "updatedAt": at}


class Fake:
    def __init__(self) -> None:
        self.pages: list[str] = []
        self.ran: list[Any] = []

    def __call__(self, cmd: list[str], **kw: Any) -> subprocess.CompletedProcess[str]:
        if cmd[0] == "gh":
            return subprocess.CompletedProcess(cmd, 0, self.pages.pop(0), "")
        self.ran.append(cmd)
        return subprocess.CompletedProcess(cmd, 0, "", "")


class ClearEngineer(unittest.TestCase):
    def setUp(self) -> None:
        self.fake = Fake()
        self.pushed = NOW - timedelta(minutes=5)
        self.context = f"Context: 81% at {NOW - timedelta(minutes=6):%Y-%m-%d %H:%M} UTC"
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        ids = Path(tmp.name) / "engineers.json"
        ids.write_text(json.dumps({CLOUD: "session_abc"}), encoding="utf-8")
        for patch in (
            mock.patch.object(clear_engineer, "IDS", ids),
            mock.patch.object(clear_engineer.engineer.gh_gate, "run", lambda cmd, real, **kw: real(cmd, **kw)),
        ):
            patch.start()
            self.addCleanup(patch.stop)

    def clear(self, *pages: list[dict[str, Any]]):
        notes = f"{self.context}, {CLOUD}\nGoal: x\nOpen jobs: none\n"
        self.fake.ran, self.fake.pages = [], []
        for i, page in enumerate(pages or ([said(f"JOB 9 RESULT ({CLOUD})")],), 1):
            more = "next" if i < len(pages) else ""
            body = json.loads(crew.github(*page, notes=notes, at=self.pushed.isoformat(), more=more))
            repo = body["data"]["repository"]
            repo[f"n{clear_engineer.engineer.NAMES.index(CLOUD)}"] = repo["n1"]
            self.fake.pages.append(json.dumps(body) if page else "")  # why: an empty page stands for a failed read
        text = io.StringIO()
        with contextlib.redirect_stdout(text), contextlib.redirect_stderr(text):
            code = clear_engineer.main(["--name", CLOUD, "--idle", "yes"], self.fake)
        return code, text.getvalue()

    def refused(self, want: str, *pages: list[dict[str, Any]]) -> None:
        code, text = self.clear(*pages)
        self.assertEqual((code, len(self.fake.ran)), (1, 0), text)
        self.assertIn(want, text)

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

    def test_every_page_is_read_and_a_page_not_read_refuses(self) -> None:
        # why: JOB 93 was briefed again after JOB 94, so its own brief does not end the search
        day = 24 * 60
        page = [said("JOB 93 RESULT (Cloud Engineer 2)", 5), said("JOB 93 BRIEF: Cloud Engineer 2", 2 * day)]
        self.refused("JOB 94 has a brief", page, [said("JOB 94 BRIEF: Cloud Engineer 2", 3 * day)])
        self.assertEqual(self.clear(page, [said("JOB 92 BRIEF: Cloud Engineer 2", 3 * day)])[0], 0)
        self.refused("could not be read", page, [])

    def test_old_or_missing_notes_refuse(self) -> None:
        self.context = "Context: about 35%"
        self.refused("line 1")
        with mock.patch.object(clear_engineer.engineer, "ask", return_value=None):
            self.refused("could not be read")


if __name__ == "__main__":
    unittest.main()
