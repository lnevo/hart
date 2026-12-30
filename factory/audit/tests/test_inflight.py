"""factory/agent/inflight.py and what carries its list, rule R6 (wiki/projects/process-reset.md, lane P-L41)."""

from __future__ import annotations

import json
import os
import shutil
import subprocess
import sys
import tempfile
import unittest
from datetime import datetime
from pathlib import Path
from types import SimpleNamespace
from unittest import mock

sys.path[:0] = [
    str(p / "tools/hartlib/src") for p in Path(__file__).resolve().parents if (p / "tools/hartlib/src").is_dir()
][:1] or sys.exit(f"no tools/hartlib/src above {__file__}")
import hartlib.root  # noqa: E402

ROOT = hartlib.root.REPO_ROOT
hartlib.root.use("factory/agent", "factory/audit/tests")
import inflight  # noqa: E402
from host_case import no_host  # noqa: E402
from test_workflows import Lane  # noqa: E402
from test_worktree_sweep_hook import HOOK  # noqa: E402


def git(cwd: str, *args: str) -> None:
    subprocess.run(["git", "-C", cwd, *args], check=True, capture_output=True)


def tree(path: str, branch: str | None) -> SimpleNamespace:
    return SimpleNamespace(path=path, branch=branch, head="", locked=False)


PRS = [
    {"number": 3, "title": "Mine on GitHub", "headRefName": "agent/claude/a", "files": [{"path": "old.py"}]},
    {"number": 4, "title": "Elsewhere", "headRefName": "agent/claude/b", "files": [{"path": "tools/x/y.py"}]},
]


class Places(unittest.TestCase):
    def test_a_worktree_takes_its_prs_title_and_a_pr_without_one_is_listed_alone(self) -> None:
        changes = {"/w/a": {"a.py"}, "/w/c": set(), "/w/d": None}
        with mock.patch.object(inflight.orient_overlap, "tree_changes", side_effect=lambda t, _: changes[t.path]):
            found, notes = inflight.places(
                [tree("/w/a", "agent/claude/a"), tree("/w/c", "c"), tree("/w/d", "d")], PRS, None
            )
        self.assertEqual([], notes)
        self.assertEqual(
            [
                inflight.Place("agent/claude/a", 3, "Mine on GitHub", "/w/a", ["a.py"]),
                inflight.Place("agent/claude/b", 4, "Elsewhere", None, ["tools/x/y.py"]),
            ],
            found,
        )

    def test_a_worktree_that_cannot_be_read_is_a_note(self) -> None:
        err = inflight.orient_overlap.OverlapError("git status failed")
        with mock.patch.object(inflight.orient_overlap, "tree_changes", side_effect=err):
            found, notes = inflight.places([tree("/w/a", "a")], [], None)
        self.assertEqual(([], ["worktree /w/a not read: git status failed"]), (found, notes))

    def test_a_detached_worktree_holding_a_prs_files_is_that_pr_not_two_places(self) -> None:
        with mock.patch.object(inflight.orient_overlap, "tree_changes", return_value={"old.py"}):
            found, _ = inflight.places([tree("/w/a", None)], PRS, None)
        self.assertEqual(
            [
                inflight.Place("agent/claude/a", 3, "Mine on GitHub", "/w/a", ["old.py"]),
                inflight.Place("agent/claude/b", 4, "Elsewhere", None, ["tools/x/y.py"]),
            ],
            found,
        )


