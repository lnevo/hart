"""Quiet command output (wiki/projects/platform-modularity-retro.md, PMR-L4)."""

from __future__ import annotations

import contextlib
import io
import os
import sys
import tempfile
import unittest
from pathlib import Path
from typing import Any
from unittest import mock

sys.path[:0] = [
    str(p / "tools/hartlib/src") for p in Path(__file__).resolve().parents if (p / "tools/hartlib/src").is_dir()
][:1] or sys.exit(f"no tools/hartlib/src above {__file__}")
import hartlib.root  # noqa: E402

hartlib.root.use("factory/agent", "factory/audit/tests")
import housekeeping  # noqa: E402
import quiet_log as Q  # noqa: E402
from ready_case import R  # noqa: E402

SWEEP = [
    "worktree sweep: 6 line(s)",
    "removed /r/.claude/worktrees/a (agent/claude/a, PR merged)",
    "waiting /r/.claude/worktrees/b (agent/claude/b): locked",
    "waiting /r/.claude/worktrees/c (agent/claude/c): its PR is open; it goes once the PR is merged",
    "waiting /r/.claude/worktrees/d (agent/claude/d): merged under 30 minutes ago; a later sweep removes it",
    "kept /r/.claude/worktrees/e (agent/claude/e): merged, but has uncommitted or untracked changes",
    "kept /r/.claude/worktrees/f: git worktree remove refused",
    "kept /r/.claude/worktrees/g (worktree-g): no PR yet, and uncommitted or untracked changes",
    "progress prune: 0 line(s)",
]

ORIENT = [
    "Orient 2026-12-11 01:03 (origin/main fetched)",
    "Open PRs (1):",
    "  #1 agent/claude/a: A",
    "Lanes (from the PRs' Lane lines):",
    "Lanes: only the newest 200 merged PRs were read; older merged lanes are not shown",
    "  proj: L1 open #1",
    "Overlap (files changed in two or more places; local worktrees, 1 open PRs):",
    *[f"  f{i}.py: agent/claude/a (PR #1), agent/claude/b" for i in range(7)],
    "Last deploys (compared with this checkout):",
    "  pi: 60642a3f at 2026-12-08 (deploy)",
    "    This checkout is 736 commit(s) ahead and 0 behind the deployed one.",
    "  website: 2ea6f49c at 2026-12-11",
    "Waiting to ingest (what a host holds that the repo lacks):",
    "  JMRI tables, Pi: nothing waiting (make tables-pull-pi)",
    "  STS, Pi: not checked (make sts-pull)",
    "  DecoderPro roster, Pi: nothing waiting (make roster-pull)",
]


