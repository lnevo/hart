"""factory/repo/orient.py: claims under a project page's Status line, worktrees in progress, the parts that need the
network, and the session-start hook's short form.

Temporary repos stand in for hart; gh, the hosts and the operating flag are replaced, so nothing here touches the
network or the real worktrees.
"""

from __future__ import annotations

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
from orient_case import CLAIM, OR, ROOT, load, page  # noqa: E402
from host_case import fake_worktrees  # noqa: E402
import orient_pages as PAGES  # noqa: E402  # why: on the path once orient_case has loaded orient.py

HOOK = load(ROOT / ".claude/hooks/worktree_sweep.py", "hart_sweep_hook_for_orient_test")


class ParsePageTest(unittest.TestCase):
    def problems(self, text: str) -> list[str]:
        return [msg for _, msg in OR.parse_page("p.md", page(text)).problems]

    def test_claims_directly_under_the_status_line(self):
        got = OR.parse_page(
            "p.md",
            page(f"""
            # Title

            Status: active
            {CLAIM}
            Claimed: agent/claude/y, /r/wt/y, since 2026-11-25 09:30

            Text.
            """),
        )
        self.assertEqual(got.status, "active")
        self.assertEqual(
            [(c.branch, c.path, c.since, c.line) for c in got.claims],
            [
                ("agent/claude/x", "/r/wt/x", "2026-11-25 08:00", 4),
                ("agent/claude/y", "/r/wt/y", "2026-11-25 09:30", 5),
            ],
        )
        self.assertEqual(got.problems, [])

    def test_a_blank_line_between_makes_it_misplaced(self):
        self.assertEqual(
            self.problems(f"""
            Status: active

            {CLAIM}
            """),
            ["Claimed line not directly under the Status line"],
        )

    def test_a_claim_later_in_the_page_is_misplaced(self):
        got = OR.parse_page(
            "p.md",
            page(f"""
            Status: active
            {CLAIM}

            ## Steps

            {CLAIM.replace("/x,", "/z,")}
            """),
        )
        self.assertEqual(len(got.claims), 1)
        self.assertEqual(got.problems, [(6, "Claimed line not directly under the Status line")])

    def test_near_misses_are_reported_not_skipped(self):
        for line in (
            "**Claimed:** agent/claude/x, /r/wt/x, since 2026-11-25 08:00",
            "**Claimed**: agent/claude/x, /r/wt/x, since 2026-11-25 08:00",
            "- Claimed: agent/claude/x, /r/wt/x, since 2026-11-25 08:00",
            "> Claimed: agent/claude/x, /r/wt/x, since 2026-11-25 08:00",
            "Claimed: agent/claude/x /r/wt/x since 2026-11-25 08:00",
            "Claimed: agent/claude/x, /r/wt/x, since 2026-11-25",
        ):
            with self.subTest(line=line):
                got = self.problems(f"Status: active\n{line}\n")
                self.assertEqual(len(got), 1)
                self.assertIn("malformed Claimed line", got[0])

    def test_a_wrapped_claim_is_malformed(self):
        got = OR.parse_page("p.md", "Status: active\nClaimed: agent/claude/x, /r/wt/x, since\n2026-11-25 08:00\n")
        self.assertEqual(got.claims, [])
        self.assertEqual(len(got.problems), 1)

    def test_bad_fields(self):
        self.assertIn(
            "not absolute",
            self.problems("Status: active\nClaimed: agent/claude/x, ./wt/x, since 2026-11-25 08:00\n")[0],
        )
        self.assertIn(
            "not absolute",
            self.problems("Status: active\nClaimed: agent/claude/x, ../wt/x, since 2026-11-25 08:00\n")[0],
        )
        self.assertIn(
            "not a real date",
            self.problems("Status: active\nClaimed: agent/claude/x, /r/x, since 2026-13-01 08:00\n")[0],
        )
        self.assertIn(
            "invalid branch", self.problems("Status: active\nClaimed: agent/../x, /r/x, since 2026-11-25 08:00\n")[0]
        )

    def test_fences_and_comments_are_not_read(self):
        got = OR.parse_page(
            "p.md",
            page(f"""
            ```
            Status: done
            {CLAIM}
            ```
            Status: active
            <!-- {CLAIM} -->
            <!--
            {CLAIM}
            -->
            ~~~~
            {CLAIM}
            ```
            still fenced: {CLAIM}
            ~~~~
            """),
        )
        self.assertEqual((got.status, got.claims, got.problems), ("active", [], []))

    def test_a_comment_marker_in_inline_code_opens_no_comment(self):
        got = OR.parse_page("p.md", f"Wrap it in `<!--` and ``a ` <!-- b``; an open ` tick.\nStatus: active\n{CLAIM}\n")
        self.assertEqual((got.status, len(got.claims), got.problems), ("active", 1, []))
        self.assertEqual(PAGES.comment_start("`x` <!-- y"), 4)
        self.assertEqual(PAGES.comment_start("` <!-- y"), 2)  # an unclosed backtick is literal

    def test_a_claim_on_a_page_that_is_not_active(self):
        self.assertEqual(
            self.problems(f"Status: done (2026-11-24)\n{CLAIM}\n"),
            ["claimed, but the page's Status is done, not active"],
        )
        self.assertEqual(self.problems(f"# T\n{CLAIM}\n"), ["Claimed line not directly under the Status line"])

    def test_bold_status_bullets_are_not_the_status_line(self):
        got = OR.parse_page("p.md", "# T\n\n- **Status:** Active\n\nStatus: parked\n")
        self.assertEqual(got.status, "parked")


