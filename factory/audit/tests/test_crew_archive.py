# why: housekeeping deletes comments on PR #2780 for good; what it keeps, and that nothing goes before it is archived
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

import hartlib.root

hartlib.root.use("factory/agent")
import crew_archive

NOW = datetime(2027, 1, 10, 12, 0, tzinfo=UTC)


def said(number: int, line: str, days: float, login: str = "lnevo", edited: float | None = None) -> dict[str, Any]:
    at, last = (f"{NOW - timedelta(days=d):%Y-%m-%dT%H:%M:%SZ}" for d in (days, days if edited is None else edited))
    body = f"{line}\nmore \u2028 text"
    return {"id": number, "user": {"login": login}, "body": body, "created_at": at, "updated_at": last}


class CrewArchive(unittest.TestCase):
    def setUp(self) -> None:
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.file = Path(tmp.name) / "new/a.jsonl"
        self.live: list[dict[str, Any]] = []
        self.gone: list[int] = []
        self.fail: int | None = None
        nap = mock.patch.object(crew_archive.time, "sleep")
        self.nap = nap.start()
        self.addCleanup(nap.stop)

    def gh(self, cmd: list[str], **_: Any) -> subprocess.CompletedProcess[str]:
        if "DELETE" not in cmd:
            return subprocess.CompletedProcess(cmd, 0, json.dumps([self.live[:2], self.live[2:]]), "")
        number = int(cmd[-1].rsplit("/", 1)[1])
        if number == self.fail:
            return subprocess.CompletedProcess(cmd, 1, "", "HTTP 403: secondary rate limit")
        self.assertIn(number, self.archived())
        self.gone.append(number)
        self.live = [c for c in self.live if c["id"] != number]
        return subprocess.CompletedProcess(cmd, 0, "", "")

    def archived(self) -> list[int]:
        return [c["id"] for c in crew_archive.read_archive(self.file)]

    def go(self, dry: bool = False) -> tuple[bool, str]:
        self.gone = []
        with contextlib.redirect_stdout(io.StringIO()) as out:
            ok = crew_archive.prune(NOW, dry, self.gh, self.file)
        return ok, out.getvalue()

    def test_what_goes_and_what_stays(self) -> None:
        self.live = [
            said(1, "## JOB 1 BRIEF: Cloud Engineer 1", 9),
            said(2, "JOB 1 RESULT (Cloud Engineer 1; crew report)", 8),
            said(3, "JOB 2 BRIEF: Cloud Engineer 1", 7),
            said(4, "ACK JOB 2, Cloud Engineer 1", 7),
            said(5, "JOB 2 RESULT (Cloud Engineer 1)", 6, login="stranger"),
            said(6, "JOB 3 BRIEF: Cloud Engineer 2", 6),
            said(7, "JOB 3 RESULT (Cloud Engineer 2)", 5),
            said(8, "JOB 3 BRIEF: Cloud Engineer 2 (review fixes)", 4),
            said(9, "JOB 4 RESULT (Cloud Engineer 1), JOB 1 is finished", 3),
            said(10, "a note", 3),
            said(11, "a note, edited", 3, edited=1),
            said(12, "a note", 1.9),
            said(13, "JOB 5 ACK (Windows Engineer): JOB 1 is finished", 3),
            said(14, "JOB 5 RESULT (Windows Engineer)", 2.5),
        ]
        dry = self.go(dry=True)
        self.assertEqual((dry[0], self.gone, self.file.exists()), (True, [], False))
        self.assertIn("delete 4 comments", dry[1])
        whole = {c["id"]: c for c in self.live}
        self.assertTrue(self.go()[0])
        # why: 2 names JOB 1 only; 5 names the open JOB 2; 9 and 14 are the newest for their Engineers
        self.assertEqual(self.gone, [1, 2, 10, 13])
        self.assertEqual(crew_archive.read_archive(self.file), [whole[n] for n in self.gone])
        self.assertEqual(self.nap.call_count, 4)
        self.live.append(said(15, "a question about JOB 1", 2.1))  # why: its RESULT is in the archive only
        self.go()
        self.assertEqual(self.gone, [15])
        self.assertEqual(self.go(), (True, ""))

    def test_a_failed_delete_stops_the_run_and_the_next_one_goes_on(self) -> None:
        self.live = [said(n, "a note", 9 - n) for n in range(1, 5)]
        self.fail = 2
        ok, text = self.go()
        self.assertEqual((ok, self.gone, self.archived()), (False, [1], [1, 2, 3, 4]))
        self.assertIn("rate limit", text)
        self.fail = None
        with self.file.open("a") as out:
            out.write('{"id": 9, "cut')
        self.live[0]["updated_at"] = self.live[0]["created_at"] = "2027-01-02T00:00:00Z"
        self.assertTrue(self.go()[0])
        self.assertEqual((self.gone, self.archived()), ([2, 3, 4], [1, 2, 3, 4, 2]))

    def test_nothing_is_deleted_when_the_archive_or_the_list_fails(self) -> None:
        self.live = [said(1, "a note", 9)]
        for name, change in (("save", {"side_effect": OSError("full")}), ("save", {}), ("gh", {"return_value": "{"})):
            with self.subTest(name, **change), mock.patch.object(crew_archive, name, **change):
                self.assertEqual((self.go()[0], self.gone), (False, []))

    def test_one_run_has_a_cap(self) -> None:
        self.live = [said(n, "a note", 9) for n in range(1, 6)]
        with mock.patch.object(crew_archive, "MOST", 3):
            self.assertIn("3 comments, 2 old ones left", self.go()[1])


if __name__ == "__main__":
    unittest.main()