class Lines(unittest.TestCase):
    DATA = {
        "version": 1,
        "written": "2026-12-06T14:00:00",
        "places": [
            {"branch": "agent/claude/b", "pr": 4, "what": "Elsewhere", "worktree": None, "files": ["tools/x/y.py"]},
            {"branch": "agent/claude/me", "pr": None, "what": "me", "worktree": "/w/me", "files": ["tools/x/z.py"]},
        ],
        "notes": ["open PRs not read: offline"],
    }

    def test_show_leaves_out_the_callers_own_work_and_keeps_the_notes(self) -> None:
        out = inflight.show_lines(self.DATA, "/w/me", "agent/claude/me")
        self.assertTrue(out[0].startswith("In flight elsewhere (1 place(s), list from 2026-12-06 14:00). "), out[0])
        self.assertIn("Leave these files alone unless your brief names them", out[0])
        self.assertEqual("  PR #4 (agent/claude/b): Elsewhere: tools/x/y.py", out[1])
        self.assertEqual("  NOTE: open PRs not read: offline", out[2])

    def test_a_failed_pr_read_is_never_a_bare_all_clear(self) -> None:
        alone = {**self.DATA, "places": [self.DATA["places"][1]]}  # type: ignore[index]
        self.assertEqual(
            "  NOTE: open PRs not read: offline", inflight.show_lines(alone, "/w/me", "agent/claude/me")[-1]
        )
        out = inflight.path_lines(alone, ["Makefile"], "/w/me", "agent/claude/me", cwd=str(ROOT))
        self.assertEqual(["Makefile: no live work changes it", "NOTE: open PRs not read: offline"], [out[0], out[-1]])

    def test_paths_match_a_file_or_a_folder_and_name_the_owner(self) -> None:
        out = inflight.path_lines(self.DATA, ["tools/x/", "tools/x/z.py", "docs"], None, None, cwd=str(ROOT))
        self.assertIn("tools/x/: PR #4 (agent/claude/b): Elsewhere changes tools/x/y.py", out)
        self.assertIn("tools/x/z.py: worktree agent/claude/me (topic me) changes tools/x/z.py", out)
        self.assertIn("docs: no live work changes it", out)
        self.assertFalse(inflight.under("tools/xy/a.py", "tools/x"))

    def test_paths_given_as_dot_absolute_or_from_a_subfolder_match_the_same_files(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            top = os.path.realpath(tmp)
            wanted = ["./tools/x", os.path.join(top, "tools", "x"), "tools/q/../x", "."]
            out = inflight.path_lines(self.DATA, wanted, top, None, cwd=top)
            sub = inflight.path_lines(self.DATA, ["y.py", "../../docs"], top, None, cwd=os.path.join(top, "tools/x"))
        for w in wanted:
            self.assertIn(f"{w}: PR #4 (agent/claude/b): Elsewhere changes tools/x/y.py", out)
        self.assertIn("y.py: PR #4 (agent/claude/b): Elsewhere changes tools/x/y.py", sub)
        self.assertIn("../../docs: no live work changes it", sub)

    def test_a_path_outside_the_checkout_is_said_not_understood(self) -> None:
        with tempfile.TemporaryDirectory() as top, tempfile.TemporaryDirectory() as away:
            out = inflight.path_lines(self.DATA, [away, "../.."], top, None, cwd=top)
        self.assertIn(f"{away}: not a path in this repo; give it from the repo root", out)
        self.assertIn("../..: not a path in this repo; give it from the repo root", out)


class Refresh(unittest.TestCase):
    def setUp(self) -> None:
        guard = no_host(worktree_list=True)  # why: each test lists the worktrees of its own temporary repo
        guard.__enter__()
        self.addCleanup(guard.__exit__, None, None, None)

    def test_the_list_holds_live_worktrees_and_open_prs_in_the_common_dir(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            main = os.path.realpath(tmp)
            git(main, "init", "-q", "-b", "main")
            git(main, "-c", "user.email=t@t", "-c", "user.name=t", "commit", "-q", "--allow-empty", "-m", "base")
            work = os.path.join(main, ".claude", "worktrees", "a")
            git(main, "worktree", "add", "-q", "-b", "agent/claude/a", work)
            Path(work, "new.py").write_text("x\n", encoding="utf-8")
            target, count, notes = inflight.refresh(Path(main), lambda: PRS[1:], datetime(2026, 12, 6, 14, 0))
            data = json.loads(Path(target).read_text(encoding="utf-8"))
        self.assertEqual(os.path.join(main, ".git", "hart-inflight.json"), target)
        self.assertEqual(2, count)
        self.assertEqual("2026-12-06T14:00:00", data["written"])
        self.assertEqual(
            [("agent/claude/a", ["new.py"]), ("agent/claude/b", ["tools/x/y.py"])],
            [(p["branch"], p["files"]) for p in data["places"]],
        )
        self.assertTrue(any("origin/main" in n for n in notes))

    def test_a_failed_gh_is_a_note_and_the_worktrees_are_still_listed(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            main = os.path.realpath(tmp)
            git(main, "init", "-q", "-b", "main")
            _, count, notes = inflight.refresh(Path(main), lambda: "gh pr list failed (offline)")
        self.assertEqual(0, count)
        self.assertIn("open PRs not read: gh pr list failed (offline)", notes)


class SessionStart(unittest.TestCase):
    def test_the_hook_starts_the_refresh_without_waiting(self) -> None:
        with mock.patch.object(HOOK.subprocess, "Popen") as popen:
            self.assertEqual([], HOOK.start_inflight(str(ROOT)))
        self.assertEqual(["refresh", "--quiet"], popen.call_args.args[0][2:])
        self.assertTrue(popen.call_args.kwargs["start_new_session"])

    def test_a_refresh_that_cannot_start_is_one_line_and_no_script_none(self) -> None:
        with mock.patch.object(HOOK.subprocess, "Popen", side_effect=OSError("no python")):
            self.assertEqual(
                ["In-flight list not refreshed (no python); run make inflight"], HOOK.start_inflight(str(ROOT))
            )
        with tempfile.TemporaryDirectory() as tmp:
            self.assertEqual([], HOOK.start_inflight(tmp))


@unittest.skipUnless(shutil.which("make"), "make is not installed")
class MakeTargets(unittest.TestCase):
    def dry(self, *args: str) -> str:
        return subprocess.run(
            ["make", "-n", "--no-print-directory", "-C", str(ROOT), "PY=python3", *args],
            capture_output=True,
            text=True,
            check=True,
        ).stdout

    def test_wt_with_paths_prints_the_live_work_first_and_without_none(
        self,
    ) -> None:  # why: R6 names this test; PATHS= is ignored now
        out = self.dry("wt", "TOPIC=x", "PATHS=a b")
        self.assertIn("PATHS is ignored", out)
        self.assertIn("factory/ship.py wt 'x'", out)
        self.assertNotIn("inflight", out)
        self.assertNotIn("ignored", self.dry("wt", "TOPIC=x"))

    def test_orient_succeeds_when_the_in_flight_refresh_fails(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            fake, ran = Path(tmp, "python3"), Path(tmp, "ran")
            fake.write_text(
                f'#!/bin/sh\necho "$*" >> "{ran}"\ncase "$1" in *inflight.py) exit 1;; esac\nexit 0\n', encoding="utf-8"
            )
            fake.chmod(0o755)
            env = dict(os.environ, PATH=f"{tmp}{os.pathsep}{os.environ['PATH']}")
            # why: PY=python3 so the fake runs; the default PY (the repo venv) would run the real orient on the host
            done = subprocess.run(
                ["make", "-s", "-C", str(ROOT), "PY=python3", "orient"], capture_output=True, text=True, env=env
            )
            calls = ran.read_text(encoding="utf-8").splitlines() if ran.is_file() else []
        self.assertEqual(0, done.returncode, done.stderr)
        self.assertEqual(
            [
                "factory/repo/orient.py",
                "factory/agent/inflight.py refresh --quiet",
                "factory/agent/launch_log.py totals --quiet",
            ],
            calls,
        )
        self.assertIn("inflight.py show --offline", self.dry("inflight", "OFFLINE=1"))


@unittest.skipUnless(shutil.which("node"), "node is not installed")
class Briefs(unittest.TestCase):
    LANE = Lane.LANE
    run_flow = Lane.run_flow
    built = Lane.built

    def test_build_and_fix_briefs_carry_the_in_flight_line(self) -> None:
        finding = {"file": "factory/agent/x.py", "line": 3, "severity": "important", "summary": "bad", "scenario": "s"}
        answers = {
            "build": self.built(["factory/agent/x.py"]),
            "review": {"findings": [finding]},
            "verify": {"verdict": "CONFIRMED", "evidence": "e"},
            "fix": self.built(["factory/agent/x.py"]),
            "re-review": {"findings": []},
        }
        out = self.run_flow("lane", answers, {"lanes": [self.LANE]})
        briefs = [c["prompt"] for c in out["calls"] if c["label"].startswith(("build", "fix"))]
        self.assertEqual(2, len(briefs))
        for brief in briefs:
            self.assertIn("before the first edit run make inflight in your worktree", brief)
            self.assertIn("Leave those files alone unless this brief names them", brief)


del Lane


class EditWarning(unittest.TestCase):
    def test_an_edit_of_a_file_another_pr_changes_warns_and_passes(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            main = os.path.realpath(tmp)
            git(main, "init", "-q", "-b", "agent/claude/mine")
            other = {"branch": "agent/claude/other", "pr": 7, "what": "Other work", "worktree": None, "files": ["a.py"]}
            data = {"version": 1, "written": "2026-12-06T14:00:00", "places": [other], "notes": []}
            Path(main, ".git/hart-inflight.json").write_text(json.dumps(data), encoding="utf-8")
            given = {"tool_name": "Edit", "tool_input": {"file_path": f"{main}/a.py"}, "cwd": main, "session_id": "s1"}
            done = subprocess.run(
                [sys.executable, str(ROOT / ".claude/hooks/edit_guard.py")],
                input=json.dumps(given),
                capture_output=True,
                text=True,
            )
        self.assertEqual(0, done.returncode, done.stderr)
        out = json.loads(done.stdout)["hookSpecificOutput"]
        self.assertIn("a.py is also changed by PR #7 (agent/claude/other): Other work", out["additionalContext"])
        self.assertNotIn("permissionDecision", out)


if __name__ == "__main__":
    unittest.main()
