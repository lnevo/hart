"""factory/repo/orient_overlap.py: files changed in two or more worktrees or open PRs, merge-driver paths apart, merged
branches skipped, and the lines orient prints.

Temporary repos with several worktrees stand in for hart; PR data is given as gh's JSON, so nothing here touches the
network or the real worktrees.
"""

from __future__ import annotations

import importlib.util
import json
import os
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path
from unittest import mock

sys.path[:0] = [
    str(p / "tools/hartlib/src") for p in Path(__file__).resolve().parents if (p / "tools/hartlib/src").is_dir()
][:1] or sys.exit(f"no tools/hartlib/src above {__file__}")
import hartlib.root  # noqa: E402

hartlib.root.use("factory/audit/tests")
from repo_template import RepoTemplate, forget_cached_git  # noqa: E402

ROOT = hartlib.root.REPO_ROOT
hartlib.root.use("factory/repo", "factory/agent")  # orient.py's halves, and git_cmd, as when it runs
import orient_overlap as OV  # noqa: E402


def load(path: Path, name: str):
    spec = importlib.util.spec_from_file_location(name, path)
    if spec is None or spec.loader is None:
        raise ImportError(f"cannot load {path}")
    module = importlib.util.module_from_spec(spec)
    sys.modules[name] = module  # dataclasses look the module up by name
    spec.loader.exec_module(module)
    return module


OR = load(ROOT / "factory/repo/orient.py", "hart_orient_for_overlap_test")
WT = load(ROOT / "factory/agent/worktrees.py", "hart_worktrees_for_overlap_test")


def sh(*args: str, cwd) -> str:
    return subprocess.run(args, cwd=cwd, check=True, capture_output=True, text=True).stdout.strip()


def commit(path: Path, files: dict[str, str], message: str = "c") -> None:
    for name, text in files.items():
        (path / name).parent.mkdir(parents=True, exist_ok=True)
        (path / name).write_text(text)
        sh("git", "add", name, cwd=path)
    sh("git", "commit", "-q", "-m", message, cwd=path)


class Repo(unittest.TestCase):
    """main with origin/main and a merge driver on map.json, and these worktrees:
    a: commits x.py and map.json;  b: stages x.py, edits map.json unstaged;  c: untracked new.py, on a detached HEAD
    e: cut from origin/main with no commit, untracked new.py;  d: commits x.py, merged into main with --no-ff."""

    template: RepoTemplate
    base: Path

    @classmethod
    def setUpClass(cls) -> None:
        cls.template = RepoTemplate(cls.build)
        cls.addClassCleanup(cls.template.close)

    @staticmethod
    def build(base: Path) -> None:
        base = Path(os.path.realpath(base))
        main = base / "main"
        main.mkdir()
        sh("git", "init", "-q", "-b", "main", cwd=main)
        sh("git", "config", "user.email", "t@example.com", cwd=main)
        sh("git", "config", "user.name", "t", cwd=main)
        commit(
            main,
            {
                ".gitattributes": "map.json merge=union\nplain.txt merge\n",
                "x.py": "0\n",
                "map.json": "{}\n",
                "plain.txt": "p\n",
                ".gitignore": "*.log\n",
            },
            "init",
        )
        d = Repo.add_to(base, "d")
        commit(d, {"x.py": "d\n"})
        sh("git", "merge", "-q", "--no-ff", "-m", "merge d", "agent/d", cwd=main)
        sh("git", "update-ref", "refs/remotes/origin/main", "HEAD", cwd=main)
        a = Repo.add_to(base, "a")
        commit(a, {"x.py": "a\n", "map.json": '{"a": 1}\n', "plain.txt": "a\n"})
        b = Repo.add_to(base, "b")
        (b / "x.py").write_text("b\n")
        sh("git", "add", "x.py", cwd=b)
        (b / "map.json").write_text('{"b": 1}\n')
        (b / "plain.txt").write_text("b\n")
        (b / "skip.log").write_text("ignored\n")
        c = base / "c"
        sh("git", "worktree", "add", "-q", "--detach", str(c), "origin/main", cwd=main)
        (c / "new.py").write_text("c\n")
        e = Repo.add_to(base, "e")
        (e / "new.py").write_text("e\n")
        (e / "skip.log").write_text("ignored\n")

    def setUp(self):
        # why: the copy has the same path every time, so the cached git answers of the last test must go
        forget_cached_git(WT.worktree_git)
        self.base = Path(os.path.realpath(self.template.fresh()))
        self.main = self.base / "main"
        self.d = self.base / "d"
        self.a = self.base / "a"
        self.b = self.base / "b"
        self.c = self.base / "c"
        self.cl = f"detached {self.c}"
        self.e = self.base / "e"

    @staticmethod
    def add_to(base: Path, name: str) -> Path:
        path = base / name
        sh("git", "worktree", "add", "-q", "-b", f"agent/{name}", str(path), "main", cwd=base / "main")
        return path

    def add(self, name: str) -> Path:
        return self.add_to(self.base, name)

    def report(self, prs: list[dict] | None = None) -> OV.OverlapReport:
        return OV.overlap_report(self.main, WT.worktrees(self.main), OV.parse_prs(prs or []))


