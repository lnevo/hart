"""factory/repo/orient.py: the report over worktrees in scratch repos (wiki/projects/code-sweep.md)."""

from __future__ import annotations

import io
import json
import os
import sys
import tempfile
import unittest
from datetime import datetime, timedelta
from pathlib import Path
from unittest import mock

sys.path[:0] = [
    str(p / "tools/hartlib/src") for p in Path(__file__).resolve().parents if (p / "tools/hartlib/src").is_dir()
][:1] or sys.exit(f"no tools/hartlib/src above {__file__}")
import hartlib.root  # noqa: E402

hartlib.root.use("factory/audit/tests")
from orient_case import OR, WT, sh  # noqa: E402
from repo_template import shared  # noqa: E402


class Repo(unittest.TestCase):
    """A repo with origin/main and a projects page, plus worktrees; orient's ROOT points at it."""

    @staticmethod
    def build(base: Path) -> None:
        main = base / "main"
        (main / "wiki/projects").mkdir(parents=True)
        sh("git", "init", "-q", "-b", "main", cwd=main)
        sh("git", "config", "user.email", "t@example.com", cwd=main)
        sh("git", "config", "user.name", "t", cwd=main)
        (main / "wiki/projects/work.md").write_text("# Work\n\nStatus: active\n\nBody.\n")
        (main / "wiki/projects/old.md").write_text("# Old\n\nStatus: done (2026-11-01)\n")
        sh("git", "add", ".", cwd=main)
        sh("git", "commit", "-q", "-m", "init", cwd=main)
        sh("git", "update-ref", "refs/remotes/origin/main", "HEAD", cwd=main)

    def setUp(self):
        self.base = shared(self.build).fresh()
        self.main = self.base / "main"
        for patch in (
            mock.patch.object(OR, "ROOT", self.main),
            mock.patch.object(OR, "ROOT_MAIN", self.main),
            mock.patch.object(OR, "HOUSEKEEPING_LAST", self.base / "last.json"),
            mock.patch.dict(os.environ, {"HART_TITLES_DIR": str(self.base / "titles")}),  # why: no real tab titles
            mock.patch.dict(os.environ, {"HART_DESK_QUEUE": str(self.base / "desk.md")}),  # why: no real desk queue
        ):
            patch.start()
            self.addCleanup(patch.stop)

    def worktree(self, name: str, commits: int = 0) -> Path:
        path = self.base / name
        sh("git", "worktree", "add", "-q", "-b", f"agent/claude/{name}", str(path), "origin/main", cwd=self.main)
        for i in range(commits):
            (path / f"f{i}").write_text("x")
            sh("git", "add", f"f{i}", cwd=path)
            sh("git", "commit", "-q", "-m", f"c{i}", cwd=path)
        return path


