"""Owner alarms: lane P-L29 of wiki/projects/process-reset.md, then decision 5 of housekeeping-rest (lane HK-L5)."""

from __future__ import annotations

import io
import json
import os
import subprocess
import sys
import tempfile
import unittest
from contextlib import redirect_stdout
from datetime import datetime, timedelta
from pathlib import Path
from typing import Any
from unittest import mock

sys.path[:0] = [
    str(p / "tools/hartlib/src") for p in Path(__file__).resolve().parents if (p / "tools/hartlib/src").is_dir()
][:1] or sys.exit(f"no tools/hartlib/src above {__file__}")
import hartlib.root  # noqa: E402

hartlib.root.use("factory/agent", "factory")
import events  # noqa: E402
import owner_notify as N  # noqa: E402
import ship_report  # noqa: E402

NOW = datetime.fromisoformat("2026-12-05T22:00:00-05:00")
MAIN_ENTRY = "worktree /hart\nHEAD 0000\nbranch refs/heads/main\n"


def done(stdout: str = "", code: int = 0, stderr: str = "") -> subprocess.CompletedProcess[str]:
    return subprocess.CompletedProcess([], code, stdout, stderr)


class Recorder:
    def __init__(self, answers: dict[str, subprocess.CompletedProcess[str]] | None = None) -> None:
        self.calls: list[list[str]] = []
        self.answers = answers or {}

    def __call__(self, args: list[str], **_: Any) -> subprocess.CompletedProcess[str]:
        self.calls.append(args)
        for part, answer in self.answers.items():
            if part in " ".join(args):
                return answer
        return done()


def run_of(ident: int, conclusion: str, event: str = "push") -> dict[str, Any]:
    return {"databaseId": ident, "conclusion": conclusion, "status": "completed", "event": event}


class MainRed(unittest.TestCase):
    def test_two_failures_in_a_row_notify_once_per_streak(self) -> None:
        found = N.main_red([run_of(3, "failure"), run_of(2, "failure"), run_of(1, "success")])
        self.assertEqual([n.key for n in found], ["main-red:2"])
        longer = N.main_red([run_of(4, "timed_out"), run_of(3, "failure"), run_of(2, "failure"), run_of(1, "success")])
        self.assertEqual([n.key for n in longer], ["main-red:2"])

    def test_one_failure_or_a_green_between_is_not_red(self) -> None:
        self.assertEqual(N.main_red([run_of(3, "failure"), run_of(2, "success"), run_of(1, "failure")]), [])
        self.assertEqual(N.main_red([run_of(1, "failure")]), [])

    def test_cancelled_running_and_pull_request_runs_do_not_count(self) -> None:
        runs = [run_of(5, ""), run_of(4, "failure"), run_of(3, "cancelled"), run_of(2, "failure")]
        self.assertEqual([n.key for n in N.main_red(runs)], ["main-red:2"])
        self.assertEqual(N.main_red([run_of(2, "failure"), run_of(1, "failure", "pull_request")]), [])


