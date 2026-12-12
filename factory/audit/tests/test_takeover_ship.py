"""Tests for factory/agent/takeover_ship.py (wiki/projects/process-reset.md, P-L46): git, gh, make ready and land stubbed."""

from __future__ import annotations

import contextlib
import io
import json
import os
import subprocess
import sys
import tempfile
import unittest
from collections.abc import Iterator
from datetime import datetime
from pathlib import Path
from typing import Any
from unittest import mock

sys.path[:0] = [
    str(p / "tools/hartlib/src") for p in Path(__file__).resolve().parents if (p / "tools/hartlib/src").is_dir()
][:1] or sys.exit(f"no tools/hartlib/src above {__file__}")
import hartlib.root  # noqa: E402

hartlib.root.use("factory/agent", "factory/repo")
import takeover_ship as ts  # noqa: E402

AT = datetime(2026, 12, 6, 22, 5, 9).astimezone()
PAGE = "# P\n\nStatus: active\nLead: hart-43, since 2026-12-05 19:20\n\nGoal: x.\n"


def branch(stamp: str, slug: str = "process-reset") -> str:
    return f"agent/claude/takeover-{slug}-{stamp}"


def pr(
    number: int, stamp: str, slug: str = "process-reset", state: str = "OPEN", name: str = "hart-x"
) -> dict[str, Any]:
    return {"number": number, "headRefName": branch(stamp, slug), "state": state, "title": ts.title(slug, name)}


class Fake:
    def __init__(self, tmp: Path, before: list[dict[str, Any]], *after: list[dict[str, Any]], number: int = 50) -> None:
        self.tmp, self.lists, self.number = tmp, [before, *after], number
        self.calls: list[list[str]] = []
        self.bodies: list[str] = []
        self.landed: list[int] = []
        self.trees: list[str] = []
        self.shipped = ("", "")
        self.resynced: list[str] = []
        self.main_moved = False
        self.main_name = "hart-43"
        self.locked: list[str] = []
        self.branches: list[str] = []

    def gh(self, args: list[str]) -> str:
        self.calls.append(args)
        return json.dumps(self.lists.pop(0)) if args[:2] == ["pr", "list"] else ""

    def worktree(self, name: str) -> Path:
        self.trees.append(name)
        tree = self.tmp / name
        (tree / "wiki/projects").mkdir(parents=True)
        (tree / "wiki/projects/process-reset.md").write_text(PAGE, encoding="utf-8")
        return tree

    def ready(self, tree: Path, title: str, body_file: Path, files: str) -> str:
        self.bodies.append(body_file.read_text(encoding="utf-8"))
        self.shipped = (title, files)
        return f"PR #{self.number} https://example.invalid/pull/{self.number}\nhead {'a' * 40}\n"

    def land(self, number: int) -> int:
        self.landed.append(number)
        return 0

    def resync(self, tree: Path, rel: str, name: str, at: datetime) -> bool:
        self.resynced.append(f"{tree.name} {rel} {name} {at:%H:%M:%S}")
        return self.main_moved

    @contextlib.contextmanager
    def lock(self, slug: str) -> Iterator[None]:
        self.locked.append(f"in {slug}")
        try:
            yield
        finally:
            self.locked.append(f"out {slug}")

    def main_lead(self, rel: str, slug: str) -> str:
        return self.main_name

    def branch_tree(self, name: str) -> Path:
        self.branches.append(name)
        return self.worktree(name.removeprefix("agent/claude/"))

    def steps(self) -> ts.Steps:
        return ts.Steps(
            gh=self.gh,
            worktree=self.worktree,
            ready=self.ready,
            land=self.land,
            resync=self.resync,
            lock=self.lock,
            main_lead=self.main_lead,
            branch_tree=self.branch_tree,
        )

    def closed(self) -> list[str]:
        return [c[2] for c in self.calls if c[:2] == ["pr", "close"]]