class MainRedTest(unittest.TestCase):
    NOW = datetime(2026, 12, 11, 3, 0).astimezone()

    def ev(self, kind: str, minute: int, **fields: object) -> dict:
        return {"kind": kind, "at": (self.NOW - timedelta(minutes=60 - minute)).isoformat(), **fields}

    def test_main_red_follows_the_latest_land_or_notice(self) -> None:
        red = self.ev("land", 10, pr=5, exit=OR.MAIN_RED_EXIT)
        self.assertIn("land of #5", OR.main_red([red]))
        self.assertEqual("", OR.main_red([red, self.ev("land", 20, pr=6, exit=0)]))
        failed = self.ev("notice", 30, trigger="main-red", text="failed")
        self.assertIn("failed", OR.main_red([self.ev("land", 5, exit=0), failed]))
        self.assertEqual("", OR.main_red([self.ev("land", 40, exit=1)]))

    def test_a_red_main_is_one_line_until_a_pr_says_it_fixes_it_or_main_is_green(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            folder = Path(tmp)
            red = json.dumps(self.ev("land", 60, pr=3, exit=OR.MAIN_RED_EXIT))
            (folder / f"{self.NOW.date().isoformat()}.jsonl").write_text(red + "\n")

            def lines(prs: list[dict] | str, green: bool = False) -> list[str]:
                return OR.main_red_lines(prs, self.NOW, folder, green=lambda: green)

            (line,) = lines([{"body": "no such line"}, {}])
            self.assertTrue(line.startswith("Main is red (land of #3 at "), line)
            self.assertIn("and no open PR says so", line)
            self.assertEqual([], lines([{"body": "x\nFixes main red: https://github.com/o/r/actions/runs/1\n"}]))
            self.assertEqual([], lines("not read"))
            # why: a re-run or a merge outside make land turns main green with no land event
            self.assertEqual([], lines([], green=True))
            self.assertEqual([], OR.main_red_lines([], self.NOW, folder / "none", green=lambda: False))

    def test_main_green_reads_the_newest_finished_push_or_scheduled_run(self) -> None:
        run = {"status": "completed", "event": "push"}
        ok, bad = {**run, "conclusion": "success"}, {**run, "conclusion": "failure"}
        going = {"status": "in_progress", "event": "push", "conclusion": ""}
        pr_run = {"status": "completed", "event": "pull_request", "conclusion": "success"}
        self.assertTrue(OR.main_green(lambda: [going, pr_run, ok, bad]))
        self.assertFalse(OR.main_green(lambda: [bad, ok]))
        self.assertFalse(OR.main_green(list))
        self.assertFalse(OR.main_green(mock.Mock(side_effect=RuntimeError("gh run list: 1"))))


class ReportTest(Repo):
    def test_main_reports_domain_errors_without_a_traceback(self):
        with (
            mock.patch.object(WT, "worktrees", return_value=[]),
            mock.patch("sys.stderr", new_callable=io.StringIO) as err,
        ):
            self.assertEqual(OR.main(["--short"]), 2)
        self.assertEqual(err.getvalue(), "orient: git worktree list printed no worktree\n")

    def test_the_full_report_says_main_is_red_and_the_short_one_asks_nothing(self):
        net = OR.Network([], [], "not operating", [])
        with (
            mock.patch.object(OR, "ask_network", return_value=net),
            mock.patch.object(OR, "fetch_base", return_value="x"),
            mock.patch.object(OR, "main_red_lines", return_value=["Main is red (x)"]) as red,
        ):
            self.assertNotIn("Main is red (x)", OR.report(short=True, here="/"))
            red.assert_not_called()
            self.assertIn("Main is red (x)", OR.report(short=False, here="/"))
        red.assert_called_once_with([])

    def test_the_full_report_has_every_deploy_and_ingest_line(self):
        (self.base / "db").mkdir()
        (self.base / "db/sts_db3_20261201-093000.sql.gz").write_text("")
        answers = {
            "deploy_status.sh": (0, "== pi\n  commit=0123456789\n  date=today\n  source=main\n", ""),
            "pi_unpulled.sh": (0, "ops\n", ""),
            "pull_tables.sh": (0, "nothing\n", ""),
            "gh": (0, "[]", ""),
        }

        def fake(cmd, timeout):
            return (1, "", "") if cmd[:2] == ["git", "diff"] else answers.get(Path(cmd[0]).name, (0, "", ""))

        with (
            mock.patch.object(OR, "run", side_effect=fake),
            mock.patch.object(OR, "main_red_lines", return_value=[]),
            mock.patch.dict(os.environ, {"STS_PI_COPY": str(self.base)}),
        ):
            out = OR.report(short=False, here="/")
        tail = out[out.index("Last deploys (compared with this checkout):") + 1 :]
        self.assertEqual(
            [line.strip().split(": ")[0] for line in tail],
            ["pi", "website", "Waiting to ingest (what a host holds that the repo lacks):"]
            + ["JMRI tables, Pi", "JMRI tables, Mac", "Operations Pro, Pi", "STS, Pi", "DecoderPro roster, Pi", "NOTE"],
        )
        self.assertEqual(tail[:2], ["  pi: 01234567 at today (main)", "  website: no deploy record"])
        self.assertIn("last dump 2026-12-01 09:30", tail[6])

    def test_a_failed_housekeeping_step_is_one_line_and_all_well_is_none(self):
        last = self.base / "last.json"
        step = {"ok": True, "time": datetime.now().astimezone().isoformat(), "line": "fine"}
        last.write_text(json.dumps({"steps": {"sweep": step}}), encoding="utf-8")
        self.assertEqual([line for line in OR.report(short=True, here="/") if line.startswith("housekeeping")], [])
        last.write_text(json.dumps({"steps": {"sweep": step, "branches": dict(step, ok=False)}}), encoding="utf-8")
        lines = [line for line in OR.report(short=True, here="/") if line.startswith("housekeeping")]
        self.assertEqual(len(lines), 1)
        self.assertIn(f"branches failed at {step['time']}", lines[0])

    def test_the_short_report_ends_with_its_overlap_line(self):
        for name in ("one", "two"):
            path = self.main / ".claude/worktrees" / name
            self.add_at(path, f"agent/claude/{name}")
            (path / "wiki/projects/work.md").write_text(f"# Work\n\nStatus: active\n\n{name}\n")
        self.assertTrue(OR.report(short=True, here="/")[-1].startswith("Overlap"))

    def test_a_main_checkout_behind_origin_main_gets_one_line(self):
        ahead = self.worktree("ahead", commits=2)
        sh("git", "update-ref", "refs/remotes/origin/main", sh("git", "rev-parse", "HEAD", cwd=ahead), cwd=self.main)
        self.assertIn(
            "main checkout is 2 behind origin/main; hooks run from it (make land and housekeeping fast-forward it)",
            OR.report(short=True, here=str(self.main)),
        )

    def test_short_report_shows_work_in_progress(self):
        busy = self.worktree("busy", commits=2)
        self.worktree("idle")
        with mock.patch.object(OR, "ask_network", side_effect=AssertionError("--short asks no network")):
            out = "\n".join(OR.report(short=True, here=str(busy)))
        self.assertIn(OR.LEADS_NONE, out)
        self.assertNotIn("main checkout is", out)
        self.assertIn("Worktrees in progress (1;", out)
        self.assertIn("agent/claude/busy, 2 ahead", out)
        self.assertIn(f"{busy} (this session)", out)
        self.assertNotIn("agent/claude/idle", out)
        self.assertNotIn("Open PRs", out)
        self.assertNotIn("Waiting to ingest", out)  # the session-start hook: no network, no ingest lines

    def leads(self) -> list[str]:
        return OR.queue_lines(OR.queue_trees(OR.read_trees(WT)))

    def test_one_lead_per_active_project_and_none_named(self):
        out = self.leads()
        self.assertIn(OR.LEADS_NONE, out)
        lone = "  warning: wiki/projects/work.md is active with no Lead line; make takeover PROJECT=work"
        self.assertIn(lone, out, "an active page with no lead is that page's warning")
        self.assertFalse([line for line in out if "ask every session" in line or line.startswith("Queue:")], out)
        (self.main / "wiki/projects/work.md").write_text("Status: active\nLead: hart-4e, since 2026-11-27 22:20\n")
        (self.main / "wiki/projects/new.md").write_text("Status: active\nLead: hart-9a, since 2026-12-11 08:00\n")
        (self.main / "wiki/projects/old.md").write_text(
            "Status: done (2026-11-01)\nLead: hart-6d, since 2026-11-27 18:13\n"
        )
        out = self.leads()
        self.assertIn("Leads: new hart-9a, since 2026-12-11 08:00; work hart-4e, since 2026-11-27 22:20", out)
        self.assertFalse([line for line in out if "no Lead line" in line], out)
        warning = [line for line in out if line.startswith("  warning: wiki/projects/old.md:2")]
        self.assertEqual(1, len(warning), out)
        self.assertIn("hart-6d on a page whose Status is done", warning[0])

    def test_stale_copies_in_idle_or_outside_worktrees_give_no_queue_warning(self):
        bad = "Status: done (2026-11-01)\nLead: hart-6d, since 2026-11-27 18:13\n"
        old_page = self.main / "wiki/projects/gone.md"
        old_page.write_text(bad)  # main once carried the bad line; a worktree cut then keeps that copy
        sh("git", "add", "wiki/projects/gone.md", cwd=self.main)
        sh("git", "commit", "-q", "-m", "bad line", cwd=self.main)
        sh("git", "update-ref", "refs/remotes/origin/main", "HEAD", cwd=self.main)
        home = self.main / ".claude/worktrees"
        self.add_at(home / "old", "agent/claude/old")
        outside = self.base / "scratch"  # another session's scratchpad worktree, clean, cut from the same commit
        self.add_at(outside, "agent/claude/scratch")
        sh("git", "rm", "-q", "wiki/projects/gone.md", cwd=self.main)
        sh("git", "commit", "-q", "-m", "removed, not closed: worktree copies of it still count", cwd=self.main)
        sh("git", "update-ref", "refs/remotes/origin/main", "HEAD", cwd=self.main)

        def warnings() -> list[str]:
            return [ln for ln in self.leads() if ln.startswith("  warning:") and "no Lead line" not in ln]

        self.assertEqual(warnings(), [], "idle clean worktrees on origin/main's history, home or outside, are not read")
        (home / "old/wiki/projects/gone.md").write_text(bad + "\n")
        self.assertEqual(len(warnings()), 1, "an uncommitted change under wiki/projects/ makes the copy live")
        (home / "old/wiki/projects/gone.md").write_text(bad)
        with mock.patch.object(
            OR, "lock_state", side_effect=lambda wt, t: "session running" if t.path == str(outside) else ""
        ):
            self.assertIn(f"in {outside}:", "\n".join(warnings()), "a running session's worktree counts wherever it is")
        (outside / "wiki/projects/gone.md").write_text(bad + "\n")
        self.assertIn(f"in {outside}:", "\n".join(warnings()), "so does one outside with uncommitted changes")

    def test_a_worktree_coordinator_line_on_a_page_main_closed_holds_no_queue(self):
        (self.main / "archive/history/wiki/projects").mkdir(parents=True)
        (self.main / "archive/history/wiki/projects/arch.md").write_text("# Arch\n\nStatus: done\n")
        sh("git", "add", ".", cwd=self.main)
        sh("git", "commit", "-q", "-m", "archive", cwd=self.main)
        sh("git", "update-ref", "refs/remotes/origin/main", "HEAD", cwd=self.main)
        kept = self.worktree("kept", commits=1)
        for i, name in enumerate(("arch", "old", "new", "work")):
            (kept / f"wiki/projects/{name}.md").write_text(
                f"Status: active\nLead: hart-{i}, since 2026-12-02 07:3{i}\n"
                + ("Lead: nobody\n" if name == "old" else "")
            )
        trees = [OR.Tree(str(kept), "agent/claude/kept", "", ""), OR.Tree(str(self.main), "main", "", "")]
        holders, warnings = OR.read_queue(trees)
        self.assertEqual(
            [c.page for c in holders], ["new.md", "work.md"], "archived or done on main: skipped; absent: counts"
        )
        self.assertEqual(warnings, [], "a closed page's worktree copy gives no warning either")
        (self.main / "wiki/projects/work.md").write_text("Status: done\n")
        (self.main / "wiki/projects/old.md").write_text("Status: active\n")
        self.assertEqual(
            [c.page for c in OR.read_queue(trees)[0]],
            ["new.md", "old.md", "work.md"],
            "active in the main checkout or on origin/main is enough; listed by page",
        )
        with mock.patch.object(OR, "ROOT_MAIN", self.base / "elsewhere"), self.assertRaises(OR.OrientError):
            OR.read_queue(trees)

    def test_mid_takeover_the_newer_lead_of_a_page_is_the_one_shown(self):
        (self.main / "wiki/projects/work.md").write_text("Status: active\nLead: hart-4e, since 2026-11-27 22:20\n")
        kept = self.worktree("kept", commits=1)
        (kept / "wiki/projects/work.md").write_text("Status: active\nLead: hart-9a, since 2026-12-11 08:00\n")
        trees = [OR.Tree(str(self.main), "main", "", ""), OR.Tree(str(kept), "agent/claude/kept", "", "")]
        self.assertEqual(OR.queue_lines(trees), ["Leads: work hart-9a, since 2026-12-11 08:00"])

    def test_a_git_failure_counts_worktree_coordinator_lines_with_a_warning(self):
        kept = self.worktree("kept", commits=1)
        (kept / "wiki/projects/closed.md").write_text(
            "# Closed\n\nStatus: active\nLead: hart-64, since 2026-12-02 07:30\n"
        )
        trees = [OR.Tree(str(self.main), "main", "", ""), OR.Tree(str(kept), "agent/claude/kept", "", "")]
        with mock.patch.object(OR, "git", side_effect=OR.OrientError("git ls-tree failed")):
            holders, warnings = OR.read_queue(trees)
        self.assertEqual([c.name for c in holders], ["hart-64"])
        self.assertEqual(
            warnings,
            [
                "  warning: wiki/projects/work.md is active with no Lead line; make takeover PROJECT=work",
                "  warning: worktree Lead lines counted unchecked: git ls-tree failed",
            ],
        )

    def add_at(self, path: Path, branch: str) -> None:
        sh("git", "worktree", "add", "-q", "-b", branch, str(path), "origin/main", cwd=self.main)

    def test_a_live_lock_counts_as_in_progress(self):
        wt = self.worktree("locked")
        sh(
            "git",
            "worktree",
            "lock",
            "--reason",
            f"claude agent x (pid {os.getpid()} start Mon Jan  1 00:00:00 2001)",
            str(wt),
            cwd=self.main,
        )
        with mock.patch.object(WT, "lock_session_gone", return_value=False):
            busy = OR.in_progress(OR.read_trees(WT))
        self.assertEqual([(t.branch, t.lock) for t in busy], [("agent/claude/locked", "session running")])
        with mock.patch.object(WT, "lock_session_gone", return_value=True):
            self.assertEqual(OR.in_progress(OR.read_trees(WT)), [])

    def test_a_page_that_is_not_utf8_is_named_in_both_reports(self):
        page = self.main / "wiki/projects/bad.md"
        page.write_bytes(b"# Bad\n\n\xff\n")
        for short in (True, False):
            with self.subTest(short=short), mock.patch.object(OR, "ask_network", return_value=OR.NO_NETWORK):
                lines = OR.report(short, str(self.main))
                self.assertEqual(1, sum(f"{page}: cannot read (" in line for line in lines), lines)

    def test_a_missing_worktree_folder_is_one_line_of_the_report(self):
        wt = self.worktree("vanished")
        os.rename(wt, self.base / "elsewhere")
        self.assertIn(
            f"Worktree {wt} is missing on disk (git worktree prune)", OR.report(short=True, here=str(self.main))
        )

    def test_a_worktree_the_sweep_removes_while_orient_reads_is_no_problem(self):
        wt = self.worktree("swept")
        trees = OR.read_trees(WT)
        sh("git", "worktree", "remove", "--force", str(wt), cwd=self.main)
        self.assertEqual(OR.missing_lines(trees, WT), [])

    def test_a_worktree_with_no_commit_yet_does_not_stop_orient(self):
        real = WT.worktrees
        unborn = WT.Worktree(
            str(self.base / "orphan"),
            "0" * 40,
            "agent/claude/orphan",
            True,
            f"claude agent x (pid {os.getpid()} start x)",
        )
        with (
            mock.patch.object(WT, "worktrees", side_effect=lambda cwd=None: real(cwd) + [unborn]),
            mock.patch.object(WT, "lock_session_gone", return_value=False),
        ):
            trees = OR.read_trees(WT)
            line = OR.tree_line(OR.in_progress(trees)[0], {}, "/")
        tree = trees[-1]
        self.assertEqual((tree.ahead, tree.last), (0, None))
        self.assertIn("agent/claude/orphan, 0 ahead, no commit", line)

    def test_no_origin_main_is_a_stated_case(self):
        """A fresh or CI clone has no origin/main: one line says so, the count is unknown (never 0), and every
        worktree but the main checkout is listed with its branch and lock."""
        self.worktree("w1", commits=1)
        self.worktree("w2")
        sh("git", "update-ref", "-d", "refs/remotes/origin/main", cwd=self.main)
        trees = OR.read_trees(WT)
        self.assertEqual([t.ahead for t in trees], [None, None, None])
        with mock.patch("os.getcwd", return_value="/"), mock.patch("sys.stdout", new_callable=io.StringIO) as said:
            self.assertEqual(OR.main(["--short"]), 0)
        text = said.getvalue()
        self.assertEqual(text.splitlines()[0], OR.BASE_MISSING)
        self.assertIn("Worktrees in progress (2; origin/main not found, so all but the main checkout):", text)
        self.assertIn("agent/claude/w1, commits ahead unknown, last commit", text)
        self.assertIn("agent/claude/w2, commits ahead unknown", text)
        self.assertNotIn(" 0 ahead", text)

    def test_a_worktree_failure_stops_before_any_network_call(self):
        calls = []

        def fake(cmd, timeout):
            calls.append(cmd[0])
            return 1, "", "offline"

        with (
            mock.patch.object(OR, "run", side_effect=fake),
            mock.patch.object(WT, "worktrees", return_value=[]),
            mock.patch.object(OR, "ROOT", self.base),
            self.assertRaisesRegex(OR.OrientError, "worktree list"),
        ):
            OR.report(short=False, here="/")
        self.assertEqual(calls, ["git"])  # the fetch only; gh, the hosts and the flag were never asked

    def test_the_open_prs_are_one_gh_list_or_why_it_is_none(self):
        self.assertEqual(
            OR.gh_list("open", 200, "number,files"),
            ["gh", "pr", "list", "--state", "open", "--limit", "200", "--json", "number,files"],
        )
        self.assertEqual(OR.pr_json(""), [])
        self.assertEqual(OR.pr_json('[{"number": 1}]'), [{"number": 1}])
        self.assertEqual(OR.pr_json("{"), "gh pr list printed something that is not JSON")
        self.assertEqual(OR.pr_json('[{"title": "x"}]'), "gh pr list printed an unexpected shape")

    def test_full_report_says_when_the_network_parts_fail(self):
        self.worktree("w", commits=1)

        def fake(cmd, timeout):
            if cmd[0] == "gh":
                return 1, "", "To get started with GitHub CLI, please run:  gh auth login\nmore"
            if cmd[0] == "git":
                return 128, "", "fatal: unable to access 'https://github.com/': Could not resolve host"
            if cmd[0].endswith("operating.sh"):
                return 2, "", "operating.sh: cannot read the flag"
            return None, "", "timed out after 40 s"

        with mock.patch.object(OR, "run", side_effect=fake):
            out = OR.report(short=False, here="/")
        text = "\n".join(out)
        self.assertIn("origin/main NOT fetched (fatal: unable to access", text)
        self.assertIn("Operating flag: cannot read the operating flag (operating.sh: cannot read the flag)", text)
        self.assertIn("Open PRs: gh pr list failed (To get started with GitHub CLI", text)
        self.assertIn("deploy status unavailable (timed out after 40 s)", text)
        self.assertIn("Waiting to ingest (what a host holds that the repo lacks):", text)
        self.assertIn("  JMRI tables, Pi: Pi check timed out after 40 s, not checked (make tables-pull-pi)", text)
        self.assertIn("  STS, Pi: not checked: ", text)
        self.assertNotIn("Traceback", text)
