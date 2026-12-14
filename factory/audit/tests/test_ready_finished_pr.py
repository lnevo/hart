from __future__ import annotations

import importlib.util
import json
import subprocess
import sys
import unittest
from collections.abc import Sequence
from pathlib import Path
from typing import Any


def load(path: Path, name: str) -> Any:
    spec = importlib.util.spec_from_file_location(name, path)
    assert spec is not None and spec.loader is not None
    module = importlib.util.module_from_spec(spec)
    sys.modules[name] = module
    spec.loader.exec_module(module)
    return module


T = load(Path(__file__).with_name("ready_case.py"), "hart_test_ready_base_finished")
R, sh = T.R, T.sh
ReadyCase: Any = T.ReadyCase


class StateGitHub(T.FakeGitHub):  # type: ignore[misc,name-defined]
    def __init__(self, state: str = "", down: bool = False) -> None:
        super().__init__(open_pr=bool(state))
        self.state = state
        self.down = down

    def __call__(self, repo: Path, args: Sequence[str]) -> subprocess.CompletedProcess[str]:
        args = list(args)
        if self.down and args[:2] == ["pr", "view"]:
            self.calls.append(args)
            return subprocess.CompletedProcess(args, 1, "", "error connecting to api.github.com")
        done = super().__call__(repo, args)
        if args[:2] == ["pr", "view"] and done.returncode == 0 and self.state:
            data = json.loads(done.stdout)
            data["state"] = self.state
            return subprocess.CompletedProcess(args, 0, json.dumps(data), "")
        return done


class FinishedPr(ReadyCase):
    def ship_with(self, gh: Any) -> Any:
        self.gh = gh
        self.change()
        return self.ship()

    def assert_refused(self, state: str, text: str) -> None:
        before = sh("git", "rev-parse", "HEAD", cwd=self.wt)
        with self.assertRaisesRegex(R.ReadyError, text):
            self.ship_with(StateGitHub(state))
        self.assertEqual(before, sh("git", "rev-parse", "HEAD", cwd=self.wt))
        self.assertEqual("", sh("git", "ls-remote", "--heads", "origin", "agent/claude/topic", cwd=self.wt))
        self.assertFalse(any(c[:2] in (["pr", "create"], ["pr", "edit"]) for c in self.gh.calls))

    def test_a_merged_pr_is_refused(self) -> None:
        self.assert_refused(
            "MERGED", r"^PR #7 for this branch is already merged; start new work with make wt TOPIC=<topic>$"
        )

    def test_a_closed_pr_is_refused(self) -> None:
        self.assert_refused("CLOSED", r"^PR #7 for this branch is closed; reopen it or start a new branch$")

    def test_an_open_pr_goes_on(self) -> None:
        self.assertEqual(7, self.ship_with(StateGitHub("OPEN")).pr)

    def test_no_pr_goes_on(self) -> None:
        shipped = self.ship_with(StateGitHub())
        self.assertEqual(7, shipped.pr)
        self.assertTrue(any(c[:2] == ["pr", "create"] for c in self.gh.calls))

    def test_a_gh_failure_goes_on(self) -> None:
        with self.assertRaisesRegex(R.ReadyError, "the PR was created but gh pr view cannot find it"):
            self.ship_with(StateGitHub(down=True))  # why: it got past the start, the commit and the push
        self.assertNotEqual("", sh("git", "ls-remote", "--heads", "origin", "agent/claude/topic", cwd=self.wt))


class RefuseFinished(unittest.TestCase):
    def view(self, state: str) -> Any:
        return R.PrView(12, "https://example.invalid/pull/12", state, "agent/claude/x", False, "", "", "")

    def test_each_state(self) -> None:
        R.refuse_finished(None)
        R.refuse_finished(self.view("OPEN"))
        for state, text in (("MERGED", "#12 for this branch is already merged"), ("CLOSED", "#12 .* is closed")):
            with self.subTest(state=state), self.assertRaisesRegex(R.ReadyError, text):
                R.refuse_finished(self.view(state))


if __name__ == "__main__":
    unittest.main()
