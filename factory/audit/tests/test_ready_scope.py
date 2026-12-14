"""Lane F13 of wiki/projects/process-followups.md: make ready files multi-PR work under a project up front."""

from __future__ import annotations

import json
import subprocess
import sys
import tempfile
import unittest
from collections.abc import Sequence
from datetime import datetime, timedelta, timezone
from pathlib import Path

sys.path[:0] = [
    str(p / "tools/hartlib/src") for p in Path(__file__).resolve().parents if (p / "tools/hartlib/src").is_dir()
][:1] or sys.exit(f"no tools/hartlib/src above {__file__}")
import hartlib.root  # noqa: E402

hartlib.root.use("factory/agent")
import ready  # noqa: E402
import ready_lane as RL  # noqa: E402
import ready_text as RT  # noqa: E402
import ready_tools  # noqa: E402

SESSION = "session_0162gHsPvsx8RN8ajyczyWgM"
OTHER = "session_9zzOtherSession"
NOW = datetime(2026, 12, 11, 18, 0, tzinfo=timezone.utc)
BRANCH = "agent/claude/passkey-x"
ADR = "wiki/decisions/ADR-045-passkey-login.md"
NEW_PAGE = "wiki/projects/passkey-login.md"
FILED = "Plain body.\n\nProposed: passkey-x"  # why: D1214-d939: a new Unowned PR names its branch topic


def at(hours_ago: float) -> str:
    return (NOW - timedelta(hours=hours_ago)).strftime("%Y-%m-%dT%H:%M:%SZ")


def pr(number: int, state: str = "OPEN", session: str = SESSION, lane: str = "Lane: U-1 of unowned", **kw: str):
    body = f"{lane}\n\nWork.\n\nhttps://claude.ai/code/{session}"
    return {
        "number": number,
        "state": state,
        "body": body,
        "mergedAt": "",
        "headRefName": f"agent/claude/t{number}",
        **kw,
    }


class FakeGh:
    def __init__(
        self, prs: list | None = None, code: int = 0, stdout: str | None = None, error: Exception | None = None
    ):
        self.calls: list[list[str]] = []
        self.out = json.dumps(prs or []) if stdout is None else stdout
        self.code, self.error = code, error

    def __call__(self, args: Sequence[str]) -> subprocess.CompletedProcess[str]:
        self.calls.append(list(args))
        if self.error:
            raise self.error
        return subprocess.CompletedProcess(list(args), self.code, self.out, "gh: HTTP 502" if self.code else "")


def gate(gh: FakeGh, body: str = "Plain body.", line: str = "", added: tuple[str, ...] = (), oneoff: bool = False):
    said: list[str] = []
    got = RL.scope_gate(RL.Scope(body, line, added, SESSION, BRANCH), gh, oneoff, said.append, NOW)
    return got, said


