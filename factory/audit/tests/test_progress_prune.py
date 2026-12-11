"""factory/agent/progress_prune.py: a lane's progress file moves to .claude/progress/archive/<date>/ once it is a
day old and no worktree, open PR or active project page uses its topic.

A temporary repo stands in for hart and gh is replaced by a canned list of open PR branches."""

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
from types import ModuleType
from unittest import mock

sys.path[:0] = [
    str(p / "tools/hartlib/src") for p in Path(__file__).resolve().parents if (p / "tools/hartlib/src").is_dir()
][:1] or sys.exit(f"no tools/hartlib/src above {__file__}")
import hartlib.root  # noqa: E402

ROOT = hartlib.root.REPO_ROOT
hartlib.root.use("factory/agent")  # progress_prune imports worktrees from its own folder


def _load(name: str, path: Path) -> ModuleType:
    spec = importlib.util.spec_from_file_location(name, path)
    if spec is None or spec.loader is None:
        raise ImportError(f"cannot load {path}")
    mod = importlib.util.module_from_spec(spec)
    sys.modules[name] = mod
    spec.loader.exec_module(mod)
    return mod


PP = _load("hart_progress_prune_test", ROOT / "factory/agent/progress_prune.py")
OLD = time.time() - 3 * 86400
HOURS_AGO = time.time() - 2 * 3600  # why: older than TOUCHED, newer than STALE


def git(*args: str, cwd: str) -> str:
    return subprocess.run(["git", "-C", cwd, *args], check=True, capture_output=True, text=True).stdout.strip()


def tool_call(name: str, **given: str) -> str:
    return json.dumps(
        {"type": "assistant", "message": {"content": [{"type": "tool_use", "name": name, "input": given}]}}
    )


class Matches(unittest.TestCase):
    def test_equal_or_one_extends_the_other(self) -> None:
        self.assertTrue(PP.matches("data-masters", "data-masters-L3"))
        self.assertTrue(PP.matches("ax-sweep", "ax-sweep"))
        self.assertTrue(PP.matches("night-n6-remote", "night-n6"))
        self.assertFalse(PP.matches("data", "database"))
        self.assertFalse(PP.matches("", "x"))