class UnlistedDashboardTest(unittest.TestCase):
    """An active page's Dashboard: link that scores.json's dashboards lack is named, so the master page gets it."""

    def tree(self, pages: dict[str, str], dashboards: list[dict] | str) -> Path:
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        root = Path(tmp.name)
        (root / "wiki/projects").mkdir(parents=True)
        for name, text in pages.items():
            (root / "wiki/projects" / name).write_text(text, encoding="utf-8")
        (root / "docs/report-cards").mkdir(parents=True)
        body = dashboards if isinstance(dashboards, str) else json.dumps({"dashboards": dashboards})
        (root / "docs/report-cards/scores.json").write_text(body, encoding="utf-8")
        return root

    def test_only_active_pages_and_their_own_line_are_read(self):
        known, new, old = (f"https://claude.ai/artifact/{x}" for x in ("Known1", "New2", "Old3"))
        root = self.tree(
            {
                "a.md": f"# A\n\nStatus: active\nDashboard: {known} (run); {new} (fixes)\n\nDashboard: {old} in prose\n",
                "b.md": f"# B\n\nStatus: done (2026-11-28)\nDashboard: {old}\n",
                "c.md": "# C\n\nStatus: active\n",
            },
            [{"id": "k", "link": known}],
        )
        got = OR.unlisted_dashboards(root)
        self.assertEqual(len(got), 1)
        self.assertIn(f"wiki/projects/a.md: dashboard {new} is not in docs/report-cards/scores.json", got[0])

    def test_either_link_form_names_the_same_dashboard(self):
        root = self.tree(
            {"a.md": "Status: active\nDashboard: https://claude.ai/code/artifact/Same1\n"},
            [{"id": "s", "link": "https://claude.ai/artifact/Same1"}],
        )
        self.assertEqual(OR.unlisted_dashboards(root), [])

    def test_an_unreadable_master_is_one_line(self):
        root = self.tree({"a.md": "Status: active\nDashboard: https://claude.ai/artifact/X\n"}, "{not json")
        got = OR.unlisted_dashboards(root)
        self.assertEqual(len(got), 1)
        self.assertIn("not read", got[0])


