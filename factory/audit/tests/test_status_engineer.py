# why: one context reading per Engineer, from its NOTES.md or its comment on PR #2780; every text here is made up
import contextlib
import io
import json
import subprocess
import sys
import unittest
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

sys.path[:0] = [
    str(p / "tools/hartlib/src") for p in Path(__file__).resolve().parents if (p / "tools/hartlib/src").is_dir()
][:1] or sys.exit(f"no tools/hartlib/src above {__file__}")
import hartlib.root  # noqa: E402

hartlib.root.use("factory/status", "factory/agent")
import engineer  # noqa: E402
import gh_gate  # noqa: E402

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


class CrewRows(unittest.TestCase):
    def test_only_the_first_line_is_read_and_all_of_it_must_match(self) -> None:
        for body in (
            f"Hello\n{GOOD}",
            f"\n{GOOD}",
            f" {GOOD}",
            f"> {GOOD}",
            f"{GOOD} ",
            f"{GOOD} {SECRET}",
            f"x{GOOD}",
        ):
            with self.subTest(body=body):
                self.assertEqual(engineer.rows([comment(body)], NOW), [])
        self.assertEqual(len(engineer.rows([comment(f"{GOOD}\r\nContext: 9% {SECRET}")], NOW)), 1)
        self.assertNotIn(SECRET, repr(engineer.rows([comment(f"{GOOD}\n{SECRET}")], NOW)))


class CrewCall(unittest.TestCase):
    def setUp(self) -> None:
        gh_gate.reset()
        self.addCleanup(gh_gate.reset)

    def read(self, out: str = "[]", code: int = 0, err: str = "", raises: Exception | None = None):
        def real(cmd: list[str], **_kw: Any) -> subprocess.CompletedProcess[str]:
            if raises is not None:
                raise raises
            return subprocess.CompletedProcess(cmd, code, out, err)

        said = io.StringIO()
        with contextlib.redirect_stderr(said), contextlib.redirect_stdout(said):
            got = engineer.read(NOW, real)
        return got, said.getvalue()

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
                self.assertEqual(self.read(**case), ([], ""))
                # why: the build's other GitHub reads still run after this one fails
                self.assertEqual(gh_gate.down(), "")


if __name__ == "__main__":
    unittest.main()