class WorktreesKept(unittest.TestCase):
    def kept(self, ago: timedelta, action: str = "kept") -> dict[str, Any]:
        path = "/Users/x/hart/.claude/worktrees/hk-x"
        return {"action": action, "path": path, "reason": "stray", "since": (NOW - ago).isoformat()}

    def test_a_worktree_kept_over_a_day_is_one_notice_named_by_its_folder_only(self) -> None:
        found = N.worktrees_kept([self.kept(timedelta(hours=25))], NOW)
        self.assertEqual([n.trigger for n in found], ["worktree-kept"])
        self.assertIn("Worktree hk-x has been kept over 24 hours (stray)", found[0].text)
        self.assertNotIn("/Users", found[0].text + found[0].key)

    def test_a_kept_worktree_carries_its_path_under_the_main_checkout_or_none(self) -> None:
        # why: HK-L8 review: the sweep also keeps submodule worktrees and worktrees outside .claude/worktrees
        entries = [dict(self.kept(timedelta(days=2)), path=p) for p in (
            "/Users/x/hart/.claude/worktrees/hk-x",
            "/Users/x/hart/external/skills/.claude/worktrees/agent-x",
            "/elsewhere/hk-y",
        )]  # fmt: skip
        found = N.worktrees_kept(entries, NOW, Path("/Users/x/hart"))
        self.assertEqual(
            [n.where for n in found], [".claude/worktrees/hk-x", "external/skills/.claude/worktrees/agent-x", ""]
        )

    def test_under_a_day_waiting_or_unreadable_entries_are_not(self) -> None:
        entries = [
            self.kept(timedelta(hours=23)),
            self.kept(timedelta(days=3), action="waiting"),
            self.kept(timedelta(days=3), action="removed"),
            {"action": "kept", "since": None},
            {"action": "kept", "since": "not a time"},
            "not an entry",
        ]
        self.assertEqual(N.worktrees_kept(entries, NOW), [])

    def test_who_hears_of_each_reason_and_when(self) -> None:
        # why: the owner's order of 2026-12-25 23:56: no alarm to him for what the sweep takes care of by itself
        minute, day = timedelta(minutes=1), timedelta(days=1)
        table = {
            "nobody": "open-pr",
            "owner": "rescue-failed refused ignored stopped dirty unpushed stray",
            "lead": "in-use busy locked unknown not-fetched idle fresh no-pr-ahead no-pr-dirty reused",
        }
        # why: the action is the one the sweep gives the code; two codes have both
        rows = [
            (who, "waiting" if c in ship_report.WAITING else "kept", c) for who in table for c in table[who].split()
        ]
        rows += [("nobody", "removed", "merged"), ("nobody", "removed", "rescue"), ("nobody", "removed", "no-pr")]
        for who, action, code in [*rows, ("lead", "waiting", "dirty"), ("lead", "waiting", "submodule")]:
            # why: a merged tree with changes is moved by the first hourly sweep after a day
            first = {"owner": 26 * 60 * minute if code == "dirty" else day, "lead": 7 * day}.get(who, 99 * day)
            for ago in (first - minute, first + minute, None):
                entries = [dict(self.kept(ago or day, action), reason=code)]
                if ago is None:
                    entries[0]["since"] = None
                late = ago is None or ago > first
                with self.subTest(code, action=action, ago=ago):
                    self.assertEqual(
                        len(N.worktrees_kept(entries, NOW)), int(who == "owner" and late and ago is not None)
                    )
                    lead = who == "lead" or (who == "owner" and ago is None)
                    self.assertEqual(len(N.lead_lines(entries, NOW)), int(lead and late))

    def test_a_report_older_than_a_few_hours_or_unreadable_is_empty(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / "sweep.json"
            self.assertEqual(N.read_report(path, NOW), [])
            path.write_text(json.dumps([self.kept(timedelta(days=2))]), encoding="utf-8")
            stamp = (NOW - timedelta(minutes=50)).timestamp()
            os.utime(path, (stamp, stamp))
            self.assertEqual(len(N.read_report(path, NOW)), 1)
            stamp = (NOW - N.REPORT_FRESH - timedelta(minutes=1)).timestamp()
            os.utime(path, (stamp, stamp))
            self.assertEqual(N.read_report(path, NOW), [])
            path.write_text("{not json", encoding="utf-8")
            self.assertEqual(N.read_report(path, datetime.now().astimezone()), [])


class Check(unittest.TestCase):
    def setUp(self) -> None:
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.folder = Path(tmp.name)
        for patch in (
            mock.patch.dict(os.environ, {"HART_EVENTS_DIR": str(self.folder)}),
            mock.patch.object(N, "SWEEP_REPORT", self.folder / "sweep.json"),
            mock.patch.object(N, "PORTAL_STAMP", self.folder / "last-build.json"),
            mock.patch.object(N, "PORTAL_SEEN", self.folder / "stale-seen.json"),
        ):
            patch.start()
            self.addCleanup(patch.stop)
        kept = {
            "action": "kept",
            "path": "/r/.claude/worktrees/hk-x",
            "reason": "dirty",
            "since": "2026-12-04T10:00:00+00:00",
        }
        (self.folder / "sweep.json").write_text(json.dumps([kept]), encoding="utf-8")
        stamp = (NOW - timedelta(minutes=5)).timestamp()
        os.utime(self.folder / "sweep.json", (stamp, stamp))

    def red(self) -> Recorder:
        runs = json.dumps([run_of(3, "failure"), run_of(2, "failure"), run_of(1, "success")])
        return Recorder({"run list": done(runs)})

    def raised(self) -> list[str]:
        return [str(e["key"]) for e in events.read(NOW.date() - timedelta(days=1), self.folder, kinds=("notice",))]

    def test_each_alarm_is_raised_once_as_an_event(self) -> None:
        lines = N.check(False, NOW, self.red())
        self.assertEqual(sorted(self.raised()), ["main-red:2", "worktree-kept:hk-x:2026-12-04T10:00:00+00:00"], lines)
        self.assertEqual(N.check(False, NOW, self.red()), ["owner alarms: none new"])
        self.assertEqual(len(self.raised()), 2)

    def test_a_dry_run_names_them_and_logs_nothing(self) -> None:
        lines = N.check(True, NOW, self.red())
        self.assertTrue(any(ln.startswith("would raise: main-red") for ln in lines), lines)
        self.assertEqual(self.raised(), [])

    def test_nothing_calls_github_but_the_read_of_mains_check_runs(self) -> None:
        # why: decision 5 retired the Owner notices issue (#1766) and its workflow: no gh issue, api or workflow run
        run = self.red()
        N.check(False, NOW, run)
        self.assertEqual([c[:3] for c in run.calls], [["gh", "run", "list"]])
        self.assertFalse(any(word in c for c in run.calls for word in ("issue", "api", "workflow")), run.calls)

    def test_main_unread_is_a_line_and_the_rest_still_raise(self) -> None:
        lines = N.check(False, NOW, Recorder({"run list": done(code=1, stderr="403")}))
        self.assertTrue(any("main not checked" in ln for ln in lines), lines)
        self.assertEqual(self.raised(), ["worktree-kept:hk-x:2026-12-04T10:00:00+00:00"])

    def test_an_open_ask_is_not_an_alarm(self) -> None:
        # why: decision 4 of wiki/projects/housekeeping-rest.md: the session the owner talks to asks it instead
        events.append("ask", "Keep one answers file?", at=NOW - timedelta(days=1), id="D1204-beef", options=["A", "B"])
        lines = N.check(True, NOW, Recorder({"run list": done("[]")}))
        self.assertFalse(any("D1204-beef" in ln for ln in lines), lines)


class SessionLines(unittest.TestCase):
    def setUp(self) -> None:
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.folder = Path(tmp.name) / "events"
        self.shown = Path(tmp.name) / "shown"
        self.trees = Path(tmp.name) / "repo" / ".claude" / "worktrees"
        self.trees.mkdir(parents=True)
        (self.trees / "x").mkdir()
        self.git = Recorder({"worktree list": done(self.porcelain(self.trees.parents[1]))})
        self.where = N.Recheck(self.trees.parents[1], Path(tmp.name) / "last-build.json", self.git)

    @staticmethod
    def porcelain(*paths: Path, branch: str = "") -> str:
        blocks = [f"worktree {p}\nHEAD 0000\nbranch refs/heads/{branch or p.name}\n" for p in paths]
        return "\n".join([MAIN_ENTRY, *blocks])

    def listing(self, answer: subprocess.CompletedProcess[str]) -> None:
        self.git.answers["worktree list"] = answer

    def lines(self, session: str, now: datetime = NOW) -> list[str]:
        return N.session_lines(session, now, self.folder, self.shown, self.where)

    def raise_one(self, trigger: str, key: str, ago: timedelta = timedelta(hours=1), where: str | None = None) -> None:
        if where is None and trigger == "worktree-kept":
            where = f".claude/worktrees/{key.split(':')[1]}"
        fields = {"trigger": trigger, "key": key, "where": where}
        events.append("notice", f"text of {key}", at=NOW - ago, folder=self.folder, **fields)

    def test_an_alarm_is_shown_once_per_session_as_plain_lines(self) -> None:
        self.raise_one("main-red", "main-red:2")
        first = self.lines("s1")
        seen = " (seen 2026-12-05 21:00, not rechecked)"
        self.assertEqual(first, [N.SHOWN_HEAD, f"  text of main-red:2{seen}"])
        self.assertNotIn("AskUserQuestion", "\n".join(first))
        self.assertEqual(self.lines("s1"), [], "the same session is not told twice")
        self.assertEqual(self.lines("s2")[1:], [f"  text of main-red:2{seen}"], "another session is told once too")

    def test_a_deleted_stray_is_not_shown_and_is_marked_resolved(self) -> None:
        # why: 2026-12-09: le-l6-static.log was shown from the sweep's last report after it had been deleted
        key = "worktree-kept:le-l6-static.log:2026-11-27T16:18:41+00:00"
        self.raise_one("worktree-kept", key)
        self.assertEqual(self.lines("s1"), [])
        self.assertIn(key, N.read_keys(N.resolved_file(self.shown)))
        (self.trees / "le-l6-static.log").write_text("back", encoding="utf-8")
        self.assertEqual(self.lines("s2"), [], "a resolved alarm is not shown later")

    def test_a_stray_still_present_is_shown_once(self) -> None:
        (self.trees / "old.log").write_text("x", encoding="utf-8")
        self.raise_one("worktree-kept", "worktree-kept:old.log:2026-12-01T00:00:00+00:00")
        self.assertEqual(self.lines("s1"), [N.SHOWN_HEAD, "  text of worktree-kept:old.log:2026-12-01T00:00:00+00:00"])
        self.assertEqual(self.lines("s1"), [])
        self.assertEqual(N.read_keys(N.resolved_file(self.shown)), set())

    def test_a_pathless_alarm_git_still_lists_outside_the_checkout_is_shown_with_one_git_call(self) -> None:
        # why: HK-L8 review: a worktree outside the main checkout, or an older event, has no path to stat
        self.listing(done(self.porcelain(*(Path(f"/elsewhere/w{n}") for n in range(5)))))
        for n, where in enumerate(("", "..", "../out", "/abs/w", "a/../b")):
            self.raise_one("worktree-kept", f"worktree-kept:w{n}:t", where=where)
        self.assertEqual(len(self.lines("s1")), 6)
        self.assertEqual(N.read_keys(N.resolved_file(self.shown)), set())
        self.assertEqual(self.git.calls, [["git", "-C", str(self.where.checkout), "worktree", "list", "--porcelain"]])

    def test_a_pathless_alarm_whose_worktree_git_no_longer_lists_is_dropped_and_resolved(self) -> None:
        # why: le-l6-static.log, raised before #2050 added where, was shown in every new session after it was gone
        key = "worktree-kept:le-l6-static.log:2026-11-27T16:18:41+00:00"
        self.raise_one("worktree-kept", key, where="")
        self.assertEqual(self.lines("s1"), [])
        self.assertEqual(N.read_keys(N.resolved_file(self.shown)), {key})

    def test_a_pathless_alarm_is_shown_while_git_lists_its_folder_or_branch_inside_the_checkout(self) -> None:
        self.listing(done(self.porcelain(self.trees / "a1", self.trees / "other", branch="agent/claude/b2")))
        self.raise_one("worktree-kept", "worktree-kept:a1:t", where="")
        self.raise_one("worktree-kept", "worktree-kept:b2:t", where="")
        self.assertEqual(
            self.lines("s1"), [N.SHOWN_HEAD, "  text of worktree-kept:a1:t", "  text of worktree-kept:b2:t"]
        )

    def test_a_pathless_name_with_a_suffix_matches_a_worktree_without_it(self) -> None:
        self.listing(done(self.porcelain(Path("/elsewhere/le-l6-static"))))
        key = "worktree-kept:le-l6-static.log:2026-11-27T16:18:41+00:00"
        self.raise_one("worktree-kept", key, where="")
        self.assertEqual(self.lines("s1"), [N.SHOWN_HEAD, f"  text of {key}"])

    def test_a_pathless_stray_still_in_the_worktrees_folder_is_shown_without_git(self) -> None:
        (self.trees / "old.log").write_text("x", encoding="utf-8")
        self.raise_one("worktree-kept", "worktree-kept:old.log:t", where="")
        self.assertEqual(self.lines("s1"), [N.SHOWN_HEAD, "  text of worktree-kept:old.log:t"])
        self.assertEqual(self.git.calls, [])

    def test_a_pathless_alarm_is_shown_not_resolved_when_git_cannot_list(self) -> None:
        def timed_out(args: list[str], **_: Any) -> subprocess.CompletedProcess[str]:
            raise subprocess.TimeoutExpired(args, N.LIST_TIMEOUT)

        def missing(args: list[str], **_: Any) -> subprocess.CompletedProcess[str]:
            raise FileNotFoundError("git")

        failing = (Recorder({"worktree list": done(code=128, stderr="not a git repository")}), timed_out, missing)
        for n, run in enumerate(failing):
            with self.subTest(n=n):
                self.where = self.where._replace(run=run)
                self.raise_one("worktree-kept", f"worktree-kept:gone{n}:t", where="")
                self.assertEqual(self.lines("s")[1:], [f"  text of worktree-kept:gone{n}:t"])
                self.assertEqual(N.read_keys(N.resolved_file(self.shown)), set())

    def submodule_entry(self, ident: str, folder: Path, head: bytes = b"ref: refs/heads/main\n") -> None:
        meta = self.where.checkout / ".git" / "modules" / "external" / "skills" / "worktrees" / ident
        meta.mkdir(parents=True)
        (meta / "gitdir").write_text(f"{folder / '.git'}\n", encoding="utf-8")
        (meta / "HEAD").write_bytes(head)

    def test_a_pathless_submodule_worktree_is_found_in_its_git_folder(self) -> None:
        live = self.where.checkout / "external" / "skills" / ".claude" / "worktrees" / "sub-a"
        live.mkdir(parents=True)
        self.submodule_entry("id-1", live, b"ref: refs/heads/agent/claude/sub-b\n")
        self.submodule_entry("id-2", live.with_name("sub-gone"), b"ref: refs/heads/agent/claude/gone-branch\n")
        self.submodule_entry("id-3", live.with_name("sub-odd"), b"\xff\xfe")
        names = ("sub-a", "sub-b", "id-1", "id-3", "sub-gone", "gone-branch", "id-2")
        for name in names:
            self.raise_one("worktree-kept", f"worktree-kept:{name}:t", where="")
        self.assertEqual(len(self.lines("s1")), 5, "a live entry by folder, branch or id, and an unreadable one by id")
        gone = {f"worktree-kept:{n}:t" for n in ("sub-gone", "gone-branch", "id-2")}
        self.assertEqual(N.read_keys(N.resolved_file(self.shown)), gone)

    def test_git_worktree_list_porcelain_names_folders_and_branch_tails_but_not_prunable_ones(self) -> None:
        text = (
            "worktree /r\nHEAD 1\nbranch refs/heads/main\n\nworktree /r/w/x/\nHEAD 2\ndetached\n\n"
            "worktree /r/w/gone\nHEAD 3\nbranch refs/heads/agent/claude/gone-b\nprunable gitdir file points to non-existent location\n"
            f"\nworktree {Path.home()}/.cache/hart/held-worktrees/h-1/tree\nHEAD 4\nbranch refs/heads/agent/claude/h\n"
        )
        self.assertEqual(N.tree_names(text), {"x"}, "the main checkout's folder and branch are left out")

    def test_a_pathless_alarm_named_after_the_main_checkouts_branch_is_resolved(self) -> None:
        self.listing(done(self.porcelain(Path("/elsewhere/real"))))
        self.raise_one("worktree-kept", "worktree-kept:main:t", where="")
        self.raise_one("worktree-kept", "worktree-kept:real:t", where="")
        self.assertEqual(self.lines("s1"), [N.SHOWN_HEAD, "  text of worktree-kept:real:t"])
        self.assertEqual(N.read_keys(N.resolved_file(self.shown)), {"worktree-kept:main:t"})

    def test_the_worktree_list_runs_with_a_short_timeout_and_other_calls_keep_the_long_one(self) -> None:
        list_run = mock.Mock(return_value=done())
        N.listed_trees(self.where.checkout, list_run)
        self.assertEqual(list_run.call_args.kwargs["timeout"], N.LIST_TIMEOUT)
        with mock.patch.object(N.subprocess, "run", return_value=done()) as run:
            N.run_cmd(["git"])
            N.run_cmd(["git"], timeout=1)
        self.assertEqual([c.kwargs["timeout"] for c in run.call_args_list], [N.GH_TIMEOUT, 1])

    def test_a_submodule_worktree_is_rechecked_at_its_own_path(self) -> None:
        sub = self.trees.parents[1] / "external" / "skills" / ".claude" / "worktrees"
        sub.mkdir(parents=True)
        (sub / "agent-x").mkdir()
        here, gone = "worktree-kept:agent-x:t1", "worktree-kept:agent-y:t2"
        self.raise_one("worktree-kept", here, where="external/skills/.claude/worktrees/agent-x")
        self.raise_one("worktree-kept", gone, where="external/skills/.claude/worktrees/agent-y")
        self.assertEqual(self.lines("s1"), [N.SHOWN_HEAD, f"  text of {here}"])
        self.assertEqual(N.read_keys(N.resolved_file(self.shown)), {gone})

    def test_two_writers_of_the_resolved_file_do_not_take_each_others_temp_file(self) -> None:
        # why: HK-L8 review: one fixed .part name let a second session's os.replace raise FileNotFoundError
        path, real = N.resolved_file(self.shown), os.replace
        calls: list[int] = []

        def replace_after_another_writer(src: Any, dst: Any) -> None:
            calls.append(1)
            if len(calls) == 1:
                with mock.patch.object(N.os, "getpid", return_value=2):
                    N.write_keys(path, {"b"})
            real(src, dst)

        with (
            mock.patch.object(N.os, "getpid", return_value=1),
            mock.patch.object(N.os, "replace", replace_after_another_writer),
        ):
            N.write_keys(path, {"a"})
        self.assertEqual(N.read_keys(path), {"a"})
        self.assertEqual(sorted(p.name for p in path.parent.iterdir() if p.name.startswith("resolved")), ["resolved"])

    def test_a_fresh_portal_stamp_drops_the_portal_alarm(self) -> None:
        built = (NOW - timedelta(hours=2)).isoformat()
        self.raise_one("portal-stale", f"portal-stale:{built}")
        self.where.stamp.write_text(json.dumps({"built": (NOW - timedelta(minutes=1)).isoformat()}), encoding="utf-8")
        self.assertEqual(self.lines("s1"), [])
        self.assertIn(f"portal-stale:{built}", N.read_keys(N.resolved_file(self.shown)))

    def test_a_portal_stamp_still_stale_shows_the_alarm(self) -> None:
        built = (NOW - timedelta(hours=2)).isoformat()
        self.raise_one("portal-stale", f"portal-stale:{built}")
        self.where.stamp.write_text(json.dumps({"built": built}), encoding="utf-8")
        self.assertEqual(self.lines("s1")[1:], [f"  text of portal-stale:{built}"])

    def test_a_new_alarm_is_shown_after_an_old_one(self) -> None:
        self.raise_one("portal-stale", "portal-stale:a")
        self.lines("s1")
        self.raise_one("worktree-kept", "worktree-kept:x:y", timedelta(minutes=5))
        self.assertEqual(self.lines("s1"), [N.SHOWN_HEAD, "  text of worktree-kept:x:y"])

    def test_retired_notices_and_alarms_over_a_day_old_are_not_shown(self) -> None:
        self.raise_one("guard-repeat", "guard:d1")
        self.raise_one("lane-late", "lane-late:p:l:t")
        self.raise_one("main-red", "main-red:1", timedelta(days=2))
        self.assertEqual(self.lines("s1"), [])

    def test_the_hook_reads_the_session_from_the_payload(self) -> None:
        self.raise_one("main-red", "main-red:2")
        out, real = io.StringIO(), N.session_lines
        with (
            mock.patch.object(N, "session_lines", wraps=lambda s, _now: real(s, NOW, self.folder, self.shown)) as shown,
            redirect_stdout(out),
        ):
            self.assertEqual(N.hook(json.dumps({"session_id": "abc"})), 0)
            self.assertEqual(N.hook("not json"), 0)
        self.assertEqual(shown.call_args_list[0].args[0], "abc")
        self.assertIn("text of main-red:2", out.getvalue())


class Edges(unittest.TestCase):
    def setUp(self) -> None:
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.dir = Path(tmp.name)

    def test_a_session_id_becomes_one_safe_file_name(self) -> None:
        self.assertEqual(N.shown_file("../a b/c", self.dir).parent, self.dir)
        self.assertEqual(N.shown_file("", self.dir).name, "unknown")
        self.assertEqual(N.shown_file("..", self.dir).name, "unknown")

    def test_an_unreadable_shown_file_shows_the_alarm_again_not_never(self) -> None:
        events.append("notice", "t", at=NOW, folder=self.dir / "ev", trigger="main-red", key="main-red:9")
        place = N.shown_file("s", self.dir / "shown")
        place.mkdir(parents=True)  # why: a folder where the file should be cannot be read as text
        with self.assertRaises(OSError):
            N.session_lines("s", NOW, self.dir / "ev", self.dir / "shown")

    def test_a_notice_with_no_key_is_never_shown(self) -> None:
        events.append("notice", "t", at=NOW, folder=self.dir / "ev", trigger="main-red")
        self.assertEqual(N.session_lines("s", NOW, self.dir / "ev", self.dir / "shown"), [])

    def test_a_non_object_payload_reads_as_no_session(self) -> None:
        with mock.patch.object(N, "session_lines", return_value=[]) as lines, redirect_stdout(io.StringIO()):
            self.assertEqual(N.hook("[1, 2]"), 0)
        self.assertEqual(lines.call_args.args[0], "")

    def test_a_run_list_that_is_not_a_list_reads_as_no_runs(self) -> None:
        self.assertEqual(N.check_runs(Recorder({"run list": done('{"x": 1}')})), [])
        with self.assertRaises(RuntimeError):
            N.check_runs(Recorder({"run list": done(code=4, stderr="auth")}))

    def test_a_raised_key_from_an_old_notice_holds_back_a_new_one(self) -> None:
        old = [{"kind": "notice", "key": "main-red:2", "github": "sent"}]
        self.assertEqual(N.raise_new([N.Notice("main-red", "main-red:2", "t")], old, True), ["owner alarms: none new"])

    def test_check_raises_portal_stale_on_its_second_reading(self) -> None:
        stamp, seen = self.dir / "last-build.json", self.dir / "seen.json"
        stamp.write_text(json.dumps({"built": (NOW - timedelta(hours=2)).isoformat()}), encoding="utf-8")
        patches = (
            mock.patch.dict(os.environ, {"HART_EVENTS_DIR": str(self.dir / "ev")}),
            mock.patch.object(N, "PORTAL_STAMP", stamp),
            mock.patch.object(N, "PORTAL_SEEN", seen),
            mock.patch.object(N, "SWEEP_REPORT", self.dir / "none.json"),
        )
        for p in patches:
            p.start()
            self.addCleanup(p.stop)
        self.assertEqual(N.check(False, NOW, Recorder({"run list": done("[]")})), ["owner alarms: none new"])
        lines = N.check(False, NOW + timedelta(minutes=30), Recorder({"run list": done("[]")}))
        self.assertTrue(any(ln.startswith("raised: portal-stale") for ln in lines), lines)


class Stamp(unittest.TestCase):
    def test_after_build_writes_the_stamp_and_raises_nothing(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / "status" / "last-build.json"
            self.assertEqual(N.after_build(False, NOW, path), [])
            self.assertEqual(json.loads(path.read_text(encoding="utf-8"))["github"], False)

    def test_notice_is_an_event_kind(self) -> None:
        self.assertIn("notice", events.KINDS)


if __name__ == "__main__":
    unittest.main()