class OverlapTest(Repo):
    def test_committed_staged_and_untracked_changes_clash(self):
        rep = self.report()
        got = {o.path: o.places for o in rep.clashes}
        self.assertEqual(
            got, {"x.py": ("agent/a", "agent/b"), "new.py": ("agent/e", self.cl), "plain.txt": ("agent/a", "agent/b")}
        )
        self.assertEqual(rep.notes, [])

    def test_a_merge_driver_path_auto_merges_and_plain_merge_does_not(self):
        rep = self.report()
        self.assertEqual(
            [(o.path, o.places, o.auto_merge) for o in rep.auto], [("map.json", ("agent/a", "agent/b"), True)]
        )
        self.assertNotIn("map.json", {o.path for o in rep.clashes})

    def test_a_merged_branch_is_skipped(self):
        (self.d / "new.py").write_text("left over\n")
        got = {o.path: o.places for o in self.report().clashes}
        self.assertNotIn("agent/d", got["x.py"])
        self.assertEqual(got["new.py"], ("agent/e", self.cl))

    def test_the_main_checkout_is_skipped(self):
        (self.main / "x.py").write_text("main edit\n")
        self.assertEqual({o.path: o.places for o in self.report().clashes}["x.py"], ("agent/a", "agent/b"))

    def test_prs_count_once_with_their_worktree_and_alone_otherwise(self):
        prs = [
            {"number": 7, "headRefName": "agent/a", "files": [{"path": "x.py"}, {"path": "only_on_github.py"}]},
            {"number": 9, "headRefName": "agent/remote", "files": [{"path": "x.py"}, {"path": "q.py"}]},
            {"number": "bad"},
        ]
        got = {o.path: o.places for o in self.report(prs).clashes}
        self.assertEqual(got["x.py"], ("PR #9 (agent/remote)", "agent/a (PR #7)", "agent/b"))
        self.assertNotIn("only_on_github.py", got)  # PR 7 is read from its worktree, which lacks it
        self.assertNotIn("q.py", got)

    def test_no_origin_main_compares_uncommitted_changes_only(self):
        sh("git", "update-ref", "-d", "refs/remotes/origin/main", cwd=self.main)
        rep = self.report()
        self.assertEqual({o.path: o.places for o in rep.clashes}, {"new.py": ("agent/e", self.cl)})
        self.assertEqual(rep.notes, ["origin/main not found; committed changes not compared, only uncommitted ones"])

    def test_a_worktree_that_cannot_be_read_is_a_note(self):
        real = OV.tree_changes

        def failing(tree, line):
            if tree.path == str(self.b):
                raise OV.OverlapError("git status failed in b: boom")
            return real(tree, line)

        with mock.patch.object(OV, "tree_changes", side_effect=failing):
            rep = self.report()
        self.assertEqual(rep.notes, [f"worktree {self.b} not read: git status failed in b: boom"])
        self.assertNotIn("x.py", {o.path for o in rep.clashes})

    def test_status_never_takes_another_worktrees_index_lock(self):
        with mock.patch.object(OV.subprocess, "run", wraps=subprocess.run) as run:
            self.report()
        status = [call for call in run.call_args_list if "status" in call.args[0]]
        self.assertEqual(len(status), 4)  # a, b, c and e; d is merged, so never read
        self.assertTrue(all(call.kwargs["env"]["GIT_OPTIONAL_LOCKS"] == "0" for call in status))