class Run(unittest.TestCase):
    def setUp(self) -> None:
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.tmp = Path(tmp.name)

    def test_the_job_writes_the_line_in_its_own_worktree_ships_it_and_lands_it(self) -> None:
        fake = Fake(self.tmp, [], [pr(50, "20261206-220509", name="hart-a7")])
        self.assertEqual(ts.run("process-reset", "hart-a7", AT, fake.steps()), 0)
        self.assertEqual(fake.trees, ["takeover-process-reset-20261206-220509"])
        self.assertEqual(
            fake.resynced, ["takeover-process-reset-20261206-220509 wiki/projects/process-reset.md hart-a7 22:05:09"]
        )
        self.assertIn(["pr", "list", "--state", "all"], [c[:4] for c in fake.calls])
        page = (self.tmp / fake.trees[0] / "wiki/projects/process-reset.md").read_text(encoding="utf-8")
        self.assertIn("Status: active\nLead: hart-a7, since 2026-12-06 22:05\n", page)
        self.assertEqual(fake.shipped, ("process-reset: hart-a7 takes over as lead", "wiki/projects/process-reset.md"))
        self.assertTrue(
            fake.bodies[0].startswith("Lane Takeover-20261206220509 of wiki/projects/process-reset.md: hart-a7"),
            fake.bodies[0],
        )
        self.assertNotIn("Supersedes", fake.bodies[0])
        self.assertEqual(fake.landed, [50])
        self.assertEqual(fake.closed(), [])

    def test_a_stale_home_line_is_rewritten_and_ships_in_the_takeover_pr(self) -> None:
        fake = Fake(self.tmp, [], [pr(50, "20261206-220509", name="hart-a7")])
        made = fake.worktree

        def worktree(name: str) -> Path:
            tree = made(name)
            (tree / "wiki/home.md").write_text("**Active projects:** none\n", encoding="utf-8")
            return tree

        fake.worktree = worktree  # type: ignore[method-assign]
        self.assertEqual(ts.run("process-reset", "hart-a7", AT, fake.steps()), 0)
        home = (self.tmp / fake.trees[0] / "wiki/home.md").read_text(encoding="utf-8")
        self.assertEqual("**Active projects:** [P](projects/process-reset.md)\n", home)
        self.assertEqual(fake.shipped[1], "wiki/projects/process-reset.md wiki/home.md")

    def test_the_body_line_is_a_lane_line_of_the_project(self) -> None:
        import lanes

        self.assertEqual(
            lanes.pr_lane({"body": ts.body("process-reset", "hart-a7", AT, [])}),
            ("process-reset", "Takeover-20261206220509"),
        )

    def test_a_takeover_pr_another_machine_opened_mid_job_is_closed_by_the_later_one(self) -> None:
        old = pr(40, "20261206-210000", name="hart-b1")
        other = pr(41, "20261206-210000", "slim-down")
        gone = pr(38, "20261206-200000", state="CLOSED")
        mine = pr(50, "20261206-220509", name="hart-a7")
        fake = Fake(self.tmp, [other, gone, {"number": 9, "headRefName": "agent/claude/x"}], [old, other, gone, mine])
        self.assertEqual(ts.run("process-reset", "hart-a7", AT, fake.steps()), 0)
        self.assertEqual(fake.closed(), ["40"])
        self.assertEqual(
            fake.calls[-1][-1],
            "Superseded by #50: hart-a7 took over process-reset later (make takeover); the later takeover wins.",
        )
        self.assertEqual(fake.landed, [50])

    def test_an_earlier_pr_that_cannot_be_closed_still_lets_this_pr_land(self) -> None:
        old = pr(40, "20261206-210000")
        older = pr(39, "20261206-200000")
        mine = pr(50, "20261206-220509")
        fake = Fake(self.tmp, [], [older, old, mine])
        steps = fake.steps()

        def gh(args: list[str]) -> str:
            out = fake.gh(args)
            if args[:3] == ["pr", "close", "39"]:
                raise ts.ShipError("gh pr close failed: Pull request #39 can't be closed because it was already merged")
            return out

        steps.gh = gh
        self.assertEqual(ts.run("process-reset", "hart-a7", AT, steps), 0)
        self.assertEqual(fake.closed(), ["39", "40"])
        self.assertEqual(fake.landed, [50])

    def test_an_earlier_takeover_that_finds_a_later_one_open_closes_itself_and_does_not_land(self) -> None:
        later = pr(60, "20261206-230000", name="hart-c2")
        mine = pr(50, "20261206-220509")
        fake = Fake(self.tmp, [], [mine, later])
        self.assertEqual(ts.run("process-reset", "hart-a7", AT, fake.steps()), 0)
        self.assertEqual(fake.closed(), ["50"])
        self.assertIn("Superseded by #60: hart-c2 took over process-reset later", fake.calls[-1][-1])
        self.assertEqual(fake.landed, [])

    def test_a_later_takeover_that_already_merged_closes_this_pr_too(self) -> None:
        later = pr(60, "20261206-230000", state="MERGED", name="hart-c2")
        fake = Fake(self.tmp, [], [pr(50, "20261206-220509"), later])
        self.assertEqual(ts.run("process-reset", "hart-a7", AT, fake.steps()), 0)
        self.assertEqual(fake.closed(), ["50"])
        self.assertIn("Superseded by #60: hart-c2", fake.calls[-1][-1])
        self.assertEqual((fake.landed, fake.resynced), ([], []))

    def test_an_earlier_takeover_merged_mid_job_is_merged_in_and_this_line_kept(self) -> None:
        mine = pr(50, "20261206-220509")
        merged = pr(40, "20261206-220000", state="MERGED", name="hart-b1")
        fake = Fake(self.tmp, [], [merged, mine], [merged, mine])
        fake.main_moved = True
        self.assertEqual(ts.run("process-reset", "hart-a7", AT, fake.steps()), 0)
        self.assertEqual(len(fake.resynced), 1)
        self.assertEqual([c[:2] for c in fake.calls].count(["pr", "list"]), 3)
        self.assertEqual((fake.closed(), fake.landed), ([], [50]))

    def test_a_later_takeover_seen_after_the_merge_stops_this_one_from_landing(self) -> None:
        mine = pr(50, "20261206-220509")
        later = pr(60, "20261206-230000", state="MERGED", name="hart-c2")
        fake = Fake(self.tmp, [], [mine], [mine, later])
        fake.main_moved = True
        self.assertEqual(ts.run("process-reset", "hart-a7", AT, fake.steps()), 0)
        self.assertEqual((fake.closed(), fake.landed), (["50"], []))

    def test_a_failed_resync_leaves_the_earlier_takeover_open_and_lands_nothing(self) -> None:
        old = pr(40, "20261206-210000", name="hart-b1")
        mine = pr(50, "20261206-220509")
        fake = Fake(self.tmp, [], [old, mine])
        steps = fake.steps()

        def resync(tree: Path, rel: str, name: str, at: datetime) -> bool:
            raise ts.ShipError("bringing origin/main into the tree failed (exit 1)")

        steps.resync = resync
        with self.assertRaisesRegex(ts.ShipError, "bringing origin/main"):
            ts.run("process-reset", "hart-a7", AT, steps)
        self.assertEqual((fake.closed(), fake.landed), ([], []))

    def test_the_session_name_comes_from_the_title_and_an_odd_title_gives_none(self) -> None:
        listed = [pr(60, "20261206-230000", name="hart-c2"), {**pr(61, "20261206-230001"), "title": "x", "state": "?"}]
        listed.append({**pr(62, "20261206-230002"), "title": "process-reset: hart-d3 takes over as coordinator"})
        fake = Fake(self.tmp, listed)
        found = ts.takeover_prs("process-reset", fake.steps())
        self.assertEqual(found[60], ts.TakeoverPr("20261206-230000", "OPEN", "hart-c2"))
        self.assertEqual(found[62].name, "hart-d3", "a takeover PR opened before the Lead wording")
        self.assertEqual(found[61], ts.TakeoverPr("20261206-230001", "CLOSED", ""))
        ts.close(50, 61, "", "process-reset", fake.steps())
        self.assertIn("Superseded by #61: a later session took over", fake.calls[-1][-1])

    def test_gh_list_json_that_is_not_a_list_stops(self) -> None:
        fake = Fake(self.tmp, [])
        steps = fake.steps()
        steps.gh = lambda _args: "{}"
        with self.assertRaises(ts.ShipError):
            ts.takeover_prs("process-reset", steps)

    def test_no_pr_number_from_make_ready_stops_before_any_close_or_land(self) -> None:
        fake = Fake(self.tmp, [], [])
        steps = fake.steps()
        steps.ready = lambda *_: "make ready: the static checks failed\n"
        with self.assertRaises(ts.ShipError):
            ts.run("process-reset", "hart-a7", AT, steps)
        self.assertEqual((fake.closed(), fake.landed), ([], []))

    def test_gh_list_that_is_not_json_stops_before_the_worktree(self) -> None:
        fake = Fake(self.tmp, [], [])
        steps = fake.steps()
        steps.gh = lambda _args: "not json"
        with self.assertRaises(ts.ShipError):
            ts.run("process-reset", "hart-a7", AT, steps)
        self.assertEqual(fake.trees, [])

    def test_only_branches_of_this_project_with_a_full_stamp_count(self) -> None:
        self.assertEqual(ts.stamp_of(branch("20261206-220509"), "process-reset"), "20261206-220509")
        self.assertEqual(ts.stamp_of(branch("20261206-220509", "process-reset-2"), "process-reset"), "")
        self.assertEqual(ts.stamp_of("agent/claude/takeover-process-reset-today", "process-reset"), "")


