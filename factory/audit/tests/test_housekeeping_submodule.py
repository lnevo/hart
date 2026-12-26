"""housekeeping moves a submodule pin a merge left behind: docs/pipeline-map/checks-and-remote.md, "Golden warm build"."""

from __future__ import annotations

import os
import subprocess
import sys
import unittest
from pathlib import Path
from typing import Any
from unittest import mock

sys.path[:0] = [
    str(p / "tools/hartlib/src") for p in Path(__file__).resolve().parents if (p / "tools/hartlib/src").is_dir()
][:1] or sys.exit(f"no tools/hartlib/src above {__file__}")
import hartlib.root  # noqa: E402

hartlib.root.use("factory/audit/tests", "factory")
import ship_merge as MERGE  # noqa: E402
import test_housekeeping as T  # noqa: E402
from repo_template import cloned_repo, shared  # noqa: E402

HK = T.HK
SUB = "external/plugin"
FILE_OK = ("-c", "protocol.file.allow=always")
WHO = ("-c", "user.name=t", "-c", "user.email=t@example.invalid")


def git(*args: str, cwd: Path) -> str:
    return T.git(*FILE_OK, *WHO, *args, cwd=cwd)


def commit(repo: Path, name: str) -> str:
    (repo / name).write_text(name, encoding="utf-8")
    git("add", name, cwd=repo)
    git("commit", "-q", "-m", name, cwd=repo)
    return git("rev-parse", "HEAD", cwd=repo)


