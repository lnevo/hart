from __future__ import annotations

import os
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

sys.path[:0] = [
    str(p / "tools/hartlib/src") for p in Path(__file__).resolve().parents if (p / "tools/hartlib/src").is_dir()
][:1] or sys.exit(f"no tools/hartlib/src above {__file__}")
import hartlib.root  # noqa: E402

hartlib.root.use("factory/audit/tests")

from guards_case import ROOT, load, mock_env, run

MAIN_GUARD = ROOT / ".claude/hooks/main_guard.py"
CURSOR_ADAPTER = ROOT / ".claude/hooks/cursor_adapter.py"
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
        for args in (
            ["origin", "--delete", "agent/x"],
            ["-d", "origin", "x"],
            ["-n", "origin"],
            ["--dry-run", "origin"],
            ["origin", "--tags"],
            ["origin", ":agent/x"],
        ):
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
        (self.repo / "factory/ci").mkdir(parents=True)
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
        return subprocess.run([sys.executable, str(PUSH_GATE)], cwd=self.repo, capture_output=True, text=True)

    def commit(self, name: str) -> None:
        (self.repo / name).write_text("a\n")
        sh(self.repo, "git", "add", name)
        sh(self.repo, "git", "-c", "user.name=t", "-c", "user.email=t@t", "commit", "-qm", name)

    def test_a_push_or_a_pr_runs_the_checks_and_records_a_pass(self) -> None:
        for command in (
            "git push -u origin HEAD:refs/heads/agent/x",
            "gh pr create --title t --body b",
            "cd . && git push origin agent/x",
        ):
            done = self.guard(command)
            self.assertEqual(done.returncode, 0, (command, done.stderr))
        self.assertTrue((self.cache / self.head).is_file())

    def test_a_failing_check_blocks_and_records_nothing(self) -> None:
        (self.repo / "fail-marker").write_text("x")
        done = self.guard("git push -u origin HEAD")
        self.assertEqual(done.returncode, 2)
        self.assertIn("BLOCKED [docs-gate]", done.stderr)
        self.assertIn(f"{GATE.DOCS_CHECKS} failed (exit 1) on {self.head[:12]}", done.stderr)
        self.assertIn(f"Do instead: bash {GATE.DOCS_CHECKS}", done.stderr)
        self.assertFalse(self.cache.exists())

    def test_a_checkout_from_before_the_factory_move_is_still_gated(self) -> None:
        (self.repo / "tools/ci").mkdir(parents=True)
        sh(self.repo, "git", "mv", GATE.DOCS_CHECKS, GATE.DOCS_CHECKS_BEFORE)
        sh(self.repo, "git", "-c", "user.name=t", "-c", "user.email=t@t", "commit", "-qm", "before W5")
        head = sh(self.repo, "git", "rev-parse", "HEAD")
        (self.repo / "fail-marker").write_text("x")
        done = self.guard("git push -u origin HEAD")
        self.assertEqual(done.returncode, 2, done.stderr)
        self.assertIn(f"{GATE.DOCS_CHECKS_BEFORE} failed (exit 1) on {head[:12]}", done.stderr)

    def test_a_recorded_pass_skips_the_run_and_a_new_commit_runs_again(self) -> None:
        self.assertEqual(self.record().returncode, 0)
        (self.repo / "fail-marker").write_text("x")
        self.assertEqual(self.guard("git push origin agent/x").returncode, 0, "the pass on HEAD is recorded")
        self.commit("a.md")
        self.assertEqual(self.guard("git push origin agent/x").returncode, 2)

    def test_a_commit_and_a_push_in_one_line_check_the_working_tree(self) -> None:
        (self.repo / GATE.DOCS_CHECKS).write_text(STAND_IN + "# edited\n")
        command = f"git commit -qm x {GATE.DOCS_CHECKS} && git push -u origin HEAD"
        self.assertEqual(self.guard(command).returncode, 0)
        self.assertFalse(self.cache.exists(), "the commit does not exist yet, so no pass is recorded")
        (self.repo / "fail-marker").write_text("x")
        done = self.guard(command)
        self.assertEqual(done.returncode, 2)
        self.assertIn("failed (exit 1) on the working tree", done.stderr)

    def test_a_push_with_uncommitted_changes_or_of_another_commit_waits(self) -> None:
        (self.repo / GATE.DOCS_CHECKS).write_text(STAND_IN + "# edited\n")
        done = self.guard("git push origin agent/x")
        self.assertEqual(done.returncode, 2)
        self.assertIn("commit them first", done.stderr)
        sh(self.repo, "git", "checkout", "-q", "--", GATE.DOCS_CHECKS)
        self.commit("b.md")
        done = self.guard("git push origin HEAD~1:refs/heads/agent/y")
        self.assertEqual(done.returncode, 2)
        self.assertIn(f"cd {self.repo} && {GATE.RUN}", done.stderr)

    def test_make_ready_deletes_and_other_repos_are_not_gated(self) -> None:
        (self.repo / "fail-marker").write_text("x")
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
        (self.repo / "fail-marker").write_text("x")
        cursor = load(CURSOR_ADAPTER, "hart_cursor_adapter_push_gate_test")
        reply = cursor.run(
            "main_guard.py",
            {
                "command": "git push origin agent/x",
                "cwd": str(self.repo),
                "workspace_roots": [str(self.repo)],
                "hook_event_name": "beforeShellExecution",
            },
        )
        self.assertEqual(reply["permission"], "deny")
        self.assertIn("docs_checks.sh", reply["agent_message"])


if __name__ == "__main__":
    unittest.main()
