from __future__ import annotations

import contextlib
import importlib.util
import io
import json
import shutil
import subprocess
import sys
import tempfile
import unittest
from collections.abc import Sequence
from pathlib import Path
from typing import Any
from unittest import mock


def load(path: Path, name: str) -> Any:
    spec = importlib.util.spec_from_file_location(name, path)
    assert spec is not None and spec.loader is not None
    module = importlib.util.module_from_spec(spec)
    sys.modules[name] = module
    spec.loader.exec_module(module)
    return module


T = load(Path(__file__).with_name("ready_case.py"), "hart_test_ready_base")
R, sh = T.R, T.sh
ReadyCase: Any = T.ReadyCase
ASK_NEW_PR = "this worktree's branch already has PR #7; to open another PR add NEW_PR=1 (stacked on #7)"


class BranchGitHub:
    def __init__(self) -> None:
        self.calls: list[list[str]] = []
        self.prs: dict[str, dict[str, Any]] = {}

    def __call__(self, repo: Path, args: Sequence[str]) -> subprocess.CompletedProcess[str]:
        args = list(args)
        self.calls.append(args)
        if args[:2] == ["pr", "create"]:
            head, number = args[args.index("--head") + 1], 7 + len(self.prs)
            self.prs[head] = {
                "number": number,
                "url": f"https://example.invalid/pull/{number}",
                "state": "OPEN",
                "headRefName": head,
                "isDraft": False,
                "body": "",
                "base": args[args.index("--base") + 1],
            }
            return subprocess.CompletedProcess(args, 0, "", "")
        if args[:2] == ["pr", "edit"]:
            return subprocess.CompletedProcess(args, 0, "", "")
        if args[:2] == ["pr", "view"] and args[2] in self.prs:
            return subprocess.CompletedProcess(args, 0, json.dumps(self.prs[args[2]]), "")
        return subprocess.CompletedProcess(args, 1, "", "no pull requests found")


class NewPrCase(ReadyCase):
    def setUp(self) -> None:
        super().setUp()
        self.gh = BranchGitHub()
        self.said: list[str] = []
        self.change()
        self.first = self.ship()
        self.change("b.txt", "second\n")

    def second(
        self, files: tuple[str, ...] = ("b.txt",), new_pr: bool = True, topic: str = "second", **over: Any
    ) -> Any:
        return R.ready(
            self.wt,
            R.Request(files, "fix: b", "", "Second.", topic=topic, new_pr=new_pr),
            self.tools(say=self.said.append, **over),
        )

    def branch(self) -> str:
        return str(sh("git", "branch", "--show-current", cwd=self.wt))

    def files_on(self, ref: str) -> list[str]:
        return list(sh("git", "diff", "--name-only", f"{ref}~1", ref, cwd=self.wt).split())


class Refuses(NewPrCase):
    def test_another_topic_without_new_pr_stops_before_committing(self) -> None:
        head = sh("git", "rev-parse", "HEAD", cwd=self.wt)
        with self.assertRaisesRegex(R.ReadyError, "^" + ASK_NEW_PR.replace("(", r"\(").replace(")", r"\)") + "$"):
            self.second(new_pr=False)
        self.assertEqual(head, sh("git", "rev-parse", "HEAD", cwd=self.wt))
        self.assertEqual("agent/claude/topic", self.branch())

    def test_the_same_topic_without_new_pr_adds_to_the_open_pr(self) -> None:
        shipped = self.second(new_pr=False, topic="topic")
        self.assertEqual(7, shipped.pr)
        self.assertEqual("agent/claude/topic", self.branch())

    def test_new_pr_needs_a_topic(self) -> None:
        with self.assertRaisesRegex(R.ReadyError, "NEW_PR=1 needs TOPIC="):
            self.second(topic="")

    def test_new_pr_needs_a_clean_tree_but_for_files(self) -> None:
        self.change("c.txt", "stray\n")
        with self.assertRaisesRegex(R.ReadyError, "clean tree but for FILES; also changed: c.txt"):
            self.second()
        self.assertEqual("agent/claude/topic", self.branch())

    def test_new_pr_with_the_open_prs_own_topic_stops(self) -> None:
        with self.assertRaisesRegex(R.ReadyError, "NEW_PR=1 needs a different TOPIC: agent/claude/topic .* #7"):
            self.second(topic="topic")
        self.assertEqual("agent/claude/topic", self.branch())

    def test_a_folder_in_files_does_not_cover_the_paths_beneath_it_as_staging_does_not(self) -> None:
        (self.wt / "d").mkdir()
        self.change("d/x.txt", "x\n")
        self.second(files=("d/x.txt",), new_pr=False, topic="topic")
        shutil.rmtree(self.wt / "d")
        with self.assertRaisesRegex(R.ReadyError, "clean tree but for FILES; also changed: d/x.txt"):
            self.second(files=("b.txt", "d"))
        self.second(files=("b.txt", "d/x.txt"))
        self.assertEqual(["b.txt", "d/x.txt"], self.files_on("HEAD"))

    def test_a_branch_that_exists_on_origin_is_not_reused(self) -> None:
        sh("git", "push", "-q", "origin", "HEAD:refs/heads/agent/claude/second", cwd=self.wt)
        with self.assertRaisesRegex(R.ReadyError, "agent/claude/second already exists"):
            self.second()