class OverlapsForTest(Repo):
    def test_the_callers_paths_against_the_other_worktrees(self):
        got = OV.overlaps_for(["x.py", "map.json", "lonely.py", "new.py"], self.a)
        self.assertEqual(
            [(o.path, o.places, o.auto_merge) for o in got],
            [("map.json", ("agent/b",), True), ("new.py", ("agent/e", self.cl), False), ("x.py", ("agent/b",), False)],
        )

    def test_prs_are_read_only_when_given(self):
        prs = OV.parse_prs([{"number": 9, "headRefName": "agent/remote", "files": [{"path": "q.py"}]}])
        self.assertEqual(OV.overlaps_for(["q.py"], self.e), [])
        self.assertEqual(
            [o.places for o in OV.overlaps_for(["q.py"], self.e, root=self.main, prs=prs)], [("PR #9 (agent/remote)",)]
        )


class LinesTest(unittest.TestCase):
    def rep(self, clashes: int, notes: list[str] | None = None) -> OV.OverlapReport:
        return OV.OverlapReport(
            [OV.Overlap(f"f{i}.py", ("a", "b"), False) for i in range(clashes)],
            [OV.Overlap("map.json", ("a", "b"), True)],
            notes or [],
        )

    def test_short_line(self):
        self.assertEqual(OV.short_line(self.rep(0)), [])
        self.assertEqual(OV.short_line(self.rep(0, ["x"])), ["Overlap: not checked in part (1 note(s)); make orient"])
        self.assertEqual(
            OV.short_line(self.rep(1)), ["Overlap: 1 file changed in two or more places (f0.py: a, b); make orient"]
        )
        self.assertEqual(
            OV.short_line(self.rep(5)),
            [
                "Overlap: 5 files changed in two or more places (f0.py: a, b; f1.py: a, b; f2.py: a, b; "
                "and 2 more); make orient"
            ],
        )

    def test_full_lines(self):
        self.assertEqual(
            OV.full_lines(self.rep(1, ["n"]), "2 open PRs"),
            [
                "Overlap (files changed in two or more places; local worktrees, 2 open PRs):",
                "  f0.py: a, b",
                "Auto-merges (1; a merge driver in .gitattributes joins both sides):",
                "  map.json: a, b",
                "  NOTE: n",
            ],
        )
        self.assertEqual(
            OV.full_lines(OV.OverlapReport(), "no open PRs read")[0],
            "Overlap (files changed in two or more places; local worktrees, no open PRs read): none",
        )


