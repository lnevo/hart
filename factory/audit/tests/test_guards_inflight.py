"""The edit guard's in-flight warning, rule R54 (wiki/projects/process-reset.md, lane P-L41)."""

from __future__ import annotations

import io
import json
import os
import subprocess
import sys
import tempfile
import time
import unittest
from contextlib import redirect_stdout
from pathlib import Path
from unittest import mock

sys.path[:0] = [
    str(p / "tools/hartlib/src") for p in Path(__file__).resolve().parents if (p / "tools/hartlib/src").is_dir()
][:1] or sys.exit(f"no tools/hartlib/src above {__file__}")
import hartlib.root  # noqa: E402

hartlib.root.use("factory/audit/tests")

from guards_case import GIT_ONLY_PATH, ROOT, load  # noqa: E402

EDIT_GUARD = ROOT / ".claude/hooks/edit_guard.py"
WARN = load(ROOT / ".claude/hooks/inflight_warn.py", "inflight_warn_test")


def git(cwd: str, *args: str) -> None:
    subprocess.run(["git", "-C", cwd, *args], check=True, capture_output=True)


class Repo(unittest.TestCase):
    def setUp(self) -> None:
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.main = os.path.realpath(tmp.name)
        git(self.main, "init", "-q", "-b", "main")
        git(self.main, "-c", "user.email=t@t", "-c", "user.name=t", "commit", "-q", "--allow-empty", "-m", "base")
        self.tree = os.path.join(self.main, ".claude", "worktrees", "mine")
        git(self.main, "worktree", "add", "-q", "-b", "agent/claude/mine", self.tree)
        self.common = os.path.join(self.main, ".git")

    def write_list(self, places: list[dict], written: str = "2026-12-06T14:00:00") -> None:
        data = {"version": WARN.VERSION, "written": written, "places": places, "notes": []}
        Path(self.common, WARN.CACHE).write_text(json.dumps(data), encoding="utf-8")

    def edit(
        self, rel: str, session: str = "s1", agent_id: str = "", env: dict[str, str] | None = None
    ) -> subprocess.CompletedProcess[str]:
        payload = {
            "tool_name": "Edit",
            "tool_input": {"file_path": os.path.join(self.tree, rel)},
            "cwd": self.tree,
            "session_id": session,
        }
        if agent_id:
            payload["agent_id"] = agent_id
        return subprocess.run(
            [sys.executable, str(EDIT_GUARD)],
            input=json.dumps(payload),
            capture_output=True,
            text=True,
            env=dict(os.environ, PATH=GIT_ONLY_PATH, **(env or {})),
        )

    OTHER_PR = {"branch": "agent/claude/other", "pr": 7, "what": "Other work", "worktree": None, "files": ["a.py"]}