class SubmodulePin(unittest.TestCase):
    @staticmethod
    def build(base: Path) -> None:
        sub_origin, sub_work = base / "sub.git", base / "sub"
        git("init", "-q", "--bare", "-b", "main", str(sub_origin), cwd=base)
        git("clone", "-q", str(sub_origin), str(sub_work), cwd=base)
        git("checkout", "-q", "-b", "main", cwd=sub_work)
        old, new = commit(sub_work, "a"), commit(sub_work, "b")
        git("push", "-q", "origin", "main", cwd=sub_work)
        cloned_repo(base)
        repo = base / "repo"
        git("submodule", "add", "-q", str(sub_origin), SUB, cwd=repo)
        git("-C", SUB, "checkout", "-q", "--detach", old, cwd=repo)
        git("add", SUB, cwd=repo)
        git("commit", "-q", "-m", "pin old", cwd=repo)
        git("push", "-q", "origin", "main", cwd=repo)
        git("worktree", "add", "-q", "-b", "agent/claude/wt", str(base / "wt"), cwd=repo)
        other = base / "other"
        git("clone", "-q", "--recurse-submodules", str(base / "origin.git"), str(other), cwd=base)
        git("-C", SUB, "checkout", "-q", "--detach", new, cwd=other)
        git("add", SUB, cwd=other)
        git("commit", "-q", "-m", "pin new", cwd=other)
        git("push", "-q", "origin", "main", cwd=other)
        git("fetch", "-q", "origin", cwd=repo)
        git("merge", "-q", "--ff-only", "origin/main", cwd=repo)  # why: what make land did before this fix

    def setUp(self) -> None:
        file_ok = {"GIT_CONFIG_COUNT": "1", "GIT_CONFIG_KEY_0": "protocol.file.allow", "GIT_CONFIG_VALUE_0": "always"}
        self.enterContext(mock.patch.dict(os.environ, file_ok))  # why: HK.run_cmd's git calls fetch over file:// too
        self.base = shared(self.build).fresh()
        self.repo, self.tree = self.base / "repo", self.base / "wt"
        self.old, self.new = git("rev-parse", "main~1", "main", cwd=self.base / "sub").split()
        self.tip = git("rev-parse", "HEAD", cwd=self.base / "other")

    def sub_head(self) -> str:
        return git("-C", SUB, "rev-parse", "HEAD", cwd=self.repo)

    def test_a_pin_left_behind_by_the_merge_moves_and_the_warm_build_starts(self) -> None:
        self.assertEqual(self.old, self.sub_head())
        self.assertEqual("", HK.MainCheckout.of(self.tree, HK.run_cmd).blocker())
        calls: list[list[str]] = []

        def run(args: list[str], cwd: object, timeout: float) -> subprocess.CompletedProcess[str]:
            if args[0] == "git":
                return HK.run_cmd(args, cwd, timeout)
            calls.append(list(args))
            return subprocess.CompletedProcess(args, 0, "golden warm: started", "")

        (self.repo / HK.WARM).parent.mkdir(parents=True)
        (self.repo / HK.WARM).write_text("", encoding="utf-8")
        lines: list[str] = HK.fast_forward_main(self.tree, run=run)[1] + HK.warm_golden(self.tree, run)[1]
        self.assertIn(f"main checkout: up to date with origin/main; submodule(s) {SUB} moved to their pins", lines)
        self.assertIn("golden warm: started", lines)
        self.assertEqual(self.new, self.sub_head())
        self.assertEqual("", git("status", "--porcelain", "--untracked-files=no", cwd=self.repo))

    def test_the_pin_moves_with_a_fast_forward_too(self) -> None:
        git("reset", "-q", "--hard", "HEAD~1", cwd=self.repo)  # why: HEAD~1 pins the commit the submodule holds
        self.assertEqual("", git("status", "--porcelain", "--untracked-files=no", cwd=self.repo))
        self.assertEqual(
            [f"main checkout: fast-forwarded 1 commit(s) to origin/main; submodule(s) {SUB} moved to their pins"],
            HK.fast_forward_main(self.tree)[1],
        )
        self.assertEqual(self.tip, git("rev-parse", "HEAD", cwd=self.repo))
        self.assertEqual(self.new, self.sub_head())
        self.assertEqual(["main checkout: up to date with origin/main"], HK.fast_forward_main(self.tree)[1])

    def assert_blocked(self) -> None:
        main: Any = HK.MainCheckout.of(self.tree, HK.run_cmd)
        self.assertEqual("has changes to tracked files", main.blocker())
        self.assertEqual(
            ["main checkout: not fast-forwarded: has changes to tracked files"], HK.fast_forward_main(self.tree)[1]
        )

    def test_a_submodule_with_edits_of_its_own_still_blocks(self) -> None:
        (self.repo / SUB / "a").write_text("edited", encoding="utf-8")
        self.assert_blocked()
        self.assertEqual(self.old, self.sub_head())

    def test_a_submodule_on_a_commit_no_remote_branch_holds_still_blocks(self) -> None:
        local = commit(self.repo / SUB, "local")
        self.assert_blocked()
        self.assertEqual(local, self.sub_head())

    def test_a_staged_pin_change_still_blocks(self) -> None:
        git("add", SUB, cwd=self.repo)
        self.assert_blocked()

    def test_a_submodule_with_a_branch_checked_out_still_blocks(self) -> None:
        git("-C", SUB, "checkout", "-q", "-b", "trial", cwd=self.repo)
        self.assert_blocked()
        self.assertEqual(self.old, self.sub_head())

    def refs(self) -> list[str]:
        listed = git("-C", SUB, "for-each-ref", "--format=%(refname:lstrip=2)", "refs/remotes", cwd=self.repo)
        return listed.splitlines()

    def test_a_landing_leaves_a_submodule_with_work_of_its_own_alone_and_names_why(self) -> None:
        def in_sub(*args: str) -> None:
            git("-C", SUB, *args, cwd=self.repo)

        left = f"submodule pins: left alone, {SUB} "
        for work, said in (
            (lambda: in_sub("checkout", "-q", "-b", "trial"), f"{left}is on the branch trial"),
            (lambda: (self.repo / SUB / "a").write_text("edited", encoding="utf-8"), f"{left}has edits"),
            (lambda: commit(self.repo / SUB, "local"), f"{left}is at a commit no remote branch holds"),
            (lambda: None, "submodule pins: updated"),
            (lambda: in_sub("branch", "-q", "-r", "-d", *self.refs()), "submodule pins: updated"),
            (lambda: commit(self.repo / SUB, "more"), f"{left}is at a commit no remote branch holds"),
            (lambda: git("submodule", "deinit", "-q", "-f", SUB, cwd=self.repo), "submodule pins: updated"),
        ):
            with self.subTest(said=said), mock.patch.object(MERGE.ship_tidy, "SUBMODULES", (SUB,)):
                in_sub("checkout", "-q", "-f", "--detach", self.old)
                work()
                before = self.sub_head() if (self.repo / SUB / ".git").exists() else ""
                self.assertEqual(said, MERGE.update_pins(self.repo))
                self.assertEqual(self.new if "updated" in said else before, self.sub_head())

    def bump(self, name: str) -> str:
        # why: a new submodule commit, pushed, and origin/main of the repo pinned to it
        sub_work, other = self.base / "sub", self.base / "other"
        sha = commit(sub_work, name)
        git("push", "-q", "origin", "main", cwd=sub_work)
        git("pull", "-q", "--ff-only", cwd=other)
        git("-C", SUB, "fetch", "-q", "origin", cwd=other)
        git("-C", SUB, "checkout", "-q", "--detach", sha, cwd=other)
        git("commit", "-q", "-am", f"pin {name}", cwd=other)
        git("push", "-q", "origin", "main", cwd=other)
        return sha

    def test_a_commit_that_only_a_merged_branch_pinned_stays_and_a_landing_moves_an_old_pin_of_main(self) -> None:
        lost, other = commit(self.repo / SUB, "lost"), self.base / "other"
        third = commit(self.base / "sub", "c")
        git("push", "-q", "origin", "main", cwd=self.base / "sub")
        git("checkout", "-q", "-b", "lane", cwd=other)
        for sha in (lost, third):
            git("update-index", "--cacheinfo", f"160000,{sha},{SUB}", cwd=other)
            git("commit", "-q", "-m", f"pin {sha}", cwd=other)
        git("checkout", "-q", "main", cwd=other)
        git("merge", "-q", "--no-ff", "-m", "merge lane", "lane", cwd=other)
        git("push", "-q", "origin", "main", cwd=other)
        git("fetch", "-q", "origin", cwd=self.repo)
        git("merge", "-q", "--ff-only", "origin/main", cwd=self.repo)
        self.assert_blocked()
        with mock.patch.object(MERGE.ship_tidy, "SUBMODULES", (SUB,)):
            left = f"submodule pins: left alone, {SUB} is at a commit no remote branch holds"
            self.assertEqual((left, lost), (MERGE.update_pins(self.repo), self.sub_head()))
            fourth = self.bump("d")
            git("fetch", "-q", "origin", cwd=self.repo)
            git("merge", "-q", "--ff-only", "origin/main", cwd=self.repo)
            git("-C", SUB, "fetch", "-q", "origin", cwd=self.repo)
            git("-C", SUB, "checkout", "-q", "--detach", third, cwd=self.repo)
            git("-C", SUB, "branch", "-q", "-r", "-d", *self.refs(), cwd=self.repo)
            self.assert_blocked()  # why: housekeeping moves only a commit that a remote branch holds
            self.assertEqual(("submodule pins: updated", fourth), (MERGE.update_pins(self.repo), self.sub_head()))

    def test_a_second_pin_move_finds_the_first_one_on_a_remote_branch(self) -> None:
        third = self.bump("c")  # why: the submodule's remote branches end before it; only the pin's fetch moves them
        self.assertIn("moved to their pins", HK.fast_forward_main(self.tree)[1][0])
        self.assertEqual(third, self.sub_head())
        fourth = self.bump("d")
        self.assertEqual(
            [f"main checkout: fast-forwarded 1 commit(s) to origin/main; submodule(s) {SUB} moved to their pins"],
            HK.fast_forward_main(self.tree)[1],
        )
        self.assertEqual(fourth, self.sub_head())

    def test_a_pin_no_remote_serves_is_one_line_and_the_warm_build_says_why_in_its_log(self) -> None:
        self.bump("c")
        git("-C", SUB, "remote", "set-url", "origin", str(self.base / "gone.git"), cwd=self.repo)
        line = HK.fast_forward_main(self.tree)[1][0]
        self.assertTrue(line.startswith(f"main checkout: fast-forwarded 1 commit(s) to origin/main; {SUB} not moved"))
        self.assertIn(f"{SUB} not moved to its pin (GitCommandError: git -C failed", line)
        self.assertEqual(self.old, self.sub_head())
        (self.repo / HK.WARM).parent.mkdir(parents=True)
        (self.repo / HK.WARM).write_text("", encoding="utf-8")
        log = self.base / "warm.log"
        said = f"golden warm: not started: submodule(s) {SUB} not at their pins (see the fast-forward)"
        self.assertEqual([said], HK.warm_golden(self.tree, HK.run_cmd, log)[1])
        self.assertTrue(log.read_text(encoding="utf-8").rstrip().endswith(said))

    def test_one_submodule_that_cannot_move_leaves_the_others_free_to(self) -> None:
        class Main:
            def moved_pins(self) -> list[str]:
                return ["a", "b"]

            def git(self, *args: str) -> str:
                if args[-1] == "a" or "a" in args[:2]:
                    raise HK.GitCommandError("git -C failed: refused")
                return "160000 commit abc\tb" if args[0] == "ls-tree" else ""

            path = Path("/nowhere")

        self.assertEqual(
            "; submodule(s) b moved to their pins; a not moved to its pin (GitCommandError: git -C failed: refused)",
            HK.update_pins(Main()),  # type: ignore[arg-type]
        )

    def test_only_a_github_ssh_url_has_an_https_fallback(self) -> None:
        for url, want in (
            ("git@github.com:o/r.git", "https://github.com/o/r.git"),
            ("ssh://git@github.com/o/r.git", "https://github.com/o/r.git"),
            ("https://github.com/o/r.git", ""),
            ("/tmp/r.git", ""),
        ):
            self.assertEqual(want, HK.https_url(url))


if __name__ == "__main__":
    unittest.main()