class CoordinatorLineTest(unittest.TestCase):
    """The project's lead: a Lead line in the run directly under an active Status line."""

    def test_a_lead_line_under_an_active_status_with_a_claim(self):
        got = OR.parse_page(
            "p.md",
            page(f"""
            Status: active
            Lead: hart-4e, since 2026-11-27 22:20
            {CLAIM}
            """),
        )
        self.assertEqual([PAGES.Coordinator("p.md", 2, "hart-4e", "2026-11-27 22:20")], got.coordinators)
        self.assertEqual(1, len(got.claims))
        self.assertEqual(([], []), (got.problems, got.queue_problems))

    def test_an_old_coordinator_line_names_no_lead(self):
        got = OR.parse_page("p.md", "Status: active\nCoordinator: hart-4e, since 2026-11-27 22:20\n")
        self.assertEqual(([], []), (got.coordinators, got.queue_problems))

    def test_each_line_that_names_no_lead_is_a_warning(self):
        for text, words in (
            (
                "Status: done (2026-11-27)\nLead: hart-6d, since 2026-11-27 18:13\n",
                "Lead hart-6d on a page whose Status is done, not active",
            ),
            ("Status: active\nLead: hart-4e, 22:20\n", "malformed Lead line"),
            ("Status: active\nLead: hart-4e\n", "the form is: Lead: <session name>"),
            ("Status: active\n\nLead: hart-4e, since 2026-11-27 22:20\n", "not directly under the Status"),
            ("Status: active\nLead: hart-4e, since 2026-13-40 22:20\n", "not a real date and time"),
        ):
            with self.subTest(text):
                got = OR.parse_page("p.md", text)
                self.assertEqual([], got.coordinators)
                self.assertEqual(1, len(got.queue_problems), got.queue_problems)
                self.assertIn(words, got.queue_problems[0][1])
                self.assertEqual([], got.problems)


class NetworkPartsTest(unittest.TestCase):
    def test_open_prs_shapes(self):
        with mock.patch.object(OR, "run", return_value=(0, "not json", "")):
            self.assertIn("not JSON", OR.open_prs())
        with mock.patch.object(OR, "run", return_value=(0, '{"a": 1}', "")):
            self.assertIn("unexpected shape", OR.open_prs())
        with mock.patch.object(OR, "run", return_value=(None, "", "No such file or directory: 'gh'")):
            self.assertEqual(OR.open_prs(), "gh pr list failed (No such file or directory: 'gh')")
        prs = [{"number": 7, "title": "t", "headRefName": "agent/claude/x", "isDraft": False}]
        with mock.patch.object(OR, "run", return_value=(0, json.dumps(prs), "")):
            self.assertEqual(OR.open_prs(), prs)

    def test_operating_flag(self):
        with mock.patch.object(OR, "run", return_value=(0, "operating: by=owner since=x reason=y\n", "")):
            self.assertEqual(OR.operating(), "operating: by=owner since=x reason=y")
        with mock.patch.object(OR, "run", return_value=(1, "not operating\n", "")):
            self.assertEqual(OR.operating(), "not operating")

    def test_deploy_summary(self):
        out = page("""
            == pi
              commit=7b1d9479ba97e1e2f69fc6f87debbdc0a602bacc
              dirty=no
              date=2026-11-25T08:10:08-0500
              source=deploy
              NOTE: shipped from a detached checkout.
              This checkout is 4 commit(s) ahead and 0 behind the deployed one.
              Of them, 2 touch live artifacts; a deploy would ship:
                tools/a.py
                tools/b.py
              WARNING: the host has 1 live-touching commit(s) this checkout lacks; a deploy from here would roll back:
                tools/c.py
            == win
              No deploy stamp (host unreachable, or no deploy since stamps began).
            """)
        self.assertEqual(
            OR.summarize_deploy(out, 1, ""),
            [
                "pi: 7b1d9479 at 2026-11-25T08:10:08-0500 (deploy)",
                "  NOTE: shipped from a detached checkout.",
                "  This checkout is 4 commit(s) ahead and 0 behind the deployed one.",
                "  Of them, 2 touch live artifacts; a deploy would ship 2 paths (make deploy-status lists them)",
                "  WARNING: the host has 1 live-touching commit(s) this checkout lacks; a deploy from here would roll back "
                "1 path (make deploy-status lists them)",
                "win:",
                "  No deploy stamp (host unreachable, or no deploy since stamps began).",
            ],
        )
        self.assertEqual(
            OR.summarize_deploy("", 2, "Unknown option: --x\n"),
            ["deploy status printed nothing (exit 2: Unknown option: --x)"],
        )
        self.assertEqual(
            OR.summarize_deploy("== pi\n  No deploy stamp.\n", 3, "boom\n")[-1], "deploy_status.sh exit 3: boom"
        )