class AddedProjectPage(unittest.TestCase):
    def test_a_page_the_pr_adds_gets_p0_before_it_merges(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            (root / "wiki/projects").mkdir(parents=True)  # why: main has no passkey-login page yet
            line = RL.project_lane_line([NEW_PAGE, ADR, "factory/x.py"], BRANCH, root, [])
        self.assertEqual(line, f"Lane P0 of {NEW_PAGE}")
        gh = FakeGh([pr(5)])
        got, _ = gate(gh, line=line, added=(NEW_PAGE, ADR))
        self.assertEqual(got, "Plain body.")
        self.assertEqual(gh.calls, [])


class AdrTrigger(unittest.TestCase):
    def test_an_unowned_pr_that_adds_an_adr_is_refused(self) -> None:
        gh = FakeGh()
        with self.assertRaises(RT.ReadyError) as caught:
            gate(gh, added=(ADR, "factory/x.py"))
        self.assertIn("Are we working on passkey-x as a project?", str(caught.exception))
        self.assertIn(ADR, str(caught.exception))
        self.assertIn("ONEOFF=1", str(caught.exception))
        self.assertEqual(gh.calls, [])

    def test_a_body_lane_u_line_is_still_unowned(self) -> None:
        with self.assertRaises(RT.ReadyError):
            gate(FakeGh(), body="Lane: U-12 of unowned\n\nx", added=(ADR,))

    def test_the_decisions_readme_is_no_adr(self) -> None:
        self.assertEqual(gate(FakeGh(), added=("wiki/decisions/README.md",))[0], FILED)


class SameSessionTrigger(unittest.TestCase):
    def test_an_open_unowned_pr_of_this_session_refuses(self) -> None:
        gh = FakeGh([pr(2234), pr(2240, state="MERGED", mergedAt=at(2))])
        with self.assertRaises(RT.ReadyError) as caught:
            gate(gh)
        self.assertIn("#2234, #2240", str(caught.exception))
        self.assertEqual(gh.calls[0][:5], list(RT.SESSION_LIST_HEAD))
        self.assertEqual(gh.calls[0][5], f"{SESSION} in:body")

    def test_old_merges_other_sessions_this_branch_and_project_prs_pass(self) -> None:
        prs = [
            pr(1, state="MERGED", mergedAt=at(30)),
            pr(2, session=OTHER),
            pr(3, headRefName=BRANCH),
            pr(4, lane="Lane F13 of wiki/projects/process-followups.md"),
            pr(5, state="CLOSED"),
        ]
        self.assertEqual(gate(FakeGh(prs)), (FILED, []))

    def test_lane_u_without_a_colon_counts(self) -> None:
        with self.assertRaises(RT.ReadyError):
            gate(FakeGh([pr(7, lane="Lane U-7 of unowned")]))


class OneOff(unittest.TestCase):
    def test_oneoff_ships_and_records_why_in_the_body(self) -> None:
        got, said = gate(FakeGh([pr(2234)]), added=(ADR,), oneoff=True)
        self.assertTrue(got.startswith(FILED + "\n\n" + RL.ONEOFF_LINE), got)
        self.assertIn(ADR, got)
        self.assertEqual(len(said), 1)

    def test_oneoff_on_a_same_session_trigger(self) -> None:
        got, _ = gate(FakeGh([pr(2234)]), oneoff=True)
        self.assertIn("#2234", got)

    def test_oneoff_with_no_body_still_needs_a_body(self) -> None:
        for body in ("", "  \n"):
            with self.subTest(body=body), self.assertRaises(RT.ReadyError) as caught:
                gate(FakeGh([pr(2234)]), body=body, added=(ADR,), oneoff=True)
            self.assertEqual(str(caught.exception), RT.BODY_NEEDED)


class GhFailure(unittest.TestCase):
    def test_a_gh_failure_says_one_line_and_never_refuses(self) -> None:
        for gh in (FakeGh(code=1), FakeGh(stdout="not json"), FakeGh(error=OSError("no gh")), FakeGh(stdout="{}")):
            with self.subTest(out=gh.out, code=gh.code):
                got, said = gate(gh)
                self.assertEqual(got, FILED)
                self.assertLessEqual(len(said), 1)

    def test_a_refused_gh_call_never_refuses(self) -> None:
        got, said = gate(FakeGh(error=RT.ReadyError("make ready does not run gh x")))
        self.assertEqual((got, len(said)), (FILED, 1))

    def test_no_session_makes_no_call(self) -> None:
        gh = FakeGh([pr(1)])
        got = RL.scope_gate(RL.Scope("b", "", (), "", BRANCH), gh, False, print, NOW)
        self.assertEqual((got, gh.calls), ("b\n\nProposed: passkey-x", []))


class ProjectFiled(unittest.TestCase):
    def test_a_project_pr_is_never_refused(self) -> None:
        gh = FakeGh([pr(2234)])
        for body, line in (
            ("Lane F13 of wiki/projects/process-followups.md\n\nx", ""),
            ("Lane: P-L3 of wiki/projects/repo-trim.md\n\nx", ""),
            ("x", "Lane P0 of wiki/projects/passkey-login.md"),
        ):
            with self.subTest(body=body, line=line):
                self.assertEqual(gate(gh, body=body, line=line, added=(ADR,))[0], body)
        self.assertEqual(gh.calls, [])

    def test_an_open_pr_or_pr_n_skips_the_trigger(self) -> None:
        req = RT.Request(("x",), "m", body="b", pr=12)
        self.assertIs(ready.check_scope(Path("."), ready_tools.Tools(), req, BRANCH, RT.Attribution((), ())), req)


class GhAllowlist(unittest.TestCase):
    def test_only_the_session_search_is_allowed(self) -> None:
        good = [*RT.SESSION_LIST_HEAD, f"{SESSION} in:body", *RT.SESSION_LIST_TAIL]
        self.assertTrue(ready_tools.session_list(good))
        for bad in (
            [*RT.SESSION_LIST_HEAD, "author:x in:body", *RT.SESSION_LIST_TAIL],
            [*RT.SESSION_LIST_HEAD, f"{SESSION} in:body", "--limit", "1000"],
            [*RT.SESSION_LIST_HEAD, SESSION, *RT.SESSION_LIST_TAIL],
            ["pr", "list", "--state", "open", "--search", f"{SESSION} in:body", *RT.SESSION_LIST_TAIL],
        ):
            with self.subTest(bad=bad), self.assertRaises(RT.ReadyError):
                ready_tools.Tools().gh(Path("."), bad)

    def test_oneoff_is_a_flag_and_a_make_variable(self) -> None:
        self.assertTrue(ready.build_parser().parse_args(["--oneoff"]).oneoff)
        self.assertIn("ONEOFF", ready.MAKE_VARS)


if __name__ == "__main__":
    unittest.main()