class Idempotent(unittest.TestCase):
    def setUp(self) -> None:
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.tmp = Path(tmp.name)

    def run_job(self, fake: Fake, name: str = "hart-a7") -> tuple[int, str]:
        out = io.StringIO()
        with contextlib.redirect_stdout(out):
            code = ts.run("process-reset", name, AT, fake.steps())
        return code, out.getvalue()

    def test_a_second_run_for_the_same_lead_names_the_open_pr_and_opens_none(self) -> None:
        fake = Fake(self.tmp, [pr(40, "20261206-220449", name="hart-a7")])
        code, out = self.run_job(fake)
        self.assertEqual(code, 0)
        self.assertIn("takeover PR #40 of wiki/projects/process-reset.md is already open and names hart-a7", out)
        self.assertEqual((fake.trees, fake.bodies, fake.landed, fake.closed()), ([], [], [], []))
        self.assertEqual(fake.locked, ["in process-reset", "out process-reset"])

    def test_a_run_for_another_lead_updates_the_open_pr_instead_of_opening_one(self) -> None:
        held = pr(40, "20261206-210000", name="hart-b1")
        fake = Fake(self.tmp, [held], [held], number=40)
        code, out = self.run_job(fake)
        self.assertEqual(code, 0)
        self.assertEqual(fake.branches, ["agent/claude/takeover-process-reset-20261206-210000"])
        page = (self.tmp / "takeover-process-reset-20261206-210000/wiki/projects/process-reset.md").read_text()
        self.assertIn("Lead: hart-a7, since 2026-12-06 22:05\n", page)
        self.assertTrue(fake.bodies[0].startswith("Lane Takeover-20261206210000 of"), fake.bodies[0])
        self.assertIn(["pr", "edit", "40", "--title", "process-reset: hart-a7 takes over as lead"], fake.calls)
        self.assertEqual(
            (fake.trees, fake.closed(), fake.landed), (["takeover-process-reset-20261206-210000"], [], [40])
        )
        self.assertIn("takeover PR #40 is open with lead hart-b1: updating it", out)

    def test_make_ready_naming_another_pr_while_updating_stops_before_any_land(self) -> None:
        fake = Fake(self.tmp, [pr(40, "20261206-210000", name="hart-b1")], number=51)
        with self.assertRaisesRegex(ts.ShipError, "names PR #51, not the takeover PR #40"):
            self.run_job(fake)
        self.assertEqual((fake.landed, fake.closed()), ([], []))

    def test_with_no_pr_open_and_the_same_lead_on_main_nothing_ships(self) -> None:
        fake = Fake(self.tmp, [pr(40, "20261206-210000", state="MERGED", name="hart-a7")])
        fake.main_name = "hart-a7"
        code, out = self.run_job(fake)
        self.assertEqual((code, fake.trees, fake.landed), (0, [], []))
        self.assertIn("origin/main's wiki/projects/process-reset.md already names hart-a7 as lead", out)

    def test_closed_or_merged_prs_do_not_count_and_another_lead_on_main_opens_a_pr(self) -> None:
        done = [pr(40, "20261206-210000", state="MERGED", name="hart-a7"), pr(41, "20261206-210500", state="CLOSED")]
        fake = Fake(self.tmp, done, [*done, pr(50, "20261206-220509", name="hart-a7")])
        fake.main_name = "hart-b1"
        self.assertEqual(self.run_job(fake)[0], 0)
        self.assertEqual((fake.trees, fake.landed), (["takeover-process-reset-20261206-220509"], [50]))

    def test_a_page_on_main_with_no_lead_line_opens_a_pr(self) -> None:
        fake = Fake(self.tmp, [], [pr(50, "20261206-220509", name="hart-a7")])
        fake.main_name = ""
        self.assertEqual(self.run_job(fake)[0], 0)
        self.assertEqual(fake.landed, [50])

    def test_an_open_pr_older_than_a_merged_one_is_closed_not_updated(self) -> None:
        stale = pr(39, "20261206-200000", name="hart-b1")
        merged = pr(40, "20261206-210000", state="MERGED", name="hart-c2")
        fake = Fake(self.tmp, [stale, merged], [stale, merged, pr(50, "20261206-220509", name="hart-a7")])
        self.assertEqual(self.run_job(fake)[0], 0)
        self.assertEqual(fake.branches, [])
        self.assertIn("Supersedes #39: closed once this PR is open.", fake.bodies[0])
        self.assertEqual((fake.closed(), fake.landed), (["39"], [50]))

    def test_with_main_already_right_an_open_pr_older_than_the_merged_one_is_closed(self) -> None:
        stale = pr(39, "20261206-200000", name="hart-b1")
        merged = pr(40, "20261206-210000", state="MERGED", name="hart-a7")
        fake = Fake(self.tmp, [stale, merged])
        fake.main_name = "hart-a7"
        code, out = self.run_job(fake)
        self.assertEqual((code, fake.trees, fake.landed, fake.closed()), (0, [], [], ["39"]))
        self.assertIn("Superseded by #40: hart-a7 took over process-reset later", fake.calls[-1][-1])
        self.assertIn("closed #39: older than the merged takeover #40", out)

    def test_a_local_branch_ahead_of_origin_stops_the_branch_tree_before_the_reset(self) -> None:
        import worktrees

        calls: list[tuple[str, ...]] = []

        def git(*args: str) -> str:
            calls.append(args)
            return {"branch": "  x/y\n", "rev-list": "abc123\n"}.get(args[0], "")

        with mock.patch.object(worktrees, "worktrees", return_value=[]), mock.patch.object(ts, "git_root", git):
            with self.assertRaisesRegex(ts.ShipError, "local x/y holds commits origin/x/y lacks"):
                ts.default_branch_tree("x/y")
        self.assertNotIn("worktree", [c[0] for c in calls])

    def test_a_lock_that_fails_stops_the_job_before_any_gh_call(self) -> None:
        fake = Fake(self.tmp, [])
        steps = fake.steps()

        def lock(slug: str) -> contextlib.AbstractContextManager[None]:
            raise ts.ShipError(f"no lock for {slug}")

        steps.lock = lock
        with self.assertRaisesRegex(ts.ShipError, "no lock for process-reset"):
            ts.run("process-reset", "hart-a7", AT, steps)
        self.assertEqual(fake.calls, [])

    @unittest.skipIf(sys.platform == "win32", "flock is POSIX only")
    def test_the_lock_holds_a_second_job_of_the_project_until_the_first_ends(self) -> None:
        import fcntl

        with mock.patch.object(ts, "LOG_DIR", self.tmp / "jobs"):
            with ts.default_lock("process-reset"):
                with (self.tmp / "jobs/takeover-process-reset.lock").open("a") as f:
                    with self.assertRaises(BlockingIOError):
                        fcntl.flock(f, fcntl.LOCK_EX | fcntl.LOCK_NB)
            with (self.tmp / "jobs/takeover-process-reset.lock").open("a") as f:
                fcntl.flock(f, fcntl.LOCK_EX | fcntl.LOCK_NB)

    def test_main_lead_reads_the_lead_line_on_origin_main(self) -> None:
        calls: list[tuple[str, ...]] = []

        def git(*args: str) -> str:
            calls.append(args)
            return PAGE.replace("Lead: hart-43", "Lead: hart-b1") if args[0] == "show" else ""

        with mock.patch.object(ts, "git_root", git):
            self.assertEqual(ts.default_main_lead("wiki/projects/process-reset.md", "process-reset"), "hart-b1")
        self.assertEqual(calls[-1], ("show", "origin/main:wiki/projects/process-reset.md"))
        with mock.patch.object(ts, "git_root", lambda *a: "# P\n\nStatus: active\n"):
            self.assertEqual(ts.default_main_lead("wiki/projects/process-reset.md", "process-reset"), "")

    def test_a_git_failure_reading_main_is_a_ship_error(self) -> None:
        done = subprocess.CompletedProcess([], 128, "", "fatal: invalid object name 'origin/main'")
        with mock.patch.object(ts.subprocess, "run", return_value=done):
            with self.assertRaisesRegex(ts.ShipError, "git show origin/main:x failed: fatal: invalid object name"):
                ts.git_root("show", "origin/main:x")

    def test_the_branch_tree_reuses_the_worktree_that_has_the_branch(self) -> None:
        import worktrees

        found = [worktrees.Worktree(str(self.tmp / "main"), "a", "main"), worktrees.Worktree(str(self.tmp), "b", "x/y")]
        with mock.patch.object(worktrees, "worktrees", return_value=found):
            self.assertEqual(ts.default_branch_tree("x/y"), self.tmp)