class Sweep(unittest.TestCase):
    def test_waiting_and_kept_lines_go_to_the_log_but_merged_and_refused_stay(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            log = Path(tmp) / "sweep.log"
            out = Q.quiet_sweep(SWEEP, log)
            self.assertEqual(log.read_text(encoding="utf-8").splitlines(), SWEEP)
        self.assertEqual(
            out,
            [
                SWEEP[0],
                SWEEP[1],
                SWEEP[4],
                SWEEP[5],
                SWEEP[6],
                SWEEP[7],
                SWEEP[8],
                f"2 waiting worktree line(s) not shown; the whole sweep: {log}",
            ],
        )

    def test_every_kept_line_stays_in_view_whatever_its_reason(self) -> None:
        kept = [
            "kept /r/.claude/worktrees/h (agent/claude/h): copying its progress files failed: disk full",
            "kept /r/.claude/worktrees/i (agent/claude/i): forced remove failed",
            "kept /r/.claude/worktrees/j (agent/claude/j): its PR is merged, but 2 commit(s) are not on origin/main",
            "kept /r/.claude/worktrees/k (agent/claude/k): process 42 (python3) did not exit",
            "kept /r/.claude/worktrees/l (agent/claude/l): it has gitignored files that are not saved",
        ]
        keep, left = Q.brief_sweep([*kept, SWEEP[2]])
        self.assertEqual((keep, left), (kept, 1))

    def test_a_sweep_with_nothing_to_hide_prints_as_it_is_and_writes_no_log(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            log = Path(tmp) / "sweep.log"
            self.assertEqual(Q.quiet_sweep(SWEEP[:2], log), SWEEP[:2])
            self.assertFalse(log.exists())

    def test_a_log_that_cannot_be_written_prints_every_line(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            (Path(tmp) / "file").write_text("x")
            out = Q.quiet_sweep(SWEEP, Path(tmp) / "file/sweep.log")
        self.assertEqual(out[:-1], SWEEP)
        self.assertIn("not saved", out[-1])

    def test_the_land_job_passes_the_log_to_after_land(self) -> None:
        land = housekeeping
        with tempfile.TemporaryDirectory() as tmp:
            log = Path(tmp) / "7.sweep.log"
            with (
                mock.patch.object(land, "tidy", return_value=(True, SWEEP)),
                mock.patch.object(land, "fast_forward_main", return_value=(True, [])),
                mock.patch.object(land, "refresh_feed", return_value=[]),
            ):
                quiet = land.after_land(Path(tmp), lock=Path(tmp) / "lock", quiet=log)
                loud = land.after_land(Path(tmp), lock=Path(tmp) / "lock")
        self.assertEqual(loud, ["housekeeping after the merge:", *SWEEP])
        self.assertEqual(len(quiet), len(loud) - 2 + 1)
        self.assertTrue(quiet[-1].endswith(str(log)))


class Report(unittest.TestCase):
    def test_orient_keeps_its_sections_and_drops_the_tail_detail(self) -> None:
        out = Q.brief_report(ORIENT)
        self.assertNotIn(ORIENT[4], out)
        self.assertIn("  proj: L1 open #1", out)
        self.assertNotIn(ORIENT[-6], out)
        self.assertIn("  website: 2ea6f49c at 2026-12-11", out)
        self.assertIn("  f4.py: agent/claude/a (PR #1), agent/claude/b", out)
        self.assertNotIn("  f5.py: agent/claude/a (PR #1), agent/claude/b", out)
        at = out.index("  f4.py: agent/claude/a (PR #1), agent/claude/b")
        self.assertEqual(out[at + 1], "  and 2 more (VERBOSE=1 or the full report)")
        self.assertEqual(
            out[-2:],
            ["  nothing waiting: JMRI tables, Pi; DecoderPro roster, Pi", "  STS, Pi: not checked (make sts-pull)"],
        )

    def deploys(self, details: list[str]) -> list[str]:
        lines = ["Last deploys (compared with this checkout):", "  pi: 60642a3f at 2026-12-08 (deploy)"]
        lines += ["    " + text for text in details]
        return Q.brief_report([*lines, "  website: 2ea6f49c at 2026-12-11", "Waiting to ingest (x):"])

    def test_deploy_warnings_notes_and_failures_stay_in_view(self) -> None:
        kept = [
            "WARNING: the host has 2 live-touching commit(s) this checkout lacks; a deploy from here would roll back: "
            "3 paths (make deploy-status lists them)",
            "WARNING: 1 live-touching commit(s) on the host are not in this checkout (their changes cancel out).",
            "WARNING: shipped from a checkout with uncommitted changes.",
            "WARNING: the tables.xml shipped is not the committed one (uncommitted, or rewritten by the deploy gates).",
            "NOTE: a redeploy of an older commit (tools/hosts/redeploy_commit.sh); deploy from main to go forward.",
            "NOTE: shipped from a detached checkout (a redeploy of a commit older than source=, or by hand).",
            "NOTE: the deployed commit is not on origin/main",
            "origin/main has 4 commit(s) under www/ that the site lacks",
            "cannot compare the deployed commit with origin/main (bad object)",
            "cannot tell whether the deployed commit is on origin/main (bad object)",
            "The deployed commit is not in this checkout (fetch, or it was never pushed).",
            "The stamp names no commit.",
            "No deploy stamp (host unreachable, or no deploy since stamps began).",
            "Windows host not set on this machine; not read.",
        ]
        out = self.deploys(kept)
        for text in kept:
            with self.subTest(text=text):
                self.assertIn("    " + text, out)

    def test_the_routine_comparison_lines_go_to_the_full_report(self) -> None:
        routine = [
            "Same commit as this checkout.",
            "This checkout is 736 commit(s) ahead and 0 behind the deployed one.",
            "None of the commits ahead changes a live artifact: nothing to deploy.",
            "Of them, 3 touch live artifacts; a deploy would ship: 5 paths (make deploy-status lists them)",
            "Of them, 2 touch live artifacts, but the changes cancel out: a deploy would ship nothing new.",
        ]
        self.assertEqual(
            self.deploys(routine),
            [
                "Last deploys (compared with this checkout):",
                "  pi: 60642a3f at 2026-12-08 (deploy)",
                "  website: 2ea6f49c at 2026-12-11",
                "Waiting to ingest (x):",
            ],
        )

    def test_quiet_report_names_the_full_report(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            log = Q.log_path("orient", "wt/one", Path(tmp))
            out = Q.quiet_report(ORIENT, log)
            self.assertEqual(log.read_text(encoding="utf-8").splitlines(), ORIENT)
        self.assertEqual(log.name, "orient-wt-one.log")
        self.assertEqual(out[-1], f"full report: {log}")


class Ready(unittest.TestCase):
    def setUp(self) -> None:
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.logs = Path(tmp.name)
        env = mock.patch.dict(os.environ, {Q.LOG_ENV: tmp.name})
        env.start()
        self.addCleanup(env.stop)

    def run_main(self, *argv: str) -> tuple[int, str]:
        def fake_ready(_repo: Path, _req: Any, tools: Any) -> Any:
            tools.note("manifest: python3 factory/pipeline/manifest.py check")
            tools.say("Overlap: a.py also changed in PR #9")
            return R.Shipped(5, "https://example.invalid/pull/5", "a" * 40, None, "GitHub gate: docs only")

        with mock.patch.object(R, "ready", fake_ready), contextlib.redirect_stdout(io.StringIO()) as out:
            code = R.main(list(argv))
        return code, out.getvalue()

    def test_the_default_prints_the_result_lines_and_the_log(self) -> None:
        code, out = self.run_main("--body", "b")
        self.assertEqual(code, 0)
        log = Q.log_path("ready", Path.cwd().name)
        progress = [
            line for line in out.splitlines() if line.startswith("progress: ")
        ]  # why: P1's live progress lines; their ETA depends on past runs
        self.assertTrue(
            progress and progress[0].startswith("progress: make ready step 1 of 8 (0%): start; ETA "), progress
        )
        self.assertEqual(
            [line for line in out.splitlines() if not line.startswith("progress: ")],
            [
                "Overlap: a.py also changed in PR #9",
                "PR #5 https://example.invalid/pull/5",
                f"head {'a' * 40}",
                "gate GitHub gate: docs only",
                "remote log (none: no make remote run)",
                f"full log: {log}",
            ],
        )
        self.assertIn("manifest: python3 factory/pipeline/manifest.py check", log.read_text(encoding="utf-8"))

    def test_verbose_prints_the_step_lines_too(self) -> None:
        _, out = self.run_main("--body", "b", "--verbose")
        lines = [
            line for line in out.splitlines() if not line.startswith("progress: ")
        ]  # why: P1's progress lines come first
        self.assertEqual(lines[0], "manifest: python3 factory/pipeline/manifest.py check")


if __name__ == "__main__":
    unittest.main()
