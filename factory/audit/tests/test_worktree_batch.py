"""factory/agent/worktree_batch.py and the sweep that uses it (the sweep in wiki/AGENTS_GIT.md)."""

from __future__ import annotations

import importlib.util
import json
import os
import subprocess
import sys
import tempfile
import time
import unittest
from datetime import datetime, timedelta, UTC
from pathlib import Path
from unittest import mock

sys.path[:0] = [
    str(p / "tools/hartlib/src") for p in Path(__file__).resolve().parents if (p / "tools/hartlib/src").is_dir()
][:1] or sys.exit(f"no tools/hartlib/src above {__file__}")
import hartlib.root  # noqa: E402

ROOT = hartlib.root.REPO_ROOT


def load(path: Path, name: str):
    spec = importlib.util.spec_from_file_location(name, path)
    assert spec is not None and spec.loader is not None, path
    module = importlib.util.module_from_spec(spec)
    sys.modules[name] = module  # why: dataclasses look the module up by name
    spec.loader.exec_module(module)
    return module


WT = load(ROOT / "factory/agent/worktrees.py", "hart_worktrees_batch_test")
import worktree_batch as BATCH  # noqa: E402  (worktrees.py put its folder on sys.path)

hartlib.root.use("factory/audit/tests")
from host_case import hermetic  # noqa: E402


def sh(*args: str, cwd: str) -> str:
    return subprocess.run(args, cwd=cwd, check=True, capture_output=True, text=True).stdout.strip()


class FakeGh:
    def __init__(self, out: object = (), code: int = 0, hang: bool = False) -> None:
        self.out, self.code, self.hang, self.killed = out, code, hang, 0
        self.calls: list[list[str]] = []

    def __call__(self, cmd, **kw):
        self.calls.append(cmd)
        fake = self

        class Proc:
            returncode = fake.code

            def communicate(self, timeout=None):
                if fake.hang:
                    raise subprocess.TimeoutExpired(cmd, timeout)
                return (fake.out if isinstance(fake.out, str) else json.dumps(fake.out)), None

            def kill(self):
                fake.killed += 1

            def wait(self):
                return fake.code

        return Proc()


def pr(branch: str, state: str, oid: str = "a" * 40, number: int = 1) -> dict:
    return {
        "headRefName": branch,
        "headRefOid": oid,
        "number": number,
        "state": state,
        "mergedAt": "2026-11-01T00:00:00Z" if state == "MERGED" else None,
        "closedAt": "2026-11-01T00:00:00Z" if state != "OPEN" else None,
    }


class Search(unittest.TestCase):
    def search(self, gh: FakeGh, branches, **kw):
        with mock.patch.object(BATCH.subprocess, "Popen", gh):
            return BATCH.PrSearch("/r", branches, **kw).result()

    def test_one_gh_call_answers_every_branch_split_by_state(self) -> None:
        gh = FakeGh([pr("agent/a", "MERGED"), pr("agent/b", "CLOSED", number=7), pr("agent/c", "OPEN")])
        lists = self.search(gh, ["agent/a", "agent/b", "agent/c", None])
        self.assertEqual(len(gh.calls), 1)
        self.assertIn("head:agent/a head:agent/b head:agent/c", gh.calls[0])
        self.assertEqual(list(lists.merged), ["agent/a"])
        self.assertEqual(lists.closed["agent/b"][0]["number"], 7)
        self.assertEqual(lists.opened, frozenset({"agent/c"}))

    def test_a_longer_name_the_prefix_search_also_finds_is_dropped(self) -> None:
        lists = self.search(
            FakeGh([pr("agent/a", "MERGED"), pr("agent/ab", "MERGED"), pr("agent/ab", "OPEN")]), ["agent/a"]
        )
        self.assertEqual(list(lists.merged), ["agent/a"])
        self.assertEqual(lists.opened, frozenset())

    def test_many_branches_go_in_chunks_one_call_each(self) -> None:
        gh = FakeGh([])
        self.search(gh, [f"agent/b{i}" for i in range(30)], chunk=25)
        self.assertEqual(len(gh.calls), 2)

    def test_no_branch_makes_no_call(self) -> None:
        gh = FakeGh([])
        self.assertEqual(self.search(gh, [None]), BATCH.PrLists({}, {}, frozenset()))
        self.assertEqual(gh.calls, [])

    def test_every_doubtful_answer_is_none(self) -> None:
        for gh, why in (
            (FakeGh([], code=1), "gh failed"),
            (FakeGh("not json"), "no JSON"),
            (FakeGh({"a": 1}), "no list"),
            (FakeGh([{"state": "MERGED"}]), "no branch name"),
            (FakeGh([pr("agent/a", "MERGED")] * 3), "a full list may hide a PR"),
        ):
            self.assertIsNone(self.search(gh, ["agent/a"], limit=3), why)

    def test_a_failed_chunk_stops_the_other_chunks(self) -> None:
        gh = FakeGh([], code=1)
        self.assertIsNone(self.search(gh, [f"agent/b{i}" for i in range(30)], chunk=25))
        self.assertEqual(gh.killed, 2)

    def test_a_hung_gh_is_killed_and_answers_none(self) -> None:
        gh = FakeGh([], hang=True)
        self.assertIsNone(self.search(gh, ["agent/a"]))
        self.assertEqual(gh.killed, 1)

    def test_a_name_the_search_could_misread_asks_nothing(self) -> None:
        gh = FakeGh([])
        self.assertIsNone(self.search(gh, ["agent/a", 'agent/"x" is:open']))
        self.assertEqual(gh.calls, [])

    def test_gh_missing_answers_none(self) -> None:
        with mock.patch.object(BATCH.subprocess, "Popen", side_effect=OSError("no gh")):
            self.assertIsNone(BATCH.PrSearch("/r", ["agent/a"]).result())