def sh(*args: str, cwd: Path) -> str:
    return subprocess.run(args, cwd=cwd, check=True, capture_output=True, text=True).stdout.strip()


class Resync(unittest.TestCase):
    REL = "wiki/projects/process-reset.md"

    def setUp(self) -> None:
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.tmp = Path(os.path.realpath(tmp.name))
        sh("git", "init", "-q", "--bare", "-b", "main", "origin.git", cwd=self.tmp)
        self.main, self.tree = self.tmp / "main", self.tmp / "takeover-process-reset-20261206-220509"
        for repo in (self.main, self.tree):
            sh("git", "clone", "-q", str(self.tmp / "origin.git"), str(repo), cwd=self.tmp)
            sh("git", "config", "user.email", "t@example.invalid", cwd=repo)
            sh("git", "config", "user.name", "t", cwd=repo)
        sh("git", "checkout", "-q", "-b", "main", cwd=self.main)
        self.write(self.main, PAGE)
        self.commit(self.main, "page", "main")
        sh("git", "fetch", "-q", "origin", cwd=self.tree)
        sh("git", "checkout", "-q", "-b", "agent/claude/" + self.tree.name, "origin/main", cwd=self.tree)
        self.write(self.tree, PAGE.replace("hart-43, since 2026-12-05 19:20", "hart-a7, since 2026-12-06 22:05"))
        self.commit(self.tree, "takeover", "agent/claude/" + self.tree.name)
        attribution = self.tmp / "attribution.json"
        attribution.write_text(json.dumps({"commit": ["Co-Authored-By: T <t@example.invalid>"], "pr": ["test"]}))
        env = mock.patch.dict(os.environ, {"HART_READY_ATTRIBUTION": str(attribution)})
        env.start()
        self.addCleanup(env.stop)

    def write(self, repo: Path, text: str) -> None:
        (repo / self.REL).parent.mkdir(parents=True, exist_ok=True)
        (repo / self.REL).write_text(text, encoding="utf-8")

    def commit(self, repo: Path, msg: str, branch: str) -> None:
        sh("git", "add", "-A", cwd=repo)
        sh("git", "commit", "-q", "-m", msg, cwd=repo)
        sh("git", "push", "-q", "-u", "origin", f"HEAD:refs/heads/{branch}", cwd=repo)

    def test_an_earlier_takeover_merged_on_main_is_merged_in_with_this_line_kept_and_pushed(self) -> None:
        moved = PAGE.replace("hart-43, since 2026-12-05 19:20", "hart-b1, since 2026-12-06 22:00")
        self.write(self.main, moved.replace("Goal: x.", "Goal: y."))
        self.commit(self.main, "earlier takeover", "main")
        self.assertTrue(ts.default_resync(self.tree, self.REL, "hart-a7", AT))
        page = (self.tree / self.REL).read_text(encoding="utf-8")
        self.assertIn("\nLead: hart-a7, since 2026-12-06 22:05\n", page)
        self.assertIn("Goal: y.\n", page)
        self.assertNotIn("hart-b1", page)
        self.assertEqual(len(sh("git", "rev-list", "--parents", "-n1", "HEAD", cwd=self.tree).split()), 3)
        pushed = sh("git", "ls-remote", "origin", "refs/heads/agent/claude/" + self.tree.name, cwd=self.tree)
        self.assertEqual(pushed.split()[0], sh("git", "rev-parse", "HEAD", cwd=self.tree))
        self.assertFalse(ts.default_resync(self.tree, self.REL, "hart-a7", AT))

    def test_main_that_left_the_page_alone_is_not_merged(self) -> None:
        (self.main / "other.txt").write_text("x\n", encoding="utf-8")
        self.commit(self.main, "other", "main")
        head = sh("git", "rev-parse", "HEAD", cwd=self.tree)
        self.assertFalse(ts.default_resync(self.tree, self.REL, "hart-a7", AT))
        self.assertEqual(sh("git", "rev-parse", "HEAD", cwd=self.tree), head)

    def test_a_conflict_outside_the_page_aborts_the_merge_and_stops(self) -> None:
        (self.tree / "other.txt").write_text("branch\n", encoding="utf-8")
        self.commit(self.tree, "other", "agent/claude/" + self.tree.name)
        (self.main / "other.txt").write_text("main\n", encoding="utf-8")
        self.write(self.main, PAGE.replace("hart-43", "hart-b1"))
        self.commit(self.main, "both", "main")
        head = sh("git", "rev-parse", "HEAD", cwd=self.tree)
        with self.assertRaisesRegex(ts.ShipError, "conflicts outside the page \\(other.txt\\)"):
            ts.default_resync(self.tree, self.REL, "hart-a7", AT)
        self.assertEqual(sh("git", "rev-parse", "HEAD", cwd=self.tree), head)
        self.assertEqual(sh("git", "status", "--porcelain", cwd=self.tree), "")

    def test_a_merge_git_refuses_stops_with_no_commit_and_no_push(self) -> None:
        self.write(self.main, PAGE.replace("hart-43", "hart-b1"))
        (self.main / "in-the-way.txt").write_text("main\n", encoding="utf-8")
        self.commit(self.main, "page and a new file", "main")
        (self.tree / "in-the-way.txt").write_text("untracked\n", encoding="utf-8")
        head = sh("git", "rev-parse", "HEAD", cwd=self.tree)
        with self.assertRaisesRegex(ts.ShipError, "git merge origin/main did not start"):
            ts.default_resync(self.tree, self.REL, "hart-a7", AT)
        self.assertEqual(sh("git", "rev-parse", "HEAD", cwd=self.tree), head)
        pushed = sh("git", "ls-remote", "origin", "refs/heads/agent/claude/" + self.tree.name, cwd=self.tree)
        self.assertEqual(pushed.split()[0], head)

    def test_a_page_the_line_cannot_go_in_aborts_the_started_merge(self) -> None:
        self.write(self.main, "# P\n\nGoal: no status line.\n")
        self.commit(self.main, "page without a Status line", "main")
        head = sh("git", "rev-parse", "HEAD", cwd=self.tree)
        with self.assertRaisesRegex(ts.ShipError, "no Status line"):
            ts.default_resync(self.tree, self.REL, "hart-a7", AT)
        self.assertEqual(sh("git", "rev-parse", "HEAD", cwd=self.tree), head)
        self.assertEqual(sh("git", "status", "--porcelain", cwd=self.tree), "")
        merging = subprocess.run(["git", "rev-parse", "-q", "--verify", "MERGE_HEAD"], cwd=self.tree)
        self.assertNotEqual(merging.returncode, 0)