class ClaimWarns(Repo):
    def setUp(self) -> None:
        super().setUp()
        self.holds = os.path.join(self.main, "holds")
        os.makedirs(os.path.join(self.holds, "claims"))

    def claim(self, pid: int, what: str = "factory/check.sh", **more: str) -> None:
        since = time.strftime("%Y-%m-%dT%H:%M:%S")
        record = dict(what=what, session="hart-99", pid=pid, started="", since=since, **more)
        name = what.replace("/", "%") + ".json"
        Path(self.holds, "claims", name).write_text(json.dumps(record), encoding="utf-8")

    def live(self) -> int:
        p = subprocess.Popen(["sleep", "60"])
        self.addCleanup(p.wait)
        self.addCleanup(p.kill)
        return p.pid

    def edit_as(self, pid: str) -> subprocess.CompletedProcess[str]:
        return self.edit("factory/check.sh", env={"HART_HOLDS_DIR": self.holds, "CLAUDE_PID": pid})

    def test_an_edit_of_a_file_another_session_claimed_names_it_once_and_passes(self) -> None:
        self.claim(self.live())
        done = self.edit_as("1")
        self.assertEqual(0, done.returncode, done.stderr)
        text = json.loads(done.stdout)["hookSpecificOutput"]["additionalContext"]
        self.assertIn("Claimed (ML-L2): factory/check.sh by hart-99 (process", text)
        self.assertNotIn("permissionDecision", done.stdout)
        self.assertEqual("", self.edit_as("1").stdout)

    def test_the_claiming_session_and_a_dead_claim_get_no_warning(self) -> None:
        pid = self.live()
        self.claim(pid)
        self.assertEqual("", self.edit_as(str(pid)).stdout)
        dead = subprocess.Popen(["true"])
        dead.wait()
        self.claim(dead.pid)
        self.assertEqual("", self.edit("factory/check.sh", session="s2", env={"HART_HOLDS_DIR": self.holds}).stdout)

    def test_a_claim_on_any_file_names_its_holder(self) -> None:
        self.claim(self.live(), ".claude/hooks/subagent_guard.py", worktree=self.tree)
        env = {"HART_HOLDS_DIR": self.holds, "CLAUDE_PID": "1"}
        done = self.edit(".claude/hooks/subagent_guard.py", env=env)
        self.assertEqual(0, done.returncode, done.stderr)
        self.assertIn("Claimed (ML-L2): .claude/hooks/subagent_guard.py by hart-99 (process", done.stdout)
        self.assertNotIn("permissionDecision", done.stdout)

    def test_a_claim_whose_checkout_is_gone_or_that_expired_is_not_named(self) -> None:
        self.claim(self.live(), "a.py", worktree=os.path.join(self.main, "gone"))
        self.claim(self.live(), "b.py", until="2026-01-01T00:00:00+00:00")
        env = {"HART_HOLDS_DIR": self.holds, "CLAUDE_PID": "1"}
        self.assertNotIn("Claimed", self.edit("a.py", env=env).stdout)
        self.assertNotIn("Claimed", self.edit("b.py", env=env).stdout)


class Warns(Repo):
    def test_an_edit_of_a_file_another_pr_changes_warns_and_passes(self) -> None:
        self.write_list([self.OTHER_PR])
        done = self.edit("a.py")
        self.assertEqual(0, done.returncode, done.stderr)
        out = json.loads(done.stdout)
        text = out["hookSpecificOutput"]["additionalContext"]
        self.assertEqual("PreToolUse", out["hookSpecificOutput"]["hookEventName"])
        self.assertIn("a.py is also changed by PR #7 (agent/claude/other): Other work", text)
        self.assertIn("R54", text)
        self.assertEqual(text, out["systemMessage"])
        self.assertNotIn("permissionDecision", out["hookSpecificOutput"])

    def test_a_live_worktree_is_named_by_branch_and_topic(self) -> None:
        other = {"branch": "agent/claude/x", "pr": None, "what": "x", "worktree": "/elsewhere/x", "files": ["a.py"]}
        self.write_list([other])
        self.assertIn("worktree agent/claude/x (topic x)", self.edit("a.py").stdout)

    def test_once_per_file_per_session_and_per_subagent(self) -> None:
        self.write_list([self.OTHER_PR])
        self.assertIn("PR #7", self.edit("a.py").stdout)
        self.assertEqual("", self.edit("a.py").stdout)
        self.assertIn("PR #7", self.edit("a.py", session="s2").stdout)
        self.assertIn("PR #7", self.edit("a.py", agent_id="sub1").stdout)

    def test_the_agents_own_worktree_and_branch_are_left_out(self) -> None:
        own_tree = {**self.OTHER_PR, "pr": None, "branch": "other-name", "worktree": self.tree}
        own_pr = {**self.OTHER_PR, "branch": "agent/claude/mine"}
        self.write_list([own_tree, own_pr])
        done = self.edit("a.py")
        self.assertEqual((0, ""), (done.returncode, done.stdout))

    def test_the_agents_own_pr_is_left_out_while_a_rebase_detaches_head(self) -> None:
        git(self.tree, "checkout", "-q", "--detach")
        own_git = os.path.join(self.common, "worktrees", "mine")
        Path(own_git, "rebase-merge").mkdir()
        Path(own_git, "rebase-merge", "head-name").write_text("refs/heads/agent/claude/mine\n", encoding="utf-8")
        self.write_list([{**self.OTHER_PR, "branch": "agent/claude/mine"}])
        self.assertEqual("agent/claude/mine", WARN.branch_of(own_git))
        done = self.edit("a.py")
        self.assertEqual((0, ""), (done.returncode, done.stdout), done.stderr)

    def test_a_file_nobody_else_changes_is_quiet(self) -> None:
        self.write_list([self.OTHER_PR])
        self.assertEqual("", self.edit("b.py").stdout)