class IngestTest(unittest.TestCase):
    """make orient's "waiting to ingest" lines: each source's states (nothing waiting, waiting, the Pi unreachable,
    not checked), from stubbed checks; nothing here runs a check or reaches a host."""

    OK = (0, "", "")
    DOWN = (255, "", "ssh: connect to host pi.example.invalid port 22: Operation timed out\n")

    def lines(self, pi=OK, mac=(0, "nothing\n", "")):
        with tempfile.TemporaryDirectory() as tmp, mock.patch.dict(os.environ, {"STS_PI_COPY": tmp}):
            return dict(line.split(": ", 1) for line in OR.ingest_lines(pi, mac))

    def test_nothing_waiting(self):
        got = self.lines()
        self.assertEqual(got["JMRI tables, Pi"], "nothing waiting (make tables-pull-pi)")
        self.assertEqual(got["JMRI tables, Mac"], "nothing waiting (make tables-pull)")
        self.assertEqual(got["Operations Pro, Pi"], "nothing waiting (make ops-pull)")
        self.assertEqual(got["DecoderPro roster, Pi"], "nothing waiting (make roster-pull)")
        self.assertEqual(
            got["STS, Pi"],
            "not checked: the live database keeps no change marker, only a dump shows a "
            "change; no dump pulled to this Mac yet (make sts-pull)",
        )
        self.assertEqual(
            self.lines(mac=(0, "absent\n", ""))["JMRI tables, Mac"],
            "nothing waiting (no ~/JMRI_UserFiles/tables.xml) (make tables-pull)",
        )

    def test_waiting(self):
        got = self.lines(pi=(0, "ops\ntables\nroster\n", ""), mac=(0, "waiting\n", ""))
        self.assertEqual(
            got["JMRI tables, Pi"], "a PanelPro Store not yet split in (pulled or not) (make tables-pull-pi)"
        )
        self.assertEqual(
            got["JMRI tables, Mac"], "a PanelPro Store not yet split in (pulled or not) (make tables-pull)"
        )
        self.assertEqual(
            got["Operations Pro, Pi"],
            "the Pi's session changed the Operations files since the last deploy or pull (make ops-pull)",
        )
        self.assertEqual(
            got["DecoderPro roster, Pi"],
            "DecoderPro changed the roster since the last deploy (a "
            "programming session or a new loco) (make roster-pull)",
        )
        self.assertEqual(self.lines(pi=(0, "ops\n", ""))["JMRI tables, Pi"], "nothing waiting (make tables-pull-pi)")
        self.assertEqual("nothing waiting (make roster-pull)", self.lines(pi=(0, "ops\n", ""))["DecoderPro roster, Pi"])

    def test_an_unreachable_pi_is_one_line_per_source(self):
        got = self.lines(pi=self.DOWN)
        down = "Pi unreachable, not checked (ssh: connect to host pi.example.invalid port 22: Operation timed out)"
        self.assertEqual(got["JMRI tables, Pi"], f"{down} (make tables-pull-pi)")
        self.assertEqual(got["Operations Pro, Pi"], f"{down} (make ops-pull)")
        self.assertEqual(got["DecoderPro roster, Pi"], f"{down} (make roster-pull)")
        self.assertEqual(got["JMRI tables, Mac"], "nothing waiting (make tables-pull)")  # the Mac is still read

    def test_not_checked(self):
        hung = (None, "", "timed out after 40 s")
        got = self.lines(pi=hung, mac=(1, "", "Could not check it; nothing pulled.\n"))
        self.assertEqual(got["JMRI tables, Pi"], "Pi check timed out after 40 s, not checked (make tables-pull-pi)")
        self.assertEqual(
            got["JMRI tables, Mac"], "cannot check (exit 1: Could not check it; nothing pulled.) (make tables-pull)"
        )
        self.assertEqual(got["DecoderPro roster, Pi"], "Pi check timed out after 40 s, not checked (make roster-pull)")
        self.assertIn(
            "cannot read the check's answer 'tables junk'",
            self.lines(pi=(0, "tables junk\n", ""))["Operations Pro, Pi"],
        )
        self.assertTrue(self.lines()["STS, Pi"].startswith("not checked: "))

    def test_the_last_sts_dump(self):
        with tempfile.TemporaryDirectory() as tmp, mock.patch.dict(os.environ, {"STS_PI_COPY": tmp}):
            (Path(tmp) / "db").mkdir()
            for name in (
                "sts_db3_20261124-210500.sql.gz",
                "sts_db3_20261125-102733.sql.gz",
                "other.sql.gz",
                "sts_db3_99999999-999999.sql.gz",
                "sts_db3_20261126-000000.sql.gz.part",
            ):
                (Path(tmp) / "db" / name).write_text("")
            self.assertEqual(OR.last_sts_pull(), "last dump 2026-11-25 10:27")

    def test_a_checkout_unlike_origin_main_says_so(self):
        with mock.patch.object(OR, "run", return_value=(0, "", "")):
            self.assertIsNone(OR.ingest_base_note())
        with mock.patch.object(OR, "run", return_value=(1, "", "")) as run:
            self.assertIn("differ from origin/main; merge it in", OR.ingest_base_note())
        self.assertEqual(run.call_args[0][0][:4], ["git", "diff", "--quiet", "origin/main"])
        with mock.patch.object(OR, "run", return_value=(128, "", "fatal: bad revision\n")):
            self.assertIn("cannot tell whether it matches origin/main (fatal: bad revision)", OR.ingest_base_note())

    def test_the_checks_are_the_reused_read_only_ones(self):
        calls = []

        def fake(cmd, timeout):
            calls.append((cmd, timeout))
            return 0, "nothing\n", ""

        with mock.patch.object(OR, "run", side_effect=fake):
            OR.pi_unpulled(), OR.mac_tables()
        self.assertEqual([c[0][1:] for c in calls], [[], ["--status"]])
        self.assertEqual(
            [Path(c[0][0]).relative_to(OR.ROOT).as_posix() for c in calls],
            ["tools/hosts/deploy/pi_unpulled.sh", "jmri/scripts/pull_tables.sh"],
        )
        self.assertTrue(all(t == OR.NET_TIMEOUT for _, t in calls))
        self.assertTrue(all(os.access(c[0][0], os.X_OK) for c in calls), calls)  # run directly, so executable