class OrientWiringTest(Repo):
    def setUp(self):
        super().setUp()
        # the fixture's worktrees sit beside main, not under main/.claude/worktrees/: count that folder as home
        for patch in (
            mock.patch.object(OR, "ROOT", self.main),
            mock.patch.object(OR, "ROOT_MAIN", self.main),
            mock.patch.object(OR, "WORKTREES", Path("..")),
            mock.patch.object(OR, "load_worktrees_module", return_value=WT),
        ):
            patch.start()
            self.addCleanup(patch.stop)

    def test_short_report_ends_with_the_overlap_line_and_runs_no_network(self):
        with mock.patch.object(OR, "run", side_effect=AssertionError("network part called")):
            out = OR.report(short=True, here=str(self.a))
        self.assertTrue(
            out[-1].startswith(f"Overlap: 3 files changed in two or more places (new.py: agent/e, {self.cl}; ")
        )

    def test_full_report_reads_pr_files_from_the_one_pr_call(self):
        prs = [
            {"number": 9, "title": "t", "headRefName": "agent/remote", "isDraft": False, "files": [{"path": "new.py"}]}
        ]
        calls = []

        def fake(cmd, timeout):
            calls.append(cmd)
            return (0, json.dumps(prs), "") if cmd[0] == "gh" else (0, "", "")

        with mock.patch.object(OR, "run", side_effect=fake):
            text = "\n".join(OR.report(short=False, here="/"))
        self.assertEqual(
            [c for c in calls if c[0] == "gh"][0][-1], "number,title,headRefName,isDraft,updatedAt,files,body"
        )
        self.assertEqual(sum(c[0] == "gh" for c in calls), 1)
        self.assertIn("Overlap (files changed in two or more places; local worktrees, 1 open PRs):", text)
        self.assertIn(f"  new.py: PR #9 (agent/remote), agent/e, {self.cl}", text)
        self.assertIn("  map.json: agent/a, agent/b", text)


class HomeAndLanesTest(Repo):
    def setUp(self):
        super().setUp()
        for patch in (
            mock.patch.object(OR, "ROOT", self.main),
            mock.patch.object(OR, "ROOT_MAIN", self.main),
            mock.patch.object(OR, "load_worktrees_module", return_value=WT),
        ):
            patch.start()
            self.addCleanup(patch.stop)

    def test_only_clean_idle_worktrees_outside_home_are_left_out(self):
        clean = self.add("clean")  # outside home, no commit, no change
        trees = {t.path: t for t in OR.read_trees(WT)}
        self.assertEqual(
            [OR.at_home(trees[str(p)]) for p in (self.a, self.b, self.c, clean)], [True, True, True, False]
        )  # a: commits ahead; b: staged; c: untracked
        home = self.main / ".claude/worktrees/h"
        sh("git", "worktree", "add", "-q", "-b", "agent/h", str(home), "origin/main", cwd=self.main)
        trees = {t.path: t for t in OR.read_trees(WT)}
        self.assertTrue(OR.at_home(trees[str(home)]))
        trees[str(clean)].lock = "session running"
        self.assertTrue(OR.at_home(trees[str(clean)]))
        out = OR.report(short=True, here="/")
        self.assertTrue(any(line.startswith("Overlap: 3 files") for line in out), out)

    def test_one_lane_prefixs_branches_are_grouped(self):
        home = self.main / ".claude/worktrees"
        for name in ("ux-nav", "ux-cards", "ax-gate"):
            self.add_at(home / name, f"agent/claude/{name}")
            (home / name / "shared.py").write_text(name)
        (home / "ux-nav/ux_only.py").write_text("1")
        (home / "ux-cards/ux_only.py").write_text("2")
        out = OR.report(short=True, here="/")
        line = next(l for l in out if l.startswith("Overlap:"))  # the fixture's own worktrees clash too
        self.assertIn("shared.py: agent/claude/ax-gate, agent/claude/ux-cards, agent/claude/ux-nav;", line)
        self.assertTrue(
            line.endswith(
                "; within one lane prefix: agent/claude/ux-*: 1 file(s) (ux_only.py) in "
                "agent/claude/ux-cards, agent/claude/ux-nav; make orient"
            ),
            line,
        )
        rep = OV.classify(self.main, {"q.py": ["agent/claude/ux-a (PR #3)", "PR #4 (agent/claude/ux-b)"]}, [])
        self.assertEqual((rep.clashes, list(rep.lanes)), ([], ["agent/claude/ux-"]))
        self.assertEqual(
            OV.short_line(rep),
            [
                "Overlap: none between lane prefixes; within one: agent/claude/ux-*: "
                "1 file(s) (q.py) in PR #4 (agent/claude/ux-b), agent/claude/ux-a "
                "(PR #3); make orient"
            ],
        )
        self.assertIn("Lane overlaps (1; only branches of one lane prefix share them):", OV.full_lines(rep, "0 PRs"))

    def add_at(self, path: Path, branch: str) -> None:
        sh("git", "worktree", "add", "-q", "-b", branch, str(path), "origin/main", cwd=self.main)

    def test_lane_prefixes(self):
        self.assertEqual(
            [
                OV.lane(x)
                for x in (
                    "agent/claude/ux-a",
                    "agent/a",
                    "detached wt/c",
                    "fix-x",
                    "PR #2 (agent/claude/data-masters-L3)",
                )
            ],
            ["agent/claude/ux-", None, None, "fix-", "agent/claude/data-"],
        )


