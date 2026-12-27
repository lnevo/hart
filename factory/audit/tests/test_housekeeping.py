"""factory/agent/housekeeping.py: the branch prune and the sweep step of make housekeeping.

Temporary repos stand in for hart; the sweep and prune scripts are stubs that write down how they were called."""

from __future__ import annotations

import contextlib
import functools
import io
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

ROOT = hartlib.root.REPO_ROOT
DRY_MAKE = ["make", "--no-print-directory", "-n", "-C", str(ROOT), "PY=python3"]
hartlib.root.use("factory/agent", "factory/audit/tests")
from repo_template import cloned_repo, git, load_module, shared  # noqa: E402

HK = load_module("hart_housekeeping_test", ROOT / "factory/agent/housekeeping.py")


PYTHON3_SHIM = """#!/bin/sh
echo "$*" >> "$SHIM_LOG"
case "$1" in
  factory/agent/housekeeping.py) exit "${RC_housekeeping:-0}" ;;
  factory/agent/reconcile.py) exit "${RC_reconcile:-0}" ;;
esac
exit 99
"""


@functools.cache
def recipe_of(*args: str) -> str:
    return subprocess.run([*DRY_MAKE, *args], check=True, capture_output=True, text=True).stdout


def write_shim(base: Path) -> None:
    (base / "python3").write_text(PYTHON3_SHIM)
    (base / "python3").chmod(0o755)


def run_recipe(case: unittest.TestCase, args: list[str], codes: dict[str, int]) -> tuple[int, list[str]]:
    recipe = recipe_of(*args)
    with tempfile.TemporaryDirectory() as tmp:
        base = Path(tmp)
        log = base / "calls.log"
        shim_dir = shared(write_shim).work
        env = {**os.environ, "PATH": f"{shim_dir}{os.pathsep}{os.environ['PATH']}", "SHIM_LOG": str(log)}
        env.update({"RC_" + script.removesuffix(".py"): str(code) for script, code in codes.items()})
        done = subprocess.run(["sh", "-c", recipe], cwd=base, env=env, capture_output=True, text=True)
        calls = log.read_text().splitlines() if log.exists() else []
    case.assertNotIn(99, [done.returncode], done.stderr)
    return done.returncode, calls


class Branches(unittest.TestCase):
    def setUp(self) -> None:
        self.base = shared(cloned_repo).fresh()
        repo = self.repo = self.base / "repo"
        git("branch", "agent/claude/merged", cwd=repo)  # on origin/main already
        git("checkout", "-q", "-b", "agent/claude/unmerged", cwd=repo)
        git("commit", "-q", "--allow-empty", "-m", "work nowhere else", cwd=repo)
        git("checkout", "-q", "main", cwd=repo)
        git("worktree", "add", "-q", "-b", "agent/claude/in-tree", str(self.base / "in-tree"), cwd=repo)

    def branches(self) -> set[str]:
        return set(git("for-each-ref", "--format=%(refname:short)", "refs/heads", cwd=self.repo).splitlines())

    def test_merged_deleted_unmerged_and_worktree_branches_kept_and_a_dry_run_deletes_nothing(self) -> None:
        before = self.branches()
        ok, lines = HK.prune_branches(self.repo, dry_run=True)
        self.assertTrue(ok)
        self.assertEqual(self.branches(), before)
        self.assertEqual(
            lines,
            ["would delete agent/claude/merged", "branches: would delete 1, keep 1 merged ones a worktree has out"],
        )
        ok, lines = HK.prune_branches(self.repo, dry_run=False)
        self.assertTrue(ok, lines)
        self.assertEqual(self.branches(), {"main", "agent/claude/unmerged", "agent/claude/in-tree"})
        self.assertIn("deleted agent/claude/merged", lines)
        self.assertEqual(lines[-1], "branches: deleted 1, refused 0, kept 1 merged ones a worktree has out")

    def test_a_refusal_is_a_line_and_the_branch_stays(self) -> None:
        # merged into origin/main, but the main checkout's main lags it and the branch has no upstream: -d refuses
        git("commit", "-q", "--allow-empty", "-m", "newer main", cwd=self.repo)
        git("push", "-q", "origin", "main", cwd=self.repo)
        git("branch", "agent/claude/lagging", cwd=self.repo)
        git("reset", "-q", "--hard", "HEAD~1", cwd=self.repo)
        ok, lines = HK.prune_branches(self.repo, dry_run=False)
        self.assertTrue(ok)
        self.assertIn("agent/claude/lagging", self.branches())
        self.assertTrue(any(line.startswith("kept agent/claude/lagging: ") for line in lines), lines)
        self.assertEqual(lines[-1], "branches: deleted 1, refused 1, kept 1 merged ones a worktree has out")