class SiteDeployTest(unittest.TestCase):
    """make orient's website line, read from the main checkout's .deploy-manifest.json (ADR-040)."""

    def lines(self, record: dict | None, git_results=((0, "0\n", ""), (0, "", ""))) -> list[str]:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            if record is not None:
                (root / ".deploy-manifest.json").write_text(json.dumps(record), encoding="utf-8")
            with mock.patch.object(OR, "ROOT_MAIN", root), mock.patch.object(OR, "run", side_effect=list(git_results)):
                return OR.site_deploy_lines()

    def test_no_record_and_counts_only(self):
        self.assertEqual(self.lines(None), ["website: no deploy record"])
        self.assertEqual(self.lines({"files": 3}), ["website: the last deploy kept counts only (before ADR-040)"])

    def test_record_on_main(self):
        record = {
            "files": 3,
            "deploy": {
                "commit": "0123456789abcdef",
                "branch": "main",
                "dirty": False,
                "worktree": "/elsewhere",
                "finished": "2026-11-25T21:40:00Z",
            },
        }
        self.assertEqual(self.lines(record), ["website: 01234567 at 2026-11-25T21:40:00Z (main, /elsewhere)"])

    def test_record_behind_and_off_main(self):
        record = {
            "deploy": {
                "commit": "0123456789abcdef",
                "branch": "agent/x",
                "dirty": True,
                "worktree": "/w",
                "finished": "t",
            }
        }
        self.assertEqual(
            self.lines(record, ((0, "2\n", ""), (1, "", ""))),
            [
                "website: 01234567 at t (agent/x, /w, uncommitted changes)",
                "  origin/main has 2 commit(s) under www/ that the site lacks",
                "  NOTE: the deployed commit is not on origin/main",
            ],
        )


