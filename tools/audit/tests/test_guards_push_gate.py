"""The push gate (.claude/hooks/push_gate.py): main_guard.py blocks a `git push` or `gh pr create`
until tools/ci/docs_checks.sh has passed on the commit it ships. Each test builds a throwaway repo whose
docs_checks.sh is a stand-in that passes or fails on a marker file; command text is data, never run, except the
gate's own CLI."""
from __future__ import annotations

import os
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))

from guards_case import ROOT, load, mock_env, run  # noqa: E402

MAIN_GUARD = ROOT / ".claude/hooks/main_guard.py"
CURSOR_GUARD = ROOT / ".cursor/hooks/main_guard.py"
PUSH_GATE = ROOT / ".claude/hooks/push_gate.py"
GATE = load(PUSH_GATE, "hart_push_gate_test")
STAND_IN = "#!/usr/bin/env bash\n[[ ! -e fail-marker ]]\n"


def sh(cwd: Path, *args: str) -> str:
    return subprocess.run(args, cwd=cwd, check=True, capture_output=True, text=True).stdout.strip()


class PushedRevsTest(unittest.TestCase):
    def test_refspec_sources_or_head(self) -> None:
        self.assertEqual(GATE.pushed_revs(["origin"]), ["HEAD"])
        self.assertEqual(GATE.pushed_revs([]), ["HEAD"])
        self.assertEqual(GATE.pushed_revs(["-u", "origin", "HEAD:refs/heads/agent/x"]), ["HEAD"])
        self.assertEqual(GATE.pushed_revs(["-o", "ci.skip", "origin", "+agent/x", "abc:main"]), ["agent/x", "abc"])

    def test_deletes_dry_runs_and_tags_are_not_gated(self) -> None:
        for args in (["origin", "--delete", "agent/x"], ["-d", "origin", "x"], ["-n", "origin"],
                     ["--dry-run", "origin"], ["origin", "--tags"], ["origin", ":agent/x"]):
            self.assertEqual(GATE.pushed_revs(args), [], args)
        self.assertEqual(GATE.pushed_revs(["--tags"]), [])

    def test_tags_beside_a_refspec_still_gate_the_refspec(self) -> None:
        self.assertEqual(GATE.pushed_revs(["origin", "agent/x", "--tags"]), ["agent/x"])
        self.assertEqual(GATE.pushed_revs(["--tags", "origin", "HEAD:refs/heads/agent/x"]), ["HEAD"])

    def test_the_run_command_names_this_file_by_its_absolute_path(self) -> None:
        self.assertEqual(GATE.RUN, f"python3 {PUSH_GATE.resolve()}")

    def test_creates_pr(self) -> None:
        for part in ("gh pr create --title t", "GH_TOKEN=x gh -R o/r pr create", "gh --repo o/r pr create -d"):
            self.assertTrue(GATE.creates_pr(part), part)
        for part in ("gh pr view 3", "gh pr edit 3 --body b", "git push", "echo gh pr create", "make ready FILES=a"):
            self.assertFalse(GATE.creates_pr(part), part)


class PushGateTest(unittest.TestCase):
    def setUp(self) -> None:
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        base = Path(os.path.realpath(tmp.name))
        self.repo, self.cache = base / "repo", base / "cache"
        (self.repo / "tools/ci").mkdir(parents=True)
        (self.repo / GATE.DOCS_CHECKS).write_text(STAND_IN)
        sh(self.repo, "git", "init", "-q", "-b", "main")
        sh(self.repo, "git", "add", ".")
        sh(self.repo, "git", "-c", "user.name=t", "-c", "user.email=t@t", "commit", "-qm", "one")
        sh(self.repo, "git", "switch", "-qc", "agent/x")
        self.head = sh(self.repo, "git", "rev-parse", "HEAD")
        env = mock_env(HART_PUSH_GATE_CACHE=str(self.cache))
        env.__enter__()
        self.addCleanup(env.__exit__, None, None, None)

    def guard(self, command: str, cwd: Path | None = None) -> subprocess.CompletedProcess[str]:
        return run(MAIN_GUARD, command, str(cwd or self.repo))

    def record(self) -> subprocess.CompletedProcess[str]:
        """The gate's CLI started in the repo, with the test's cache. The repo holds no push_gate.py of its own (like
        a worktree cut before the gate): this file, run by its path, checks and records the repo's HEAD."""
        return subprocess.run([sys.executable, str(PUSH_GATE)], cwd=self.repo, capture_output=True, text=True)

    def test_a_push_and_a_pr_wait_for_a_pass_then_go(self) -> None:
        for command in ("git push -u origin HEAD:refs/heads/agent/x", "gh pr create --title t --body b",
                        "cd . && git push origin agent/x"):
            done = self.guard(command)
            self.assertEqual(done.returncode, 2, command)
            self.assertIn(f"has not passed on {self.head[:12]}", done.stderr)
            self.assertIn(f"cd {self.repo} && {GATE.RUN}", done.stderr)
        done = self.record()
        self.assertEqual(done.returncode, 0, done.stderr)
        self.assertTrue((self.cache / self.head).is_file())
        for command in ("git push -u origin HEAD:refs/heads/agent/x", "gh pr create --title t --body b"):
            self.assertEqual(self.guard(command).returncode, 0, command)

    def test_a_new_commit_needs_its_own_pass(self) -> None:
        self.assertEqual(self.record().returncode, 0)
        (self.repo / "a.md").write_text("a\n")
        sh(self.repo, "git", "add", "a.md")
        sh(self.repo, "git", "-c", "user.name=t", "-c", "user.email=t@t", "commit", "-qm", "two")
        self.assertEqual(self.guard("git push origin agent/x").returncode, 2)

    def test_make_ready_deletes_and_other_repos_are_not_gated(self) -> None:
        for command in ('make ready FILES="a.md" MSG="m"', "git push origin --delete agent/old", "git push -n origin"):
            self.assertEqual(self.guard(command).returncode, 0, command)
        other = self.repo.parent / "other"
        other.mkdir()
        sh(other, "git", "init", "-q", "-b", "agent/y")
        self.assertEqual(self.guard("git push origin", cwd=other).returncode, 0)

    def test_a_failed_check_or_a_dirty_tree_records_nothing(self) -> None:
        (self.repo / "fail-marker").write_text("x")
        done = self.record()
        self.assertNotEqual(done.returncode, 0)
        self.assertIn("nothing recorded", done.stderr)
        (self.repo / "fail-marker").unlink()
        (self.repo / GATE.DOCS_CHECKS).write_text(STAND_IN + "# edited\n")
        done = self.record()
        self.assertEqual(done.returncode, 2)
        self.assertIn("tracked files have changes", done.stderr)
        self.assertFalse(self.cache.exists())

    def test_the_cursor_mirror_denies_the_same_push(self) -> None:
        cursor = load(CURSOR_GUARD, "hart_cursor_guard_push_gate_test")
        reply = cursor.decide({"command": "git push origin agent/x", "cwd": str(self.repo),
                               "workspace_roots": [str(self.repo)]})
        self.assertEqual(reply["permission"], "deny")
        self.assertIn("docs_checks.sh", reply["agent_message"])


if __name__ == "__main__":
    unittest.main()