STUB = """import sys
from pathlib import Path
with open(Path(__file__).resolve().parents[1] / "calls.txt", "a") as out:
    out.write(Path(__file__).name + " " + " ".join(sys.argv[1:]) + "\\n")
print('{{"lines": ["stub line from ' + Path(__file__).name + '"], "entries": [], "complete": true}}')
sys.exit({code})
"""


def swept(complete: bool = True, lines: tuple[str, ...] = (), entries: tuple[dict, ...] = ()) -> str:
    return json.dumps({"lines": lines, "entries": entries, "complete": complete}) + "\n"


REAL = """import os, sys
os.execv(sys.executable, [sys.executable, {ship!r}, *sys.argv[1:]])
"""


class Tidy(unittest.TestCase):
    def setUp(self) -> None:
        self.base = shared(cloned_repo).fresh()
        self.root = self.base / "repo"
        self.stubs(0)

    def stubs(self, code: int, text: str = STUB) -> None:
        (self.root / "factory").mkdir(exist_ok=True)
        (self.root / "factory/ship.py").write_text(text.format(code=code, ship=str(ROOT / "factory/ship.py")))

    def calls(self) -> list[str]:
        path = self.root / "calls.txt"
        return path.read_text(encoding="utf-8").splitlines() if path.exists() else []

    def test_it_runs_the_one_sweep_with_a_budget_under_the_steps_timeout(self) -> None:
        for dry in (False, True):
            self.assertEqual(HK.tidy(self.root, dry), (True, ["worktree sweep: 1 line(s)", "stub line from ship.py"]))
        self.assertEqual(self.calls(), [f"ship.py sweep --json --budget 480{more}" for more in ("", " --dry-run")])
        self.assertLess(HK.SWEEP_BUDGET, HK.SWEEP_TIMEOUT)

    def test_the_real_sweep_leaves_a_live_sessions_tree_and_its_entry_reaches_the_report(self) -> None:
        self.stubs(0, REAL)
        (self.base / "bin").mkdir()
        (self.base / "bin/gh").write_text("#!/bin/sh\necho '[]'\n")
        (self.base / "bin/gh").chmod(0o755)
        tree = self.root / ".claude/worktrees/agent-live"
        git("worktree", "add", "-q", "-b", "worktree-agent-live", str(tree), "main", cwd=self.root)
        git("worktree", "lock", "--reason", f"claude agent agent-live (pid {os.getpid()})", str(tree), cwd=self.root)
        gitdir = Path(git("rev-parse", "--absolute-git-dir", cwd=tree))
        for name in ("HEAD", "index"):
            os.utime(gitdir / name, (0, 0))
        env = {"PATH": f"{self.base / 'bin'}{os.pathsep}{os.environ['PATH']}", "HOME": str(self.base / "home")}
        entries: list[dict] = []
        with mock.patch.dict(os.environ, env):
            ok, lines = HK.tidy(self.root, False, entries=entries)
        self.assertTrue(ok, lines)
        self.assertTrue(tree.is_dir(), lines)
        self.assertEqual([(e["path"], e["action"], e["reason"]) for e in entries], [(str(tree), "waiting", "locked")])

    def test_a_held_lock_skips_the_run_no_repo_never_raises_and_a_failing_step_does_not_stop_the_next(self) -> None:
        lock, out = self.base / "lock", io.StringIO()
        with HK.held(lock) as got, contextlib.redirect_stdout(out):
            self.assertTrue(got)
            self.assertEqual(HK.run_all(self.root, False, lock=lock, log=self.base / "none.log"), 0)
        self.assertEqual(out.getvalue(), "housekeeping: another run holds the lock; nothing done\n")
        ok, lines = HK.tidy(self.base / "not-a-repo", False)
        self.assertFalse(ok)
        self.assertIn("did not run", lines[-1], lines)
        self.assertEqual(self.calls(), [])
        self.stubs(3)
        ok, lines = HK.tidy(self.root, False)
        self.assertFalse(ok)
        self.assertIn("worktree sweep: exit 3", lines)
        self.assertEqual(len(self.calls()), 1)