class Repo(unittest.TestCase):
    def setUp(self) -> None:
        hermetic(self)
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.enterContext(mock.patch.dict(os.environ, {"HART_EVENTS_DIR": "off"}))
        self.main = os.path.realpath(tmp.name) + "/repo"
        os.makedirs(self.main)
        sh("git", "init", "-q", "-b", "main", self.main, cwd=tmp.name)
        sh("git", "config", "user.email", "t@example.invalid", cwd=self.main)
        sh("git", "config", "user.name", "t", cwd=self.main)
        Path(self.main, "a.txt").write_text("a\n")
        sh("git", "add", ".", cwd=self.main)
        sh("git", "commit", "-q", "-m", "init", cwd=self.main)
        sh("git", "update-ref", "refs/remotes/origin/main", "main", cwd=self.main)
        self.heads = {}
        for name in ("same", "pushed", "local"):
            path = f"{self.main}/.claude/worktrees/{name}"
            sh("git", "worktree", "add", "-q", "-b", f"agent/claude/{name}", path, "origin/main", cwd=self.main)
            if name != "same":
                Path(path, f"{name}.txt").write_text("x\n")
                sh("git", "add", ".", cwd=path)
                sh("git", "commit", "-q", "-m", name, cwd=path)
            self.heads[name] = sh("git", "rev-parse", "HEAD", cwd=path)
        sh("git", "update-ref", "refs/remotes/origin/agent/claude/pushed", self.heads["pushed"], cwd=self.main)
        stamp = time.time() - 7 * 3600  # why: past IDLE_OTHER, so the idle rule can remove one
        for name in self.heads:
            index = sh("git", "rev-parse", "--path-format=absolute", "--git-path", "index", cwd=self.path(name))
            os.utime(index, (stamp, stamp))

    def path(self, name: str) -> str:
        return f"{self.main}/.claude/worktrees/{name}"


class Reachable(Repo):
    def test_one_rev_list_answers_as_merge_base_does(self) -> None:
        heads = list(self.heads.values())
        for exclude in ("origin/main", "--remotes"):
            found = BATCH.reachable(self.main, heads, exclude)
            for name, head in self.heads.items():
                if exclude == "origin/main":
                    one = sh("git", "rev-list", "-n1", head, "--not", "origin/main", cwd=self.main) == ""
                else:
                    one = sh("git", "rev-list", "-n1", head, "--not", "--remotes", cwd=self.main) == ""
                self.assertEqual(found[head], one, (name, exclude))
        self.assertEqual(
            BATCH.reachable(self.main, heads, "--remotes"),
            {self.heads["same"]: True, self.heads["pushed"]: True, self.heads["local"]: False},
        )

    def test_a_short_id_is_left_to_the_one_at_a_time_call(self) -> None:
        self.assertEqual(BATCH.reachable(self.main, [self.heads["same"][:8], ""], "origin/main"), {})

    def test_git_failing_answers_none(self) -> None:
        self.assertIsNone(BATCH.reachable(self.main, ["f" * 40], "origin/main"))


