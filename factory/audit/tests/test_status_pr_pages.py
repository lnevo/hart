"""Lane F13b of wiki/projects/process-followups.md: the portal files a lane under a page only an open PR adds."""

from __future__ import annotations

import io
import subprocess
import sys
import unittest
import unittest.mock
from datetime import datetime, timedelta, timezone
from pathlib import Path
from typing import Any

sys.path[:0] = [
    str(p / "tools/hartlib/src") for p in Path(__file__).resolve().parents if (p / "tools/hartlib/src").is_dir()
][:1] or sys.exit(f"no tools/hartlib/src above {__file__}")
import hartlib.root  # noqa: E402

hartlib.root.use("factory/status", "factory/agent")
import github_prs  # noqa: E402
import unowned  # noqa: E402
import work  # noqa: E402

NOW = datetime(2026, 12, 11, 12, 0, tzinfo=timezone(timedelta(hours=-5)))
OID = "a" * 40
PAGE = "# Passkey login\n\nStatus: active\nLead: hart-pk\n"
LINE = "Lane P0 of wiki/projects/passkey-login.md"


def pr(number: int, body: str = LINE, state: str = "OPEN", oid: str = OID) -> dict[str, Any]:
    return {
        "number": number,
        "title": f"PR {number}",
        "state": state,
        "headRefName": f"agent/claude/pk-{number}",
        "headRefOid": oid,
        "createdAt": "2026-12-11T15:00:00Z",
        "updatedAt": "2026-12-11T15:00:00Z",
        "mergedAt": "2026-12-11T15:00:00Z" if state == "MERGED" else None,
        "closedAt": None,
        "url": f"https://example.invalid/{number}",
        "isDraft": False,
        "body": f"{body}\n\nWork.",
    }


class Reader:
    def __init__(self, text: str = PAGE) -> None:
        self.text = text
        self.calls: list[tuple[str, str]] = []

    def __call__(self, path: str, oid: str) -> str:
        self.calls.append((path, oid))
        return self.text


class PrPages(unittest.TestCase):
    def test_a_page_only_an_open_pr_adds_is_read_at_its_head(self) -> None:
        read = Reader()
        got = unowned.pr_pages([pr(2234)], {"process-followups": "x"}, work.pr_lane, read)
        self.assertEqual(got, {"passkey-login": PAGE})
        self.assertEqual(read.calls, [("wiki/projects/passkey-login.md", OID)])

    def test_known_pages_unowned_merged_and_unread_pages_are_skipped(self) -> None:
        read = Reader()
        prs = [
            pr(1, "Lane F13 of wiki/projects/process-followups.md"),
            pr(2, "Lane: U-2 of unowned"),
            pr(3, state="MERGED"),
            pr(4, "No lane line"),
            pr(8) | {"isCrossRepository": True},
        ]
        self.assertEqual(unowned.pr_pages(prs, {"process-followups": "x"}, work.pr_lane, read), {})
        self.assertEqual(read.calls, [])
        self.assertEqual(unowned.pr_pages([pr(5)], {}, work.pr_lane, Reader("")), {})

    def test_two_prs_naming_one_page_read_it_once(self) -> None:
        read = Reader()
        unowned.pr_pages([pr(6), pr(7)], {}, work.pr_lane, read)
        self.assertEqual(len(read.calls), 1)


class Filed(unittest.TestCase):
    def test_the_pr_lane_shows_under_the_new_project_not_unowned(self) -> None:
        prs = [pr(2234)]
        pages = {**unowned.pr_pages(prs, {}, work.pr_lane, Reader())}
        ids = {p.id: [ln.id for ln in p.lanes] for p in work.build_projects([], prs, pages, now=NOW)}
        self.assertIn("P0", ids.get("passkey-login", []), ids)
        self.assertNotIn(unowned.ID, ids)

    def test_without_the_page_the_pr_stays_out_of_any_project(self) -> None:
        ids = {p.id for p in work.build_projects([], [pr(2234)], {}, now=NOW)}
        self.assertNotIn("passkey-login", ids)


class PageReader(unittest.TestCase):
    def test_reads_the_raw_page_at_the_head(self) -> None:
        run = unittest.mock.Mock(return_value=subprocess.CompletedProcess([], 0, PAGE, ""))
        self.assertEqual(github_prs.page_reader("/repo", run)("wiki/projects/passkey-login.md", OID), PAGE)
        argv = run.call_args.args[0]
        self.assertEqual(argv[:4], ["gh", "api", "-H", github_prs.RAW])
        self.assertEqual(argv[4], f"repos/{github_prs.REPO_SLUG}/contents/wiki/projects/passkey-login.md?ref={OID}")

    def test_a_gh_failure_is_empty_and_one_stderr_line(self) -> None:
        for error in (subprocess.CalledProcessError(1, "gh", stderr="404"), OSError("no gh")):
            with self.subTest(error=error), unittest.mock.patch("sys.stderr", new=io.StringIO()) as err:
                run = unittest.mock.Mock(side_effect=error)
                self.assertEqual(github_prs.page_reader("/repo", run)("wiki/projects/x.md", OID), "")
                self.assertEqual(len(err.getvalue().splitlines()), 1)

    def test_a_bad_head_or_path_makes_no_call(self) -> None:
        run = unittest.mock.Mock()
        read = github_prs.page_reader("/repo", run)
        self.assertEqual(read("wiki/projects/x.md", "main"), "")
        self.assertEqual(read("wiki/projects/../secret.md", OID), "")
        run.assert_not_called()


if __name__ == "__main__":
    unittest.main()