class Prune(unittest.TestCase):
    def setUp(self) -> None:
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        base = os.path.realpath(tmp.name)
        self.main = f"{base}/repo"
        os.makedirs(f"{self.main}/wiki/projects")
        git("init", "-q", "-b", "main", cwd=self.main)
        git("config", "user.email", "t@example.invalid", cwd=self.main)
        git("config", "user.name", "t", cwd=self.main)
        git("commit", "-q", "--allow-empty", "-m", "init", cwd=self.main)
        git("worktree", "add", "-q", "-b", "agent/claude/live-lane", f"{base}/live-lane", cwd=self.main)
        Path(self.main, "wiki/projects/big-project.md").write_text("# Big\n\nStatus: active\n", encoding="utf-8")
        Path(self.main, "wiki/projects/old-project.md").write_text("# Old\n\nStatus: done\n", encoding="utf-8")
        self.progress = Path(self.main, ".claude/progress")
        self.progress.mkdir(parents=True)
        Path(self.main, ".claude/agents").mkdir()
        for agent in ("process-engineer", "tool-fixer"):
            Path(self.main, f".claude/agents/{agent}.md").write_text("x\n", encoding="utf-8")
        self.open_prs = {"pr-lane"}
        patch = mock.patch.object(PP, "open_pr_branches", lambda main: set(self.open_prs))
        patch.start()
        self.addCleanup(patch.stop)
        self.merged: object = PP.Merged(frozenset(), frozenset())
        self.merged_calls = 0
        self.states: list[str] = []
        self.base = base
        merged = mock.patch.object(PP, "merged_prs", self.merged_prs)
        merged.start()
        self.addCleanup(merged.stop)

    def merged_prs(self, main: str, limit: int = PP.MERGED_LIMIT, state: str = "merged") -> object:
        self.merged_calls += 1
        self.states.append(state)
        return self.merged

    def prune(self, dry_run: bool = False) -> list[str]:
        return PP.prune(dry_run, repo=Path(self.main))

    def file(self, name: str, old: bool = True, when: float | None = None) -> Path:
        path = self.progress / name
        path.write_text("line\n", encoding="utf-8")
        if old or when is not None:
            stamp = OLD if when is None else when
            os.utime(path, (stamp, stamp))
        return path

    def test_only_old_files_no_name_uses_are_archived(self) -> None:
        done = [
            self.file("finished.md"),
            self.file("finished.dash.jsonl"),
            self.file("old-project-L1.log"),
            self.file("notes.txt"),
            self.file("lcos-mockup-2l.json"),
        ]
        kept = [
            self.file("fresh.md", old=False),
            self.file("fresh-mockup.json", old=False),
            self.file("live-lane.log"),
            self.file("live-lane-mockup.json"),
            self.file("pr-lane.md"),
            self.file("big-project-L3.md"),
        ]
        lines = self.prune()
        self.assertEqual(len(lines), 5, lines)
        day = datetime.fromtimestamp(OLD).strftime("%Y-%m-%d")
        for path in done:
            self.assertFalse(path.exists())
            moved = self.progress / "archive" / day / path.name
            self.assertTrue(moved.is_file())
            self.assertAlmostEqual(moved.stat().st_mtime, OLD, delta=1)  # the move keeps the time
        self.assertTrue(all(p.exists() for p in kept))

    def test_dry_run_moves_nothing(self) -> None:
        path = self.file("finished.md")
        lines = self.prune(dry_run=True)
        self.assertEqual(len(lines), 1)
        self.assertTrue(lines[0].startswith(f"would archive {path}"))
        self.assertTrue(path.exists())

    def test_a_taken_archive_name_gets_the_next_free_one(self) -> None:
        md, dash = self.file("finished.md"), self.file("board.dash.jsonl")
        day = self.progress / "archive" / datetime.fromtimestamp(OLD).strftime("%Y-%m-%d")
        day.mkdir(parents=True)
        for name in ("finished.md", "finished-2.md", "board.dash.jsonl"):
            (day / name).write_text("earlier\n", encoding="utf-8")
        lines = self.prune()
        self.assertEqual(
            sorted(lines),
            [f"archived {dash} to {day / 'board-2.dash.jsonl'}", f"archived {md} to {day / 'finished-3.md'}"],
        )
        self.assertFalse(md.exists() or dash.exists())
        for name in ("finished.md", "finished-2.md", "board.dash.jsonl"):
            self.assertEqual((day / name).read_text(encoding="utf-8"), "earlier\n")
        self.assertEqual((day / "finished-3.md").read_text(encoding="utf-8"), "line\n")

    def test_dry_run_names_the_free_archive_name(self) -> None:
        path = self.file("finished.md")
        day = self.progress / "archive" / datetime.fromtimestamp(OLD).strftime("%Y-%m-%d")
        day.mkdir(parents=True)
        (day / "finished.md").write_text("earlier\n", encoding="utf-8")
        (line,) = self.prune(dry_run=True)
        self.assertTrue(line.startswith(f"would archive {path} as {day / 'finished-2.md'} "), line)
        self.assertTrue(path.exists())

    def test_dry_run_gives_each_file_its_own_archive_name(self) -> None:
        x, x2 = self.file("x.md"), self.file("x-2.md")
        day = self.progress / "archive" / datetime.fromtimestamp(OLD).strftime("%Y-%m-%d")
        day.mkdir(parents=True)
        (day / "x.md").write_text("earlier\n", encoding="utf-8")
        shown = sorted(self.prune(dry_run=True))
        real = sorted(line.split(" (")[0] for line in self.prune())
        targets = [line.split(" as ")[1].split(" (")[0] for line in shown]
        self.assertEqual(len(set(targets)), 2, shown)
        self.assertEqual(sorted(targets), sorted(line.split(" to ")[1] for line in real))
        self.assertFalse(x.exists() or x2.exists())

    def test_dry_run_with_no_free_archive_name_reports_left(self) -> None:
        path = self.file("finished.md")
        with mock.patch.object(PP.os.path, "lexists", return_value=True):
            (line,) = self.prune(dry_run=True)
        self.assertTrue(line.startswith(f"left {path}: no free archive name"), line)
        self.assertTrue(path.exists())

    def test_a_name_taken_after_the_check_is_not_replaced(self) -> None:
        path = self.file("finished.md")
        day = self.progress / "archive" / datetime.fromtimestamp(OLD).strftime("%Y-%m-%d")
        day.mkdir(parents=True)
        real = PP.free_name

        def racing(d: Path, name: str, start: int = 1) -> Path:
            target = real(d, name, start)
            if start == 1:
                target.write_text("another sweep\n", encoding="utf-8")
            return target

        with mock.patch.object(PP, "free_name", racing):
            self.assertEqual(self.prune(), [f"archived {path} to {day / 'finished-2.md'}"])
        self.assertEqual((day / "finished.md").read_text(encoding="utf-8"), "another sweep\n")

    def test_a_file_that_cannot_be_moved_stays(self) -> None:
        path = self.file("finished.md")
        with mock.patch.object(PP.os, "link", side_effect=PermissionError("denied")):
            (line,) = self.prune()
        self.assertTrue(line.startswith(f"left {path}: "), line)
        self.assertTrue(path.exists())

    def test_files_of_any_type_are_progress_files(self) -> None:
        for name in ("lcos-mockup-2l.json", "shot.png", "README", "w.dash.jsonl", ".DS_Store"):
            self.file(name)
        (self.progress / "lcos-advisor.v2").mkdir()
        (self.progress / ".cache").mkdir()
        (self.progress / "archive").mkdir()
        (self.progress / "link.md").symlink_to(self.progress / "README")
        (self.progress / "dir-link").symlink_to(self.progress / "lcos-advisor.v2")
        got = {(f.path.name, f.topic, f.folder) for f in PP.progress_files(self.progress)}
        self.assertEqual(
            got,
            {
                ("lcos-mockup-2l.json", "lcos-mockup-2l", False),
                ("shot.png", "shot", False),
                ("README", "README", False),
                ("w.dash.jsonl", "w", False),
                ("lcos-advisor.v2", "lcos-advisor.v2", True),
            },
        )

    def folder(self, name: str, *inside: tuple[str, float]) -> Path:
        path = self.progress / name
        for rel, stamp in inside:
            (path / rel).parent.mkdir(parents=True, exist_ok=True)
            (path / rel).write_text("x\n", encoding="utf-8")
            os.utime(path / rel, (stamp, stamp))
        path.mkdir(exist_ok=True)
        for sub in sorted(p for p in path.rglob("*") if p.is_dir()) + [path]:
            os.utime(sub, (OLD, OLD))
        return path

    def test_an_old_folder_no_name_uses_is_moved_whole(self) -> None:
        path = self.folder("lcos-advisor", ("notes.md", OLD), ("shots/a.png", OLD))
        (line,) = self.prune()
        moved = self.progress / "archive" / datetime.fromtimestamp(OLD).strftime("%Y-%m-%d") / "lcos-advisor"
        self.assertEqual(line, f"archived {path} to {moved}")
        self.assertFalse(path.exists())
        self.assertEqual((moved / "shots/a.png").read_text(encoding="utf-8"), "x\n")
        self.assertAlmostEqual((moved / "notes.md").stat().st_mtime, OLD, delta=1)

    def test_a_fresh_folder_or_one_with_a_recent_file_inside_stays(self) -> None:
        fresh = self.progress / "fresh-run"
        fresh.mkdir()
        recent = self.folder("old-run", ("notes.md", OLD), ("deep/now.json", HOURS_AGO))
        self.assertEqual(self.prune(), [])
        self.assertTrue(fresh.is_dir() and (recent / "deep/now.json").is_file())

    def test_a_folder_a_name_in_use_keeps_stays(self) -> None:
        kept = [self.folder(n, ("a.md", OLD)) for n in ("live-lane", "pr-lane-shots", "big-project-L3")]
        self.assertEqual(self.prune(), [])
        self.assertTrue(all(p.is_dir() for p in kept))

    def test_a_folder_never_goes_early(self) -> None:
        self.merged = PP.Merged(frozenset({"quick-fix"}), frozenset({7}))
        path = self.folder("explore-quick-fix", ("a.md", HOURS_AGO))
        self.assertEqual(self.prune(), [])
        self.assertTrue(path.is_dir())

    def test_the_archive_and_dot_folders_are_never_touched(self) -> None:
        old_day = self.folder("archive", ("2026-11-01/x.md", OLD))
        dot = self.folder(".cache", ("x.md", OLD))
        self.assertEqual(self.prune(), [])
        self.assertTrue((old_day / "2026-11-01/x.md").is_file() and (dot / "x.md").is_file())

    def test_a_taken_folder_name_gets_the_next_free_one(self) -> None:
        path = self.folder("done-run", ("a.md", OLD))
        day = self.progress / "archive" / datetime.fromtimestamp(OLD).strftime("%Y-%m-%d")
        (day / "done-run").mkdir(parents=True)
        (day / "done-run/earlier.md").write_text("earlier\n", encoding="utf-8")
        (line,) = self.prune()
        self.assertEqual(line, f"archived {path} to {day / 'done-run-2'}")
        self.assertTrue((day / "done-run/earlier.md").is_file() and (day / "done-run-2/a.md").is_file())

    def test_a_folder_that_cannot_be_moved_stays(self) -> None:
        path = self.folder("done-run", ("a.md", OLD))
        with mock.patch.object(PP.os, "rename", side_effect=PermissionError("denied")):
            (line,) = self.prune()
        self.assertTrue(line.startswith(f"left {path}: "), line)
        self.assertTrue((path / "a.md").is_file())
        day = self.progress / "archive" / datetime.fromtimestamp(OLD).strftime("%Y-%m-%d")
        self.assertEqual(list(day.iterdir()), [])

    def test_a_folder_with_an_unreadable_part_stays(self) -> None:
        self.folder("done-run", ("a.md", OLD))

        def walk(top: object, onerror: object = None) -> list[object]:
            assert callable(onerror)
            onerror(PermissionError("denied"))
            return []

        with mock.patch.object(PP.os, "walk", walk):
            self.assertEqual(PP.progress_files(self.progress), [])
            self.assertEqual(self.prune(), [])

    def test_a_week_old_file_goes_whatever_uses_its_topic(self) -> None:
        week = time.time() - 8 * 86400
        gone = [self.file("live-lane.json", when=week), self.file("big-project-L3.md", when=week)]
        kept = self.file("pr-lane.json", when=time.time() - 6 * 86400)
        self.assertEqual(len(self.prune()), 2)
        self.assertFalse(any(p.exists() for p in gone))
        self.assertTrue(kept.exists())

    def test_week_old_files_go_when_github_cannot_list_open_prs(self) -> None:
        week = self.file("old-mockup.json", when=time.time() - 8 * 86400)
        day = self.file("finished.md")
        with mock.patch.object(PP, "open_pr_branches", side_effect=PP.PruneError("gh pr list failed: offline")):
            with self.assertRaises(PP.PruneError) as caught:
                self.prune()
        self.assertEqual(len(caught.exception.archived), 1)
        self.assertFalse(week.exists())
        self.assertTrue(day.exists())

    def test_only_week_old_files_make_no_github_call(self) -> None:
        path = self.file("old-mockup.json", when=time.time() - 8 * 86400)
        with mock.patch.object(PP, "open_pr_branches", side_effect=AssertionError("network call")):
            self.assertEqual(len(self.prune()), 1)
        self.assertFalse(path.exists())

    def test_a_claim_on_an_active_page_keeps_its_branch_topic(self) -> None:
        Path(self.main, "wiki/projects/big-project.md").write_text(
            "# Big\n\nStatus: active\nClaimed: agent/claude/claimed-lane, /x, since 2026-11-27 10:00\n",
            encoding="utf-8",
        )
        path = self.file("claimed-lane.md")
        self.assertEqual(self.prune(), [])
        self.assertTrue(path.exists())

    def test_nothing_old_makes_no_github_call(self) -> None:
        self.file("fresh.md", old=False)
        with mock.patch.object(PP, "open_pr_branches", side_effect=AssertionError("network call")):
            self.assertEqual(self.prune(), [])

    def test_no_open_pr_list_archives_nothing(self) -> None:
        path = self.file("finished.md")
        with mock.patch.object(PP, "open_pr_branches", side_effect=PP.PruneError("gh pr list failed: offline")):
            with self.assertRaises(PP.PruneError):
                self.prune()
        self.assertTrue(path.exists())

    def lane_page(self) -> None:
        Path(self.main, "wiki/projects/big-project.md").write_text(
            "# Big\n\nStatus: active\n\n| Lane | Job |\n|---|---|\n| L3 Wiring | **Done** 2026-11-25 (#1145) |\n"
            "| L4a Industries | waits for L3 (#1145) |\n",
            encoding="utf-8",
        )

    def test_a_lane_whose_branch_merged_is_archived_while_its_page_is_active(self) -> None:
        self.lane_page()
        self.merged = PP.Merged(frozenset({"big-project-l9"}), frozenset())
        lane = self.file("big-project-L9.md")
        self.assertEqual(len(self.prune()), 1)
        self.assertFalse(lane.exists())

    def test_a_lane_whose_row_names_a_merged_pr_is_archived(self) -> None:
        self.lane_page()
        self.merged = PP.Merged(frozenset(), frozenset({1145}))
        lane, waiting = self.file("big-project-L3.md"), self.file("big-project-L4a.md")
        self.assertEqual(len(self.prune()), 1)
        self.assertFalse(lane.exists())
        self.assertTrue(waiting.exists())  # its row names no merged PR

    def test_unmerged_lanes_and_the_page_file_stay(self) -> None:
        self.lane_page()
        self.merged = PP.Merged(frozenset({"other-lane"}), frozenset({999}))
        kept = [self.file("big-project-L3.md"), self.file("big-project.md")]
        self.assertEqual(self.prune(), [])
        self.assertTrue(all(p.exists() for p in kept))

    def test_no_merged_list_keeps_the_lanes(self) -> None:
        self.lane_page()
        self.merged = None
        lane = self.file("big-project-L3.md")
        self.assertEqual(self.prune(), [])
        self.assertTrue(lane.exists())

    def test_the_merged_list_is_read_once_and_only_for_a_lane(self) -> None:
        self.file("finished.md")
        self.prune()
        self.assertEqual(self.merged_calls, 0)
        self.file("big-project-L3.md")
        self.file("big-project-L4a.md")
        self.prune()
        self.assertEqual(self.merged_calls, 1)

    def test_an_open_pr_still_keeps_a_merged_lane(self) -> None:
        self.lane_page()
        self.merged = PP.Merged(frozenset(), frozenset({1145}))
        self.open_prs = {"big-project-l3"}
        lane = self.file("big-project-L3.md")
        self.assertEqual(self.prune(), [])
        self.assertTrue(lane.exists())

    def test_a_fresh_file_goes_when_its_pr_merged_and_nothing_uses_the_branch(self) -> None:
        self.merged = PP.Merged(frozenset({"p-l9", "live-lane", "pr-lane", "wave-handoff"}), frozenset())
        gone = self.file("process-engineer-p-l9.md", when=HOURS_AGO)
        kept = [
            self.file("process-engineer-live-lane.md", when=HOURS_AGO),
            self.file("tool-fixer-pr-lane.md", when=HOURS_AGO),
            self.file("wave-handoff.md", when=HOURS_AGO),
            self.file("process-engineer-p-l10.md", when=HOURS_AGO),
            self.file("tool-fixer-p-l9.md", old=False),  # why: a fix agent still writes it after the PR merged
        ]
        self.assertEqual(len(self.prune()), 1)
        self.assertFalse(gone.exists())
        self.assertTrue(all(p.exists() for p in kept))

    def test_a_fresh_file_with_no_merged_branch_makes_no_open_pr_call(self) -> None:
        self.merged = PP.Merged(frozenset({"other"}), frozenset())
        self.file("process-engineer-p-l9.md", old=False)
        with mock.patch.object(PP, "open_pr_branches", side_effect=AssertionError("network call")):
            self.assertEqual(self.prune(), [])

    def test_merged_topic(self) -> None:
        heads = frozenset({"p-l9"})
        now = datetime.now(UTC)

        def f(topic: str, age: timedelta = timedelta(hours=2)) -> object:
            return PP.ProgressFile(Path(f"{topic}.md"), topic, now - age)

        self.assertTrue(PP.merged_topic(f("process-engineer-P-L9"), heads, set(), now))
        self.assertTrue(PP.merged_topic(f("p-l9"), heads, {"other"}, now))
        self.assertFalse(PP.merged_topic(f("process-engineer-xp-l9"), heads, set(), now))
        self.assertFalse(PP.merged_topic(f("process-engineer-p-l9"), heads, {"p-l9"}, now))
        l32 = frozenset({"p-l32"})
        self.assertFalse(PP.merged_topic(f("tool-fixer-p-l32", timedelta(minutes=10)), l32, set(), now))
        self.assertFalse(PP.merged_topic(f("tool-fixer-p-l32"), l32, {"tool-fixer-p-l32"}, now))
        self.assertFalse(PP.merged_topic(f("tool-fixer-p-l32"), l32, {"tool-fixer-p-l32-2"}, now))
        fix, agents = frozenset({"fix"}), frozenset({"tool-fixer"})
        self.assertFalse(PP.merged_topic(f("x-fix"), fix, set(), now, agents))
        self.assertFalse(PP.merged_topic(f("lanes-quick-fix"), fix, set(), now, agents))
        self.assertTrue(PP.merged_topic(f("tool-fixer-fix"), fix, set(), now, agents))
        self.assertTrue(PP.merged_topic(f("tool-fixer-fix-2"), fix, set(), now, agents))
        self.assertFalse(PP.merged_topic(f("tool-fixer-fixes"), fix, set(), now, agents))
        l4 = frozenset({"s-l4"})
        self.assertTrue(PP.merged_topic(f("s-l4-fix"), l4, set(), now, agents))
        self.assertFalse(PP.merged_topic(f("tool-fixer-s-l4-fix"), l4, {"s-l4-fix"}, now, agents))

    def test_a_topic_that_only_ends_in_a_short_merged_head_stays(self) -> None:
        self.merged = PP.Merged(frozenset({"fix"}), frozenset())
        kept = self.file("x-fix.md", when=HOURS_AGO)
        self.assertEqual(self.prune(), [])
        self.assertTrue(kept.exists())

    def test_a_fix_lane_file_goes_when_a_closed_pr_head_starts_its_topic(self) -> None:
        self.merged = PP.Merged(frozenset({"s-l4", "s-l3", "s-l1"}), frozenset())
        gone = [
            self.file("process-engineer-s-l4-fix.md", when=HOURS_AGO),
            self.file("process-engineer-s-l3-fix-wf_de0e10ef-a7e-5.md", when=HOURS_AGO),
            self.file("s-l4-body.md", when=HOURS_AGO),
        ]
        kept = [
            self.file("process-engineer-s-l16.md", when=HOURS_AGO),  # why: s-l1 followed by "6", not "-"
            self.file("process-engineer-s-l4-next.md", old=False),
            self.file("process-engineer-xs-l4-fix.md", when=HOURS_AGO),
        ]
        self.assertEqual(len(self.prune()), 3)
        self.assertEqual(self.states[0], "closed")
        self.assertFalse(any(p.exists() for p in gone))
        self.assertTrue(all(p.exists() for p in kept))

    def test_an_open_pr_or_worktree_of_the_fix_lane_keeps_its_file(self) -> None:
        self.merged = PP.Merged(frozenset({"s-l4", "s-l3"}), frozenset())
        self.open_prs = {"s-l4-fix"}
        git("worktree", "add", "-q", "-b", "agent/claude/s-l3-fix", f"{self.base}/s-l3-fix", cwd=self.main)
        kept = [
            self.file("process-engineer-s-l4-fix.md", when=HOURS_AGO),
            self.file("process-engineer-s-l3-fix.md", when=HOURS_AGO),
        ]
        self.assertEqual(self.prune(), [])
        self.assertTrue(all(p.exists() for p in kept))

    def test_a_file_naming_a_removed_workflow_worktree_goes(self) -> None:
        git(
            "worktree", "add", "-q", "-b", "worktree-wf_c0ffee12-3ab-2", f"{self.base}/wf_c0ffee12-3ab-2", cwd=self.main
        )
        gone = self.file("process-engineer-s-l9-fix-wf_de0e10ef-a7e-5.md", when=HOURS_AGO)
        kept = [
            self.file("process-engineer-s-l9-fix-wf_c0ffee12-3ab-2.md", when=HOURS_AGO),
            self.file("process-engineer-pr-lane-wf_aaaa1111-bbb-1.md", when=HOURS_AGO),
            self.file("process-engineer-live-lane-wf_aaaa1111-bbb-2.md", when=HOURS_AGO),
            self.file("process-engineer-s-l9-wf_aaaa1111-bbb-3.md", old=False),
            self.file("process-engineer-s-l9-wf_aaaa.md", when=HOURS_AGO),
        ]
        self.assertEqual(len(self.prune()), 1)
        self.assertFalse(gone.exists())
        self.assertTrue(all(p.exists() for p in kept))

    def read_only_agent(self, name: str) -> None:
        text = f"---\nname: {name}\nmodel: sonnet\ndisallowedTools: Edit, Write, NotebookEdit, Agent\n---\nbody\n"
        Path(self.main, f".claude/agents/{name}.md").write_text(text, encoding="utf-8")

    def test_a_read_only_agent_file_goes_after_an_hour(self) -> None:
        self.read_only_agent("finding-verifier")
        Path(self.main, ".claude/agents/half.md").write_text("---\ndisallowedTools: Edit\n---\n", encoding="utf-8")
        gone = [
            self.file("finding-verifier-review-1835.md", when=HOURS_AGO),
            self.file("Explore-notes.md", when=HOURS_AGO),
            self.file("finding-verifier-pr-lane.md", when=HOURS_AGO),  # why: its report went to the caller
        ]
        kept = [
            self.file("finding-verifier-running.md", old=False),
            self.file("tool-fixer-other.md", when=HOURS_AGO),
            self.file("half-notes.md", when=HOURS_AGO),
        ]
        self.assertEqual(len(self.prune()), 3)
        self.assertFalse(any(p.exists() for p in gone))
        self.assertTrue(all(p.exists() for p in kept))

    def test_read_only_agents(self) -> None:
        self.read_only_agent("site-reviewer")
        Path(self.main, ".claude/agents/bad.md").write_bytes(b"\xff\xfe")
        found = PP.read_only_agents(Path(self.main))
        self.assertEqual(found, frozenset({"explore", "plan", "site-reviewer"}))

    def test_a_lane_topic_that_starts_like_a_read_only_agent_stays_while_in_use(self) -> None:
        git("worktree", "add", "-q", "-b", "agent/claude/plan-e-progress", f"{self.base}/plan-e", cwd=self.main)
        self.open_prs = {"pr-lane", "explore-map"}
        kept = [self.file("plan-e-progress.md", when=HOURS_AGO), self.file("explore-map.md", when=HOURS_AGO)]
        gone = self.file("plan-notes.md", when=HOURS_AGO)
        self.assertEqual(len(self.prune()), 1)
        self.assertFalse(gone.exists())
        self.assertTrue(all(p.exists() for p in kept))

    def test_finished_run_archives_only_the_files_the_run_wrote(self) -> None:
        self.read_only_agent("finding-verifier")
        tree = Path(self.base, "tree")
        (tree / ".claude/progress").mkdir(parents=True)
        mine = self.file("finding-verifier-review-1.md", old=False)
        other = self.file("finding-verifier-review-2.md", old=False)  # why: a parallel verifier's, only read
        quoted = self.file("finding-verifier-review-4.md", old=False)  # why: in the heredoc body, not a target
        older = self.file("finding-verifier-review-3.md", when=HOURS_AGO)
        in_tree = tree / ".claude/progress/finding-verifier-tree.md"
        in_tree.write_text("x\n", encoding="utf-8")
        rows = [
            json.dumps({"type": "user", "message": {"content": f"Siblings write {other}; yours is {mine.name}."}}),
            tool_call("Bash", command=f"cat <<'EOF' > {mine}\nsee > {quoted}\nEOF"),
            tool_call("Bash", command=f"ls {self.progress}; cat {other}"),
            json.dumps({"type": "user", "message": {"content": [{"type": "tool_result", "content": str(other)}]}}),
            tool_call("Bash", command=f"echo done >> {older}"),
            tool_call("Write", file_path=str(in_tree), content="x"),
            json.dumps({"type": "assistant", "message": {"content": f"I will write {other}"}}),
            "not json",
        ]
        transcript = "\n".join(rows) + "\n"
        since = time.time() - 600
        lines = PP.finished_run("finding-verifier", transcript, [Path(self.main), tree], since)
        self.assertEqual(len(lines), 2, lines)
        self.assertFalse(mine.exists() or in_tree.exists())
        self.assertTrue(other.exists() and older.exists() and quoted.exists())
        day = self.progress / "archive" / datetime.now().strftime("%Y-%m-%d")
        self.assertTrue((day / mine.name).is_file() and (day / in_tree.name).is_file())
        self.assertEqual(PP.finished_run("tool-fixer", transcript, [Path(self.main)], since), [])

    def test_written_paths_reads_redirects_and_tee(self) -> None:
        commands = ["date >> a.md 2>&1", "printf x | tee -a 'b.md'", "cat c.md > /dev/null"]
        text = "\n".join(tool_call("Bash", command=c) for c in commands)
        self.assertEqual(PP.written_paths(text), {"a.md", "b.md", "/dev/null"})

    def test_lane_rows(self) -> None:
        text = (
            "| Lane | Job |\n|---|---|\n| L3 Wiring | after #6; **Done** 2026-11-25 (#1145), see #7 |\n"
            "| L30 Other | Done (#8) |\nL3 text Done #9\n"
        )
        self.assertEqual(PP.lane_prs(text, "l3"), {1145})  # #6 and #7 are other PRs the row cites
        table = "| Lane | PR | Note |\n|---|---|---|\n| L5 Crew | #1166 | fixes #12 |\n"
        self.assertEqual(PP.lane_prs(table, "L5"), {1166})
        self.assertEqual(PP.lane_of("data-masters", "data-masters-L4a"), "L4a")
        self.assertIsNone(PP.lane_of("data-masters", "data-masters"))

    def test_one_day_is_the_line(self) -> None:
        now = datetime.now(UTC)
        young = PP.ProgressFile(Path("a.md"), "a", now - timedelta(hours=23, minutes=59))
        old = PP.ProgressFile(Path("b.md"), "b", now - timedelta(days=1))
        self.assertEqual(PP.done([young, old], set(), now), [old])

    def test_dashboards_and_handoff_files_wait_two_days(self) -> None:
        now = datetime.now(UTC)
        day_old = [
            PP.ProgressFile(Path(n), n.split(".")[0], now - timedelta(days=1, hours=1))
            for n in ("w.dash.jsonl", "wave-handoff.md", "hart-coordinator.log", "steward.md")
        ]
        self.assertEqual(PP.done(day_old, set(), now), [])
        two_days = [PP.ProgressFile(f.path, f.topic, now - timedelta(days=2)) for f in day_old]
        self.assertEqual(PP.done(two_days, set(), now), two_days)


if __name__ == "__main__":
    unittest.main()