class Stacks(NewPrCase):
    def test_new_pr_opens_a_second_pr_stacked_on_the_open_one(self) -> None:
        first_head = sh("git", "rev-parse", "origin/agent/claude/topic", cwd=self.wt)
        shipped = self.second()
        self.assertEqual(8, shipped.pr)
        self.assertEqual("agent/claude/second", self.branch())
        self.assertEqual("agent/claude/topic", self.gh.prs["agent/claude/second"]["base"])
        self.assertEqual(shipped.head, sh("git", "rev-parse", "origin/agent/claude/second", cwd=self.wt))
        self.assertEqual(first_head, sh("git", "rev-parse", "origin/agent/claude/topic", cwd=self.wt))
        self.assertEqual(first_head, sh("git", "rev-parse", "agent/claude/topic", cwd=self.wt))
        self.assertEqual(["b.txt"], self.files_on("HEAD"))
        self.assertIn(
            "NEW_PR=1: branch agent/claude/second from agent/claude/topic's HEAD; its PR's base is "
            "agent/claude/topic, stacked on #7",
            "\n".join(self.said),
        )

    def test_a_rerun_after_a_failed_check_opens_the_pr_on_the_kept_base(self) -> None:
        with self.assertRaisesRegex(R.ReadyError, "no failed"):
            self.second(checks=(R.Step("no", ("false",)),))
        self.assertEqual("agent/claude/second", self.branch())
        self.assertEqual(8, self.second().pr)
        self.assertEqual("agent/claude/topic", self.gh.prs["agent/claude/second"]["base"])

    def test_a_rerun_after_the_kept_base_left_origin_opens_the_pr_on_main(self) -> None:
        for gone in ("deleted", "merged"):
            with self.subTest(gone=gone):
                self.setUp()
                with self.assertRaisesRegex(R.ReadyError, "no failed"):
                    self.second(checks=(R.Step("no", ("false",)),))
                if gone == "deleted":
                    sh("git", "push", "-q", "origin", "--delete", "agent/claude/topic", cwd=self.main)
                else:
                    self.merge_first_into_main()
                self.second()
                self.assertEqual("main", self.gh.prs["agent/claude/second"]["base"])
                self.assertEqual("main", R.kept_base(self.wt, "agent/claude/second"))
                self.assertIn(
                    "the kept base agent/claude/topic is gone from origin or already in main", "\n".join(self.said)
                )

    def merge_first_into_main(self) -> None:
        sh("git", "fetch", "-q", "origin", cwd=self.main)
        sh("git", "merge", "-q", "--no-edit", "origin/agent/claude/topic", cwd=self.main)
        sh("git", "push", "-q", "origin", "main", cwd=self.main)

    def test_a_first_pr_already_in_main_gives_a_pr_on_main(self) -> None:
        self.merge_first_into_main()
        self.second()
        self.assertEqual("main", self.gh.prs["agent/claude/second"]["base"])

    def test_with_no_open_pr_the_new_branch_bases_on_main(self) -> None:
        self.gh.prs.clear()
        self.second()
        self.assertEqual("agent/claude/second", self.branch())
        self.assertEqual("main", self.gh.prs["agent/claude/second"]["base"])


class MakefileNewPr(unittest.TestCase):
    def setUp(self) -> None:
        logs = tempfile.TemporaryDirectory()
        self.addCleanup(logs.cleanup)
        env = mock.patch.dict(
            "os.environ", {"HART_QUIET_LOGS": logs.name, "HART_EVENTS_DIR": "off"}
        )  # why: R.main logs each run; a test run must not reach the real event log (Process events chart)
        env.start()
        self.addCleanup(env.stop)

    def test_new_pr_reaches_the_request(self) -> None:
        if shutil.which("make") is None:
            self.skipTest("no make")
        for value, flag in (("1", True), ("", False)):
            with self.subTest(value=value):
                dry = subprocess.run(
                    ["make", "-s", "-n", "-C", str(T.ROOT), "ready", f"NEW_PR={value}"],
                    capture_output=True,
                    text=True,
                    check=True,
                ).stdout
                self.assertEqual(flag, "--new-pr" in dry)
        seen: list[Any] = []

        def fake_ready(_repo: Path, request: Any, *_: Any) -> Any:
            seen.append(request)
            raise R.ReadyError("stop here")

        with mock.patch.object(R, "ready", fake_ready), contextlib.redirect_stderr(io.StringIO()):
            R.main(["--body", "b", "--topic", "t", "--new-pr"])
            R.main(["--body", "b"])
        self.assertEqual([True, False], [r.new_pr for r in seen])


if __name__ == "__main__":
    unittest.main()