class FastForward(unittest.TestCase):
    @staticmethod
    def build(base: Path) -> None:
        cloned_repo(base)
        git("worktree", "add", "-q", "-b", "agent/claude/wt", str(base / "wt"), cwd=base / "repo")
        other = base / "other"
        git("clone", "-q", str(base / "origin.git"), str(other), cwd=base)
        for n in (1, 2):
            git(
                "-c",
                "user.name=t",
                "-c",
                "user.email=t@example.invalid",
                "commit",
                "-q",
                "--allow-empty",
                "-m",
                f"merged {n}",
                cwd=other,
            )
        git("push", "-q", "origin", "main", cwd=other)

    def setUp(self) -> None:
        self.base = shared(FastForward.build).fresh()  # why: the warm and feed tests borrow this setUp
        self.repo, self.tree = self.base / "repo", self.base / "wt"
        self.origin_head = git("rev-parse", "HEAD", cwd=self.base / "other")
        self.start = git("rev-parse", "HEAD", cwd=self.repo)

    def head(self) -> str:
        return git("rev-parse", "HEAD", cwd=self.repo)

    def test_a_clean_main_checkout_is_fast_forwarded_from_a_worktree_and_a_dry_run_moves_nothing(self) -> None:
        (self.repo / "note.txt").write_text("untracked files do not stop it", encoding="utf-8")
        self.assertEqual(HK.main_state(self.tree), "")
        self.assertEqual(
            HK.fast_forward_main(self.tree, dry_run=True)[1], ["main checkout: up to date with origin/main"]
        )  # why: a dry run fetches nothing, so it judges origin/main as last fetched
        git("fetch", "-q", "origin", "main", cwd=self.repo)
        self.assertEqual(
            HK.fast_forward_main(self.tree, dry_run=True)[1],
            ["main checkout: would fast-forward 2 commit(s) to origin/main"],
        )
        self.assertEqual(self.head(), self.start)
        self.assertEqual(
            HK.main_state(self.tree),
            "main checkout is 2 behind origin/main; hooks run from it (make land and housekeeping fast-forward it)",
        )
        self.assertEqual(
            HK.fast_forward_main(self.tree), (True, ["main checkout: fast-forwarded 2 commit(s) to origin/main"])
        )
        self.assertEqual(self.head(), self.origin_head)
        self.assertEqual(HK.fast_forward_main(self.tree), (True, ["main checkout: up to date with origin/main"]))

    def test_a_dirty_checkout_a_merge_in_progress_another_branch_or_a_diverged_main_is_left(self) -> None:
        (self.repo / "note.txt").write_text("x", encoding="utf-8")
        git("add", "note.txt", cwd=self.repo)
        self.assertEqual(
            HK.fast_forward_main(self.tree), (True, ["main checkout: not fast-forwarded: has changes to tracked files"])
        )
        self.assertEqual(self.head(), self.start)
        self.assertEqual(
            HK.main_state(self.tree),
            "main checkout: make land and housekeeping will not fast-forward it: has changes to tracked files",
        )
        git("rm", "-q", "-f", "note.txt", cwd=self.repo)
        merge_head = Path(git("rev-parse", "--absolute-git-dir", cwd=self.repo)) / "MERGE_HEAD"
        merge_head.write_text(self.origin_head + "\n", encoding="utf-8")
        self.assertIn("MERGE_HEAD is present", HK.fast_forward_main(self.tree)[1][0])
        self.assertEqual(self.head(), self.start)
        merge_head.unlink()
        git("checkout", "-q", "-b", "side", cwd=self.repo)
        self.assertEqual(HK.fast_forward_main(self.tree)[1], ["main checkout: not fast-forwarded: on side, not main"])
        self.assertEqual(self.head(), self.start)
        self.assertEqual(
            HK.main_state(self.tree),
            "main checkout: make land and housekeeping will not fast-forward it: on side, not main",
        )
        git("checkout", "-q", "main", cwd=self.repo)
        git("commit", "-q", "--allow-empty", "-m", "local only", cwd=self.repo)
        local = self.head()
        self.assertEqual(
            HK.fast_forward_main(self.tree)[1],
            ["main checkout: not fast-forwarded: has 1 commit(s) not on origin/main"],
        )
        self.assertEqual(self.head(), local)
        self.assertTrue(HK.main_state(self.tree).endswith("has 1 commit(s) not on origin/main"))

    def test_a_failure_is_one_line_and_not_ok_never_an_exception(self) -> None:
        ok, lines = HK.fast_forward_main(self.base / "not-a-repo")
        self.assertFalse(ok)
        self.assertEqual(len(lines), 1)
        self.assertTrue(lines[0].startswith("main checkout: not fast-forwarded"), lines)
        self.assertEqual(HK.main_state(self.base / "not-a-repo"), "")

    def test_a_failed_fetch_makes_the_hourly_run_exit_1(self) -> None:
        def run(cmd: list[str], cwd: object, timeout: float) -> subprocess.CompletedProcess[str]:
            if "fetch" in cmd:
                return subprocess.CompletedProcess(cmd, 128, "", "no network")
            if cmd[0] == "git":
                return HK.run_cmd(cmd, cwd, timeout)
            return subprocess.CompletedProcess(cmd, 0, "", "")

        out = io.StringIO()
        with contextlib.redirect_stdout(out):
            code = HK.run_all(self.tree, False, run, lock=self.base / "lock", log=self.base / "none.log")
        self.assertEqual(code, 1)
        self.assertIn(
            "main checkout: not fast-forwarded (GitCommandError: git fetch failed: no network)",
            out.getvalue().splitlines(),
        )
        self.assertEqual(self.head(), self.start)