class GitDir(Repo):
    def test_the_git_folder_read_from_dot_git_is_the_one_git_names(self) -> None:
        for path in (self.main, self.path("pushed")):
            want = sh("git", "rev-parse", "--path-format=absolute", "--git-dir", cwd=path)
            self.assertEqual(os.path.realpath(BATCH.read_git_dir(path)), os.path.realpath(want))
            self.assertEqual(os.path.realpath(BATCH.git_dir(path)), os.path.realpath(want))

    def test_no_checkout_reads_none_and_git_gives_nothing(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            self.assertIsNone(BATCH.read_git_dir(tmp))
            Path(tmp, ".git").write_text("gitdir: /nowhere/at/all\n")
            self.assertIsNone(BATCH.read_git_dir(tmp))
            self.assertEqual(BATCH.git_dir(tmp), "")


class SweepCalls(Repo):
    open: frozenset[str] = frozenset()

    def sweep(self, lists, landed: str = "", batch_git: bool = True):
        made, ran = [], []
        real_run = subprocess.run

        class Search:
            def __init__(self, main, branches):
                made.append(sorted(b for b in branches if b))

            def result(self):
                return lists

        def run(cmd, *a, **kw):
            ran.append(cmd)
            return real_run(cmd, *a, **kw)

        with (
            mock.patch.object(WT, "PrSearch", Search),
            mock.patch.object(WT, "warm", WT.warm if batch_git else lambda *a: None),
            mock.patch.object(
                WT, "git_dir", WT.git_dir if batch_git else lambda p: WT.git("rev-parse", "--git-dir", cwd=p)
            ),
            mock.patch.object(subprocess, "run", run),
            mock.patch.object(WT, "merged_by_branch", lambda main, limit=1000: self.lists().merged),
            mock.patch.object(WT, "open_branches", lambda main, limit=1000: self.open),
            mock.patch.object(WT.worktree_closed, "closed_by_branch", lambda main, limit=1000: {}),
            mock.patch.object(WT, "merged_prs", lambda branch, main: [{"headRefOid": "0" * 40, "mergedAt": OLD}]),
        ):
            WT._ON_BASE.clear()
            WT._ON_REMOTE.clear()
            trees = WT.worktrees(self.main)
            lines = WT.sweep_repo(
                self.main, trees, WT.SweepRun(True, [], None, WT.Clock()), WT.Scope("main", landed=landed)
            )
        return lines, made, ran

    def lists(self) -> BATCH.PrLists:
        merged = {"agent/claude/local": [{"headRefOid": self.heads["local"], "mergedAt": OLD}]}
        return BATCH.PrLists(merged, {}, frozenset())

    def test_one_search_and_two_rev_lists_for_every_worktree(self) -> None:
        lines, made, ran = self.sweep(self.lists())
        self.assertEqual(made, [["agent/claude/local", "agent/claude/pushed", "agent/claude/same"]])
        walks = [c for c in ran if "rev-list" in c and "--not" in c]
        self.assertEqual(len(walks), 2, walks)
        self.assertEqual([c for c in ran if "--is-ancestor" in c and c[-1] == "origin/main"], [])
        self.assertEqual([c for c in ran if "--git-dir" in c or "--git-path" in c], [])
        self.assertIn(f"would remove {self.path('local')} (agent/claude/local)", lines)

    def test_the_lines_match_the_one_at_a_time_path(self) -> None:
        batched, _, _ = self.sweep(self.lists())
        old, _, ran = self.sweep(None, batch_git=False)
        self.assertEqual(batched, old)
        self.assertTrue(any("--is-ancestor" in c and c[-1] == "origin/main" for c in ran), "old path asks per tree")

    def test_an_open_pr_the_search_has_not_indexed_yet_still_keeps_its_worktree(self) -> None:
        self.open = frozenset({"agent/claude/same"})
        lines, _, _ = self.sweep(self.lists())
        self.assertFalse([l for l in lines if self.path("same") in l and "remove" in l], lines)
        self.open = frozenset()
        lines, _, _ = self.sweep(self.lists())
        self.assertTrue([l for l in lines if self.path("same") in l and "remove" in l], lines)

    def test_the_landed_branch_is_asked_of_github_directly(self) -> None:
        lists = BATCH.PrLists({}, {}, frozenset())
        self.sweep(lists, landed="agent/claude/local")
        self.assertEqual(lists.merged["agent/claude/local"][0]["headRefOid"], "0" * 40)

    def test_a_submodule_with_nothing_to_sweep_never_asks_its_default_branch(self) -> None:
        ask = mock.Mock(return_value="main")
        trees = WT.worktrees(self.main)[:1]
        self.assertEqual(WT.sweep_repo(self.main, trees, WT.SweepRun(True, [], None, WT.Clock()), WT.Scope(ask)), [])
        ask.assert_not_called()


OLD = (datetime.now(UTC) - timedelta(days=2)).isoformat()


if __name__ == "__main__":
    unittest.main()