class SiteDeployUnknownCommitTest(SiteDeployTest):
    def test_unknown_commit_is_named(self):
        record = {"deploy": {"commit": "0123456789abcdef", "branch": "main", "worktree": "/w", "finished": "t"}}
        self.assertEqual(
            self.lines(record, ((128, "", "fatal: bad revision\n"),))[1:],
            ["  cannot compare the deployed commit with origin/main (fatal: bad revision)"],
        )


class HookTest(unittest.TestCase):
    def proc(self, code: str) -> subprocess.Popen:
        return subprocess.Popen([sys.executable, "-c", code], stdout=subprocess.PIPE, stderr=subprocess.PIPE, text=True)

    def test_lines_failure_and_timeout(self):
        import time

        got = HOOK.orient_lines(self.proc("print('Claims (0): none')"), time.monotonic())
        self.assertEqual(got[1:], ["Claims (0): none"])
        got = HOOK.orient_lines(
            self.proc("import sys; print('orient: git broke', file=sys.stderr); sys.exit(2)"), time.monotonic()
        )
        self.assertEqual(got, ["Orient failed: orient: git broke; run make orient"])
        got = HOOK.orient_lines(self.proc("int('x')"), time.monotonic())
        self.assertEqual(
            got, ["Orient failed: ValueError: invalid literal for int() with base 10: 'x'; run make orient"]
        )
        with mock.patch.object(HOOK, "ORIENT_TIMEOUT", 0.5):
            got = HOOK.orient_lines(self.proc("import time; time.sleep(30)"), time.monotonic())
        self.assertEqual(got, ["Orient took over 0.5 s and was stopped; run make orient"])
        self.assertEqual(
            HOOK.orient_lines("Orient did not start (x); run make orient", 0.0),
            ["Orient did not start (x); run make orient"],
        )

    def test_old_checkout_and_start_failure(self):
        with tempfile.TemporaryDirectory() as tmp:
            self.assertIsNone(HOOK.start_orient(tmp, tmp))
        with mock.patch.object(HOOK.subprocess, "Popen", side_effect=OSError("no python")):
            line, _ = HOOK.start_orient(str(ROOT), str(ROOT))
        self.assertEqual(line, "Orient did not start (no python); run make orient")

    def test_the_real_short_form_runs_fast_and_without_network_or_the_hosts_worktrees(self):
        import time

        head = subprocess.run(["git", "rev-parse", "HEAD"], cwd=ROOT, capture_output=True, text=True).stdout.strip()
        with tempfile.TemporaryDirectory() as tmp:
            agent = os.path.join(os.path.realpath(tmp), "agent-x")
            os.mkdir(agent)
            trees = [(str(ROOT), head, None), (agent, head, "agent/claude/x", True, "claude agent agent-x (pid 4242)")]
            with (
                fake_worktrees(OR, trees),
                mock.patch.object(OR.subprocess, "run", wraps=subprocess.run) as run,
            ):
                start = time.monotonic()
                lines = OR.report(short=True, here=str(ROOT))
                took = time.monotonic() - start
        self.assertTrue(any(l.startswith("Worktrees in progress") for l in lines))
        self.assertTrue(any(agent in l and "session running" in l for l in lines), lines)
        self.assertLess(took, HOOK.ORIENT_TIMEOUT)
        programs = {call.args[0][0] for call in run.call_args_list}
        self.assertLessEqual(programs, {"git"})
        self.assertFalse(any("fetch" in call.args[0] for call in run.call_args_list))


if __name__ == "__main__":
    unittest.main()
