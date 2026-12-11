from __future__ import annotations

import contextlib
import importlib.util
import io
import sys
import unittest
from pathlib import Path
from types import ModuleType
from typing import Any

sys.path[:0] = [
    str(p / "tools/hartlib/src") for p in Path(__file__).resolve().parents if (p / "tools/hartlib/src").is_dir()
][:1] or sys.exit(f"no tools/hartlib/src above {__file__}")
import hartlib.root  # noqa: E402

ROOT = hartlib.root.REPO_ROOT


def load(path: Path, name: str) -> ModuleType:
    spec = importlib.util.spec_from_file_location(name, path)
    assert spec and spec.loader
    module = importlib.util.module_from_spec(spec)
    sys.modules[name] = module
    spec.loader.exec_module(module)
    return module


BASE = load(ROOT / "factory/audit/tests/land_case.py", "hart_land_retry_base")
LAND, HEAD, NEW_HEAD, TIMEOUT = BASE.LAND, BASE.HEAD, BASE.NEW_HEAD, BASE.TIMEOUT
FakeGitHub, Clock, land = BASE.FakeGitHub, BASE.Clock, BASE.land


def setUpModule() -> None:
    BASE.setUpModule()


def tearDownModule() -> None:
    BASE.tearDownModule()


def arms(gh: Any) -> list[str]:
    return [c[-1] for c in gh.calls if c[:2] == ["pr", "merge"] and "--match-head-commit" in c]


def run(gh: Any, **kw: Any) -> tuple[int, str]:
    buf, clock = io.StringIO(), Clock()
    with contextlib.redirect_stdout(buf):
        code = LAND.Lander(gh=gh, sleep=clock.sleep, clock=clock, poll=30).land(12, **kw)
    return code, buf.getvalue()


class MovedBeforeArming(unittest.TestCase):
    def test_a_branch_moved_before_arming_is_read_again_and_its_new_head_armed(self) -> None:
        moved = "gh pr merge failed (exit 1): Head branch was modified. Review and try the merge again."
        gh = FakeGitHub(arm_errors=[(moved, {"headRefOid": NEW_HEAD})])
        code, out = land(gh, watch_main=False)
        self.assertEqual(code, 0, out)
        self.assertEqual(arms(gh), [HEAD, NEW_HEAD])
        self.assertIn(f"the branch moved from {HEAD[:12]} before auto-merge was armed: arming its new head", out)
        files = [i for i, c in enumerate(gh.calls) if c[:2] == ["api", "--paginate"]]
        rearm = max(i for i, c in enumerate(gh.calls) if c[:2] == ["pr", "merge"])
        self.assertTrue(any(i < rearm for i in files[1:]), "the new head's files are read before it is armed")

    def test_a_branch_that_keeps_moving_stops_and_never_arms_an_unseen_head(self) -> None:
        moved = "gh pr merge failed (exit 1): expected head oid does not match the current head oid"
        heads = ["e" * 40, "f" * 40, NEW_HEAD, "9" * 40]
        gh = FakeGitHub(arm_errors=[(moved, {"headRefOid": h}) for h in heads])
        code, out = land(gh)
        self.assertEqual(code, LAND.REFUSED_EXIT, out)
        self.assertEqual(arms(gh), [HEAD, *heads[:3]], "each armed head was read first")
        self.assertIn(f"before auto-merge was armed, {LAND.MERGE_TRIES + 1} times", out)
        self.assertIn("Nothing was merged", out)


class MovedAtReady(unittest.TestCase):
    def test_a_head_that_moves_at_gh_pr_ready_is_checked_before_it_is_armed(self) -> None:
        shared = {"oid": "e" * 40, "messageHeadline": "other lane's work"}
        gh = FakeGitHub(before=[{}, {"headRefOid": NEW_HEAD, "commits": [shared]}])
        gh.pr["isDraft"] = True
        gh.others = [{"number": 9, "author": {"login": "lnevo"}, "commits": [shared]}]
        code, out = land(gh)
        self.assertEqual(code, LAND.REFUSED_EXIT, out)
        self.assertIn("PR #12 carries 1 commit(s) of another open PR", out)
        self.assertEqual(arms(gh), [], "the new head is never armed")

    def test_a_clean_head_that_moves_at_gh_pr_ready_is_armed(self) -> None:
        gh = FakeGitHub(before=[{}, {"headRefOid": NEW_HEAD}])
        gh.pr["isDraft"] = True
        code, out = land(gh, watch_main=False)
        self.assertEqual(code, 0, out)
        self.assertEqual(arms(gh), [NEW_HEAD])
        self.assertEqual(sum(c[:2] == ["api", "--paginate"] for c in gh.calls[: gh.calls.index(gh.merge_call())]), 2)


class FirstRead(unittest.TestCase):
    def test_a_github_or_network_error_on_the_first_read_is_read_again(self) -> None:
        for error in (
            "gh pr view failed (exit 1): GraphQL: Something went wrong while executing your query on 2026-12-07.",
            "gh pr view failed (exit 1): check your internet connection or https://githubstatus.com",
        ):
            with self.subTest(error=error):
                gh = FakeGitHub()
                answers = iter([LAND.LandError(error), LAND.LandError(error)])

                def flaky(args: list[str], gh: Any = gh, answers: Any = answers) -> str:
                    if args[:2] == ["pr", "view"] and (err := next(answers, None)) is not None:
                        raise err
                    return str(gh(args))

                code, out = run(flaky, watch_main=False)
                self.assertEqual(code, 0, out)
                self.assertEqual(out.count("reading again at the next poll"), 2)

    def test_a_graphql_error_while_armed_is_read_again_not_unwatched(self) -> None:
        gh = FakeGitHub()
        error = "gh pr view failed (exit 1): GraphQL: Something went wrong while executing your query on 2026-12-07."
        answers = iter([LAND.LandError(error)])

        def flaky(args: list[str]) -> str:
            if args[:2] == ["pr", "view"] and gh.armed and (err := next(answers, None)) is not None:
                raise err
            return str(gh(args))

        code, out = run(flaky, watch_main=False)
        self.assertEqual(code, 0, out)
        self.assertIn("reading again at the next poll", out)

    def test_a_pr_unreadable_from_the_start_is_refused_after_the_wait(self) -> None:
        def down(args: list[str]) -> str:
            raise LAND.LandError(TIMEOUT)

        code, out = run(down)
        self.assertEqual(code, LAND.REFUSED_EXIT, out)
        self.assertIn(f"PR #12 could not be read for {LAND.MERGEABLE_WAIT} s", out)

    def test_another_gh_error_on_the_first_read_still_stops(self) -> None:
        def broken(args: list[str]) -> str:
            raise LAND.LandError("gh pr view failed (exit 1): no pull requests found for branch")

        code, out = run(broken)
        self.assertEqual(code, LAND.REFUSED_EXIT, out)
        self.assertIn("no pull requests found", out)


if __name__ == "__main__":
    unittest.main()