class BranchFailures(unittest.TestCase):
    def test_a_git_timeout_is_one_line_and_exit_1_and_the_sweep_lines_still_print(self) -> None:
        def run(cmd: list[str], cwd: object, timeout: float) -> subprocess.CompletedProcess[str]:
            if cmd[:2] == ["git", "fetch"]:
                raise subprocess.TimeoutExpired(cmd, timeout)
            return subprocess.CompletedProcess(cmd, 0, swept(lines=("x",)) if "--json" in cmd else "swept\n", "")

        base = shared(cloned_repo).fresh()
        out = io.StringIO()
        with contextlib.redirect_stdout(out):
            code = HK.run_all(base / "repo", False, run, lock=base / "lock", log=base / "none.log")
        lines = out.getvalue().splitlines()
        self.assertEqual(code, 1)
        self.assertIn("worktree sweep: 1 line(s)", lines)
        self.assertTrue(lines[-3].startswith("branches: did not run: Command '['git', 'fetch'"), lines)
        self.assertEqual(lines[-2:], ["owner notices: 1 line(s)", "swept"])
        self.assertNotIn("dependabot batch: 1 line(s)", lines)

    def test_the_sweeps_entries_are_saved_and_the_owner_notices_run_last_and_a_dry_run_sends_none(self) -> None:
        entry = {"action": "kept", "path": "/w/x", "reason": "stray", "since": "2026-12-01T00:00:00+00:00"}
        report = swept(lines=("kept /w/x (stray): look", "removed /w/y (b, PR merged)"), entries=(entry,))
        calls: list[list[str]] = []

        def run(cmd: list[str], cwd: object, timeout: float) -> subprocess.CompletedProcess[str]:
            calls.append(cmd)
            return subprocess.CompletedProcess(cmd, 0, report + "\n" if "--json" in cmd else "", "")

        base = shared(cloned_repo).fresh()
        repo = base / "repo"
        old = base.parent / "logs/orient-agent-x.log"
        old.parent.mkdir(exist_ok=True)
        old.write_text("x", encoding="utf-8")
        note = repo / ".claude/progress/old.md"
        note.parent.mkdir(parents=True)
        note.write_text("x", encoding="utf-8")
        for path in (old, note):
            os.utime(path, (0, 0))
        for dry in (True, False):
            calls.clear()
            out = io.StringIO()
            idle = mock.patch.object(HK.age_prune, "running_sessions", return_value={})
            with contextlib.redirect_stdout(out), idle:
                HK.run_all(repo, dry, run, lock=base / "lock", log=base / "none.log")
            tail = ["--dry-run"] if dry else []
            self.assertEqual(calls[-1][1:], [str(repo / "factory/agent/owner_notify.py"), "check", *tail])
            self.assertFalse([c for c in calls if any("dependabot_batch" in part for part in c)])
            lines = out.getvalue().splitlines()
            self.assertEqual(lines[:3], ["worktree sweep: 2 line(s)", "kept /w/x (stray): look", lines[2]])
            self.assertEqual((base / "sweep.json").exists(), not dry, "a dry run saves no report")
            self.assertEqual(old.exists(), dry, lines)
            self.assertEqual("would delete logs/orient-agent-x.log" in lines, dry)
            self.assertEqual(note.exists(), dry, "the notes are those of the checkout it runs for")
            self.assertEqual("would move .claude/progress/old.md" in lines, dry)
        self.assertEqual(json.loads((base / "sweep.json").read_text(encoding="utf-8")), [entry])

    def test_a_sweep_with_no_report_fails_its_step_and_leaves_the_last_report(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            saved, entry = Path(tmp) / "sweep.json", {"action": "kept", "path": "/w/x"}
            answers = {
                "good": (0, swept(entries=(entry,))),
                "part": (0, swept(False, ("left 3: out of time",), (entry, entry))),
                "broken": (0, "{broken\nplain line\n"),
                "empty": (0, ""),
                "no entries": (0, '{"lines": []}\n'),
                "odd entries": (0, '{"lines": [], "entries": 3}\n'),
                "failed": (1, swept(False)),
                "late": (None, ""),
            }
            for name, (code, out) in answers.items():

                def run(
                    cmd: list[str], cwd: object, timeout: float, code=code, out=out
                ) -> subprocess.CompletedProcess[str]:
                    if code is None:
                        raise subprocess.TimeoutExpired(cmd, timeout)
                    return subprocess.CompletedProcess(cmd, code, out, "")

                with self.subTest(name):
                    ok, lines = HK.sweep_step(HK.Job(Path(tmp), False, run, saved.with_name("x.log")))
                    self.assertEqual(ok, name in ("good", "part"), lines)
                    count = 1 if name == "good" else 2
                    self.assertEqual(json.loads(saved.read_text(encoding="utf-8")), [entry] * count)
                    self.assertEqual("incomplete" in lines[0], name == "part", lines)
                    if name == "broken":
                        self.assertEqual(lines, ["worktree sweep: printed no valid JSON", "{broken", "plain line"])

    def test_branches_subcommand_exits_1_when_git_cannot_run(self) -> None:
        def run(cmd: list[str], cwd: object, timeout: float) -> subprocess.CompletedProcess[str]:
            raise OSError("no git")

        ok, lines = HK.prune_branches(Path("/nowhere"), False, run)
        self.assertFalse(ok)
        self.assertEqual(lines, ["branches: did not run: no git"])


class Trim(unittest.TestCase):
    def test_a_long_log_keeps_its_last_half_whole_lines(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            log = Path(tmp) / "housekeeping.log"
            log.write_text("".join(f"line {i}\n" for i in range(100)), encoding="utf-8")
            HK.trim(log, limit=100)
            kept = log.read_text(encoding="utf-8").splitlines()
            self.assertEqual(kept[-1], "line 99")
            self.assertTrue(40 <= len(kept) <= 60, len(kept))
            self.assertTrue(all(line.startswith("line ") for line in kept))
            self.assertFalse((Path(tmp) / "housekeeping.log.trim").exists())


class MakeTargets(unittest.TestCase):
    def test_housekeeping_runs_the_sweep_then_reconcile(self) -> None:
        rc, calls = run_recipe(self, ["housekeeping", "DRY=1"], {})
        self.assertEqual(rc, 0)
        self.assertEqual(calls, ["factory/agent/housekeeping.py run --dry-run", "factory/agent/reconcile.py --dry-run"])

    def test_housekeeping_keeps_its_own_exit_code(self) -> None:
        for codes, want in (({"reconcile.py": 3}, 0), ({"housekeeping.py": 2, "reconcile.py": 3}, 2)):
            with self.subTest(codes=codes):
                rc, calls = run_recipe(self, ["housekeeping"], codes)
                self.assertEqual(rc, want)
                self.assertEqual(calls, ["factory/agent/housekeeping.py run", "factory/agent/reconcile.py"])


if __name__ == "__main__":
    unittest.main()