class NeverBlocks(Repo):
    def test_no_list_a_broken_one_or_another_version_is_quiet(self) -> None:
        for text in (None, "not json", json.dumps({"version": 99, "places": []}), json.dumps({"version": 1})):
            with self.subTest(text=text):
                path = Path(self.common, WARN.CACHE)
                path.unlink(missing_ok=True)
                if text is not None:
                    path.write_text(text, encoding="utf-8")
                done = self.edit("a.py")
                self.assertEqual((0, ""), (done.returncode, done.stdout), done.stderr)

    def test_a_failing_check_says_so_and_the_edit_goes_on(self) -> None:
        guard = load(EDIT_GUARD, "edit_guard_inflight_test")
        payload = {"tool_input": {"file_path": os.path.join(self.tree, "a.py")}, "cwd": self.tree}
        out = io.StringIO()
        with mock.patch.object(guard.inflight_warn, "warning", side_effect=OSError("disk")), redirect_stdout(out):
            guard.warn(payload)
        self.assertIn("In-flight check not run on this edit", json.loads(out.getvalue())["systemMessage"])

    def test_a_blocked_edit_is_still_blocked(self) -> None:
        self.write_list([{**self.OTHER_PR, "files": ["external/lcos-bridge/lcos/x.py"]}])
        done = self.edit("external/lcos-bridge/lcos/x.py")
        self.assertEqual(2, done.returncode)
        self.assertEqual("", done.stdout)


class Refresh(Repo):
    def setUp(self) -> None:
        super().setUp()
        script = Path(self.tree, WARN.SCRIPT)
        script.parent.mkdir(parents=True)
        script.write_text("", encoding="utf-8")

    def started(self, data: dict | None, now: float) -> bool:
        with mock.patch.object(WARN.subprocess, "Popen") as popen:
            got = WARN.refresh_if_old(self.tree, self.common, data, now=now)
        self.assertEqual(got, popen.called)
        if got:
            self.assertEqual(["refresh", "--quiet"], popen.call_args.args[0][2:])
        return got

    def test_a_missing_or_old_list_starts_one_refresh_then_waits(self) -> None:
        now = time.time()
        self.assertTrue(self.started(None, now))
        self.assertFalse(self.started(None, now + 60))
        self.assertTrue(self.started(None, now + WARN.REFRESH_AFTER + 1))

    def test_a_new_list_starts_none(self) -> None:
        self.write_list([])
        self.assertFalse(self.started({"places": []}, time.time()))

    def test_a_refresh_that_cannot_start_keeps_the_warning_and_leaves_no_stamp(self) -> None:
        self.write_list([self.OTHER_PR])
        old = time.time() - WARN.REFRESH_AFTER - 60
        os.utime(Path(self.common, WARN.CACHE), (old, old))
        payload = {"session_id": "s1"}
        with mock.patch.object(WARN.subprocess, "Popen", side_effect=OSError("no python")):
            text = WARN.warning(payload, os.path.join(self.tree, "a.py"), self.tree)
        self.assertIn("a.py is also changed by PR #7", text or "")
        self.assertFalse(Path(self.common, WARN.REFRESH_STAMP).exists())

    def test_a_checkout_without_the_script_starts_none(self) -> None:
        os.remove(os.path.join(self.tree, WARN.SCRIPT))
        self.assertFalse(self.started(None, time.time()))

    def test_a_checkout_from_before_the_factory_move_still_refreshes(self) -> None:
        # why: W5 moved inflight.py from tools/agent to factory/agent; an older worktree still has it at tools/agent
        os.remove(os.path.join(self.tree, WARN.SCRIPT))
        old = Path(self.tree, "tools/agent/inflight.py")
        old.parent.mkdir(parents=True)
        old.write_text("", encoding="utf-8")
        with mock.patch.object(WARN.subprocess, "Popen") as popen:
            self.assertTrue(WARN.refresh_if_old(self.tree, self.common, None, now=time.time()))
        self.assertEqual(str(old), popen.call_args.args[0][1])


if __name__ == "__main__":
    unittest.main()
