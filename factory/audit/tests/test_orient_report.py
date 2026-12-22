"""factory/repo/orient.py: claims and the report over worktrees in scratch repos (wiki/projects/code-sweep.md)."""

from __future__ import annotations

import io
import json
import os
import subprocess
import sys
import tempfile
import unittest
from datetime import datetime
from pathlib import Path
from unittest import mock

sys.path[:0] = [
    str(p / "tools/hartlib/src") for p in Path(__file__).resolve().parents if (p / "tools/hartlib/src").is_dir()
][:1] or sys.exit(f"no tools/hartlib/src above {__file__}")
import hartlib.root  # noqa: E402

hartlib.root.use("factory/audit/tests")
from orient_case import OR, WT, sh  # noqa: E402
import orient_branches as OB  # noqa: E402  # why: on the path once orient_case has loaded orient.py


class Repo(unittest.TestCase):
    """A repo with origin/main and a projects page, plus worktrees; orient's ROOT points at it."""

    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.base = Path(os.path.realpath(tmp.name))
        self.main = self.base / "main"
        self.main.mkdir()
        sh("git", "init", "-q", "-b", "main", cwd=self.main)
        sh("git", "config", "user.email", "t@example.com", cwd=self.main)
        sh("git", "config", "user.name", "t", cwd=self.main)
        (self.main / "wiki/projects").mkdir(parents=True)
        (self.main / "wiki/projects/work.md").write_text("# Work\n\nStatus: active\n\nBody.\n")
        (self.main / "wiki/projects/old.md").write_text("# Old\n\nStatus: done (2026-11-01)\n")
        sh("git", "add", ".", cwd=self.main)
        sh("git", "commit", "-q", "-m", "init", cwd=self.main)
        sh("git", "update-ref", "refs/remotes/origin/main", "HEAD", cwd=self.main)
        for patch in (
            mock.patch.object(OR, "ROOT", self.main),
            mock.patch.object(OR, "ROOT_MAIN", self.main),
            mock.patch.object(OR, "load_worktrees_module", return_value=WT),
            mock.patch.dict(os.environ, {"HART_TITLES_DIR": str(self.base / "titles")}),  # why: no real tab titles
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


class ClaimTest(Repo):
    def test_claim_then_unclaim(self):
        wt = self.worktree("t1")
        page_path = OR.resolve_page("work", wt, str(wt))
        when = datetime(2026, 11, 25, 8, 5)
        msg = OR.claim(page_path, OR.current_branch(wt), wt, when)
        self.assertIn("claimed work.md", msg)
        text = page_path.read_text()
        self.assertEqual(text.splitlines()[3], f"Claimed: agent/claude/t1, {wt}, since 2026-11-25 08:05")
        self.assertIn("already claimed", OR.claim(page_path, "agent/claude/t1", wt, when))
        self.assertEqual(page_path.read_text(), text)
        OR.claim(page_path, "agent/claude/other", Path("/r/other"), when)
        self.assertEqual(len(OR.parse_page("work.md", page_path.read_text()).claims), 2)
        self.assertIn("unclaimed work.md", OR.unclaim(page_path, "agent/claude/t1"))
        claims = OR.parse_page("work.md", page_path.read_text()).claims
        self.assertEqual([c.branch for c in claims], ["agent/claude/other"])
        with self.assertRaisesRegex(OR.OrientError, "no claim by agent/claude/t1"):
            OR.unclaim(page_path, "agent/claude/t1")

    def test_drop_stale_removes_a_gone_worktrees_line_and_names_the_file(self):
        live = self.worktree("live")
        page_path = live / "wiki/projects/work.md"
        OR.claim(page_path, "agent/claude/gone", Path("/nowhere/gone"), datetime(2026, 11, 24, 10, 0))
        OR.claim(page_path, "agent/claude/live", live, datetime(2026, 11, 24, 10, 5))
        main_page = self.main / "wiki/projects/work.md"
        OR.claim(main_page, "agent/claude/gone", Path("/nowhere/gone"), datetime(2026, 11, 24, 10, 0))
        before_main = main_page.read_text()
        lines = OR.drop_stale(OR.read_trees(WT), WT)
        gone = "Claimed: agent/claude/gone, /nowhere/gone, since 2026-11-24 10:00"
        self.assertIn(f"removed the stale claim line '{gone}' from {page_path}", lines)
        self.assertIn(f"action: remove the stale claim line '{gone}' from {main_page} and commit it", lines)
        self.assertEqual(
            [c.branch for c in OR.parse_page("work.md", page_path.read_text()).claims], ["agent/claude/live"]
        )
        self.assertEqual(main_page.read_text(), before_main)
        self.assertEqual(
            OR.drop_stale(OR.read_trees(WT), WT),
            [lines[0]] if lines[0].startswith("action") else [x for x in lines if x.startswith("action")],
        )

    def test_claim_refuses_what_it_cannot_write(self):
        wt = self.worktree("t2")
        with self.assertRaisesRegex(OR.OrientError, "not active"):
            OR.claim(OR.resolve_page("old.md", wt, str(wt)), "agent/claude/t2", wt, datetime.now())
        broken = wt / "wiki/projects/broken.md"
        broken.write_text("Status: active\n**Claimed:** x\n")
        with self.assertRaisesRegex(OR.OrientError, "fix it first"):
            OR.claim(broken, "agent/claude/t2", wt, datetime.now())
        bare = wt / "wiki/projects/bare.md"
        bare.write_text("# No status\n")
        with self.assertRaisesRegex(OR.OrientError, "no Status line"):
            OR.claim(bare, "agent/claude/t2", wt, datetime.now())
        with self.assertRaisesRegex(OR.OrientError, "comma"):
            OR.claim(OR.resolve_page("work", wt, str(wt)), "agent/claude/t2", Path("/r/a,b"), datetime.now())

    def test_pages_resolve_inside_this_worktrees_projects_only(self):
        wt = self.worktree("t3")
        folder = wt / "wiki/projects"
        self.assertEqual(OR.resolve_page("work", wt, "/"), folder / "work.md")
        self.assertEqual(OR.resolve_page("work.md", wt, "/"), folder / "work.md")
        self.assertEqual(OR.resolve_page("./projects/../projects/work.md", wt, str(wt / "wiki")), folder / "work.md")
        self.assertEqual(OR.resolve_page("wiki/projects/work.md", wt, str(wt)), folder / "work.md")
        for bad, cwd in (
            ("../work.md", folder),
            ("wiki/home.md", wt),
            (str(self.main / "wiki/projects/work.md"), wt),
            ("", wt),
        ):
            with self.subTest(bad=bad), self.assertRaises(OR.OrientError):
                OR.resolve_page(bad, wt, str(cwd))
        with self.assertRaisesRegex(OR.OrientError, "does not exist"):
            OR.resolve_page("nope", wt, str(wt))

    def test_branch_checks(self):
        with self.assertRaisesRegex(OR.OrientError, "not main"):
            OR.current_branch(self.main)
        wt = self.worktree("t4")
        sh("git", "checkout", "-q", "--detach", cwd=wt)
        with self.assertRaisesRegex(OR.OrientError, "detached HEAD"):
            OR.current_branch(wt)

    def test_main_reports_domain_errors_without_a_traceback(self):
        wt = self.worktree("t5")
        err = mock.patch("sys.stderr", new_callable=lambda: __import__("io").StringIO())
        with err as stderr, mock.patch("os.getcwd", return_value=str(wt)):
            self.assertEqual(OR.main(["claim", "old"]), 2)
        self.assertIn("orient: ", stderr.getvalue())
        self.assertNotIn("Traceback", stderr.getvalue())


class ReportTest(Repo):
    def test_a_main_checkout_behind_origin_main_gets_one_line(self):
        self.assertNotIn("main checkout is", "\n".join(OR.report(short=True, here=str(self.main))))
        ahead = self.worktree("ahead", commits=2)
        sh("git", "update-ref", "refs/remotes/origin/main", sh("git", "rev-parse", "HEAD", cwd=ahead), cwd=self.main)
        self.assertIn(
            "main checkout is 2 behind origin/main; hooks run from it (make land and housekeeping fast-forward it)",
            OR.report(short=True, here=str(self.main)),
        )
        sh("git", "checkout", "-q", "-b", "side", cwd=self.main)
        out = OR.report(short=True, here=str(self.main))
        self.assertIn("main checkout: make land and housekeeping will not fast-forward it: on side, not main", out)
        self.assertNotIn("behind", "\n".join(out))

    def test_short_report_shows_claims_and_work_in_progress(self):
        busy = self.worktree("busy", commits=2)
        self.worktree("idle")
        page_path = busy / "wiki/projects/work.md"
        OR.claim(page_path, "agent/claude/busy", busy, datetime(2026, 11, 25, 8, 0))
        (self.main / "wiki/projects/work.md").write_text(
            "Status: active\nClaimed: agent/claude/gone, /nowhere/gone, since 2026-11-24 10:00\n"
            f"Claimed: agent/claude/wrong, {busy}, since 2026-11-24 11:00\n"
        )
        out = "\n".join(OR.report(short=True, here=str(busy)))
        self.assertIn("Claims (3):", out)
        self.assertIn(f"work.md: agent/claude/busy, {busy}, since 2026-11-25 08:00 [worktree present]", out)
        self.assertIn("agent/claude/gone, /nowhere/gone, since 2026-11-24 10:00 [STALE: no worktree", out)
        self.assertIn("[STALE: that worktree is on agent/claude/busy; remove the line in the main checkout]", out)
        self.assertIn("Worktrees in progress (1;", out)
        self.assertIn("agent/claude/busy, 2 ahead", out)
        self.assertIn(f"{busy} (this session)", out)
        self.assertNotIn("agent/claude/idle", out)
        self.assertNotIn("Open PRs", out)
        self.assertNotIn("Waiting to ingest", out)  # the session-start hook: no network, no ingest lines

    def test_one_lead_per_active_project_and_none_named(self):
        out = OR.report(short=True, here=str(self.main))
        self.assertIn(OR.LEADS_NONE, out)
        lone = "  warning: wiki/projects/work.md is active with no Lead line; make takeover PROJECT=work"
        self.assertIn(lone, out, "an active page with no lead is that page's warning")
        self.assertFalse([line for line in out if "ask every session" in line or line.startswith("Queue:")], out)
        (self.main / "wiki/projects/work.md").write_text("Status: active\nLead: hart-4e, since 2026-11-27 22:20\n")
        (self.main / "wiki/projects/new.md").write_text("Status: active\nLead: hart-9a, since 2026-12-11 08:00\n")
        (self.main / "wiki/projects/old.md").write_text(
            "Status: done (2026-11-01)\nLead: hart-6d, since 2026-11-27 18:13\n"
        )
        out = OR.report(short=True, here=str(self.main))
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
            out = OR.report(short=True, here="/")
            return [line for line in out if line.startswith("  warning:") and "no Lead line" not in line]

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

    def test_a_page_with_no_lead_is_said_once_not_again_in_the_lanes_section(self):
        leads = [
            "Leads: none named",
            "  warning: wiki/projects/p.md is active with no Lead line; make takeover PROJECT=p",
        ]
        lanes_warning = "  warning: p has 1 open lane(s) and no Lead line; make takeover PROJECT=p"
        self.assertTrue(OR.unled_twice(lanes_warning, leads))
        self.assertFalse(OR.unled_twice(lanes_warning.replace(" p ", " q "), leads))
        self.assertFalse(OR.unled_twice("  p: X-1 open #9", leads))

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

    def test_the_same_claim_in_many_worktrees_is_listed_once(self):
        first = self.worktree("a1", commits=1)
        OR.claim(first / "wiki/projects/work.md", "agent/claude/a1", first, datetime(2026, 11, 25, 8, 0))
        sh("git", "commit", "-q", "-am", "claim", cwd=first)
        sh("git", "update-ref", "refs/remotes/origin/main", "agent/claude/a1", cwd=self.main)
        self.worktree("a2")  # carries the same claim, from origin/main
        claims, problems = OR.read_claims(OR.read_trees(WT), WT)
        self.assertEqual(len(claims), 1)
        self.assertEqual(problems, [])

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

    def test_a_missing_worktree_folder_is_a_problem(self):
        wt = self.worktree("vanished")
        os.rename(wt, self.base / "elsewhere")
        _, problems = OR.read_claims(OR.read_trees(WT), WT)
        self.assertTrue(any("missing on disk" in p for p in problems), problems)

    def test_a_worktree_the_sweep_removes_while_orient_reads_is_no_problem(self):
        wt = self.worktree("swept")
        trees = OR.read_trees(WT)
        sh("git", "worktree", "remove", "--force", str(wt), cwd=self.main)
        _, problems = OR.read_claims(trees, WT)
        self.assertEqual(problems, [])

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

    def test_different_bad_lines_in_two_worktrees_are_two_problems(self):
        for name, text in (("b1", "Claimed: one"), ("b2", "Claimed: two")):
            wt = self.worktree(name)
            (wt / "wiki/projects/work.md").write_text(f"Status: active\n{text}\n")
        _, problems = OR.read_claims(OR.read_trees(WT), WT)
        self.assertEqual(len(problems), 2, problems)

    def test_a_stale_claim_names_the_worktree_that_holds_it(self):
        wt = self.worktree("holder")
        (wt / "wiki/projects/work.md").write_text(
            "Status: active\nClaimed: agent/claude/gone, /nowhere, since 2026-11-24 10:00\n"
        )
        ((claim, state),) = OR.read_claims(OR.read_trees(WT), WT)[0]
        self.assertEqual(state, f"STALE: no worktree at that path; remove the line in {wt}")

    def test_no_origin_main_is_a_stated_case(self):
        """A fresh or CI clone has no origin/main: one line says so, the count is unknown (never 0), and every
        worktree but the main checkout is listed with its branch and lock."""
        self.worktree("w1", commits=1)
        self.worktree("w2")
        sh("git", "update-ref", "-d", "refs/remotes/origin/main", cwd=self.main)
        trees = OR.read_trees(WT)
        self.assertEqual([t.ahead for t in trees], [None, None, None])
        out = OR.report(short=True, here="/")
        self.assertEqual(out[0], OR.BASE_MISSING)
        text = "\n".join(out)
        self.assertIn("Worktrees in progress (2; origin/main not found, so all but the main checkout):", text)
        self.assertIn("agent/claude/w1, commits ahead unknown, last commit", text)
        self.assertIn("agent/claude/w2, commits ahead unknown", text)
        self.assertNotIn(" 0 ahead", text)
        with mock.patch("os.getcwd", return_value="/"), mock.patch("sys.stdout", new_callable=io.StringIO):
            self.assertEqual(OR.main(["--short"]), 0)

    def test_a_broken_origin_main_lookup_is_an_error(self):
        with (
            mock.patch.object(
                OR.subprocess,
                "run",
                return_value=subprocess.CompletedProcess([], 128, "", "fatal: not a git repository"),
            ),
            self.assertRaisesRegex(OR.OrientError, "not a git repository"),
        ):
            OR.base_exists()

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

    def test_git_failures_are_domain_errors(self):
        with tempfile.TemporaryDirectory() as tmp, mock.patch.object(OR, "ROOT", Path(tmp)):
            with self.assertRaisesRegex(OR.OrientError, "worktree list"):
                OR.read_trees(WT)
        with mock.patch.object(OR.subprocess, "run", side_effect=OR.subprocess.TimeoutExpired("git", 1)):
            with self.assertRaises(OR.OrientError) as late:
                OR.git("status", cwd="/x")
        self.assertEqual(str(late.exception), "git status took over 1 s (in /x)")  # why: orient's text as before F1b
        with mock.patch.object(OR.subprocess, "run", side_effect=FileNotFoundError("git")):
            with self.assertRaisesRegex(OR.OrientError, "git status could not run in") as caught:
                OR.git("status", cwd=OR.ROOT)
        self.assertIsInstance(caught.exception.__cause__, FileNotFoundError)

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

    def test_a_full_pr_list_says_it_is_cut(self):
        prs = [{"number": n, "title": "t", "headRefName": f"b{n}", "isDraft": False} for n in range(OR.PR_LIMIT)]

        def fake(cmd, timeout):
            return (0, json.dumps(prs), "") if cmd[0] == "gh" else (0, "", "")

        with mock.patch.object(OR, "run", side_effect=fake):
            text = "\n".join(OR.report(short=False, here="/"))
        self.assertIn(f"Open PRs ({OR.PR_LIMIT}, the first {OR.PR_LIMIT} only):", text)


class LoneBranchTest(Repo):  # why: LE-16, pushed lane branches with no worktree here
    def pushed(self, name: str, commits: int, when: str = "2026-12-13T05:00:00") -> str:
        sha = sh("git", "rev-parse", "origin/main", cwd=self.main)
        env = os.environ | {"GIT_COMMITTER_DATE": when, "GIT_AUTHOR_DATE": when}
        for i in range(commits):
            sha = subprocess.run(
                ["git", "commit-tree", f"{sha}^{{tree}}", "-p", sha, "-m", f"{name} {i}"],
                cwd=self.main,
                env=env,
                check=True,
                capture_output=True,
                text=True,
            ).stdout.strip()
        sh("git", "update-ref", f"refs/remotes/origin/agent/claude/{name}", sha, cwd=self.main)
        return sha

    def test_short_lists_a_lone_branch_and_leaves_out_landed_and_held_ones(self):
        self.pushed("gone", 2, "2026-12-13T05:00:00")
        self.pushed("landed", 0)  # why: its head is origin/main itself, so nothing is ahead
        held = self.worktree("held", commits=1)
        sh("git", "update-ref", "refs/remotes/origin/agent/claude/held", "HEAD", cwd=held)
        out = OR.report(short=True, here=str(self.main))
        self.assertIn("Lane branches with no worktree (1; pushed, commits not on origin/main):", out)
        self.assertIn("  agent/claude/gone, 2 ahead, last commit 2026-12-13 05:00", out)
        text = "\n".join(out)
        self.assertNotIn("agent/claude/landed", text)
        self.assertNotIn("PR #", text)  # why: --short reads no PRs, so it names none and none missing
        self.assertEqual(text.count("agent/claude/held,"), 1, "the held branch is a worktree line only")

    def test_none_lone_is_no_section(self):
        self.pushed("landed", 0)
        self.assertNotIn("Lane branches", "\n".join(OR.report(short=True, here=str(self.main))))

    def test_full_view_names_the_open_pr_and_caps_the_list(self):
        for n in range(12):
            self.pushed(f"b{n:02}", 1, f"2026-12-{n + 1:02}T08:00:00")
        prs = [{"number": 77, "title": "t", "headRefName": "agent/claude/b11", "isDraft": False}]

        def fake(cmd, timeout):
            return (0, json.dumps(prs), "") if cmd[0] == "gh" else (0, "", "")

        with mock.patch.object(OR, "run", side_effect=fake):
            out = OR.report(short=False, here="/")
        at = out.index("Lane branches with no worktree (12; pushed, commits not on origin/main):")
        self.assertEqual(out[at + 1], "  agent/claude/b11, 1 ahead, last commit 2026-12-12 08:00, PR #77")
        self.assertEqual(out[at + 2], "  agent/claude/b10, 1 ahead, last commit 2026-12-11 08:00, no open PR")
        self.assertEqual(
            out[at + 11], f"  and {12 - OB.LIMIT} more, older: git branch -r --list 'origin/agent/claude/*'"
        )
        self.assertNotIn("agent/claude/b01,", "\n".join(out))

    def test_a_git_failure_is_one_line_not_a_stop(self):
        def broken(*args, **kw):
            raise OR.OrientError("git for-each-ref failed")

        trees = OR.read_trees(WT)
        self.assertEqual(
            OB.lone_section(broken, trees, None, OR.OrientError),
            ["Lane branches with no worktree: not read (git for-each-ref failed)"],
        )

    def test_no_origin_main_is_no_section(self):
        self.pushed("gone", 1)
        trees = OR.read_trees(WT)
        trees[0].ahead = None
        self.assertEqual(OB.lone_section(OR.git, trees, None, OR.OrientError), [])

    def test_the_closed_pr_branch_count_follows_the_lone_branches_in_the_full_view_only(self):
        self.pushed("gone", 1)
        line = "Closed-PR branches on origin, no worktree: 2 safe to delete, 0 kept (as of 2026-12-22 14:00): x"
        calls = []

        def fake(cmd, timeout):
            calls.append(cmd)
            return (0, line + "\n", "") if cmd[-1] == "--summary" else (0, "", "")

        with mock.patch.object(OR, "run", side_effect=fake):
            out = OR.report(short=False, here="/")
            short = OR.report(short=True, here="/")
        at = out.index(line)
        self.assertEqual(out[at - 1], "  agent/claude/gone, 1 ahead, last commit 2026-12-13 05:00, no open PR")
        self.assertEqual(sum(c[-1] == "--summary" for c in calls), 1)
        self.assertNotIn(line, short)
        with mock.patch.object(OR, "run", return_value=(None, "", "timed out after 40 s")):
            self.assertEqual(
                OR.closed_branch_lines(), ["Closed-PR branches on origin: not read (timed out after 40 s)"]
            )