class Start(unittest.TestCase):
    def test_start_runs_the_job_in_the_background_and_names_its_log(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            spawned: list[dict[str, Any]] = []

            def spawn(argv: list[str], **kw: Any) -> Any:
                spawned.append({"argv": argv, **kw})
                return mock.Mock(pid=4242)

            line = ts.start("process-reset", "hart-a7", AT, Path(tmp), spawn)
            log = Path(tmp) / "takeover-process-reset-20261206-220509.log"
            self.assertIn(f"log: {log}", line)
            self.assertIn("PID 4242", line)
            argv = spawned[0]["argv"]
            self.assertEqual(argv[2:5], ["run", "--project", "process-reset"])
            self.assertEqual(argv[argv.index("--at") + 1], AT.isoformat())
            self.assertTrue(spawned[0]["start_new_session"])
            self.assertIn("takeover of process-reset by hart-a7", log.read_text(encoding="utf-8"))

    def test_main_refuses_a_project_with_no_page(self) -> None:
        done = subprocess.run(
            [
                sys.executable,
                str(Path(ts.__file__)),
                "run",
                "--project",
                "no-such-page",
                "--name",
                "n",
                "--at",
                AT.isoformat(),
            ],
            capture_output=True,
            text=True,
            env={**os.environ, "HART_EVENTS_DIR": tempfile.gettempdir()},
            timeout=60,
        )
        self.assertEqual(done.returncode, 1, done.stdout)
        self.assertIn("takeover_ship:", done.stdout)


if __name__ == "__main__":
    unittest.main()