class FewGitCallsTest(HomeAndLanesTest):
    def counting(self) -> tuple[list[tuple[str, ...]], object]:
        calls: list[tuple[str, ...]] = []
        real = subprocess.run

        def run(cmd, *args, **kwargs):
            if cmd and cmd[0] == "git":
                calls.append(tuple(cmd))
            return real(cmd, *args, **kwargs)

        return calls, mock.patch.object(subprocess, "run", side_effect=run)

    def test_ahead_counts_are_one_rev_list_plus_one_count_per_head_off_origin_main(self):
        more = [self.add(f"idle{i}") for i in range(4)]
        calls, patch = self.counting()
        with patch:
            trees = {t.path: t for t in OR.read_trees(WT)}
        self.assertEqual(trees[str(self.a)].ahead, 1)
        self.assertEqual([trees[str(p)].ahead for p in more], [0, 0, 0, 0])
        self.assertEqual(trees[str(self.d)].ahead, 0)
        counts = [c for c in calls if "rev-list" in c and "--count" in c]
        self.assertEqual(len(counts), 1, counts)
        self.assertEqual(sum("rev-list" in c and "--count" not in c for c in calls), 1)

    def test_the_short_report_reads_each_worktrees_status_once(self):
        for i in range(3):
            self.add_at(self.main / f".claude/worktrees/h{i}", f"agent/h{i}")
        calls, patch = self.counting()
        with patch:
            out = OR.report(short=True, here="/")
        statuses = [c for c in calls if "status" in c and str(self.main) not in c]
        folders = [c[c.index("-C") + 1] for c in statuses]
        self.assertEqual(len(folders), len(set(folders)), folders)
        self.assertTrue(any(line.startswith("Overlap:") for line in out), out)
        self.assertIsNone(OV.STATUS_CACHE)

    def test_pages_changed_reads_the_cached_status(self):
        OV.STATUS_CACHE = {}
        self.addCleanup(setattr, OV, "STATUS_CACHE", None)
        (self.e / "wiki/projects").mkdir(parents=True)
        (self.e / "wiki/projects/p.md").write_text("Status: active\n")
        tree = next(t for t in OR.read_trees(WT) if t.path == str(self.e))
        self.assertTrue(OR.pages_changed(tree))
        self.assertTrue(OR.pages_changed(tree, everywhere=True))
        self.assertFalse(OR.pages_changed(next(t for t in OR.read_trees(WT) if t.path == str(self.a))))


class GitText(unittest.TestCase):
    def test_a_failure_names_the_subcommand_and_the_folder(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            with self.assertRaisesRegex(OV.OverlapError, f"^git status failed in {tmp}: .*not a git"):
                OV.git("status", "-z", cwd=tmp)
        late = subprocess.TimeoutExpired("git", OV.GIT_TIMEOUT)
        with mock.patch.object(subprocess, "run", side_effect=late):
            with self.assertRaisesRegex(OV.OverlapError, f"^git status took over {OV.GIT_TIMEOUT} s in /x$"):
                OV.git("status", "-z", cwd="/x")


if __name__ == "__main__":
    unittest.main()
