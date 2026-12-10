"""The Claude Code hooks, and the Cursor hook that reuses them, allow and stop the commands they promise to.

The guards only read command text; they never run it. These tests keep it that way:
the publish cases are checked in this process with the command as plain data, and
every hook started as a process gets a PATH holding only git, so no MQTT client
could be found even if something tried to run one.
"""

from __future__ import annotations

import contextlib
import io
import json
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

from guards_case import GIT_ONLY_PATH, HOOK_PATH, ROOT, load, mock_env, run  # noqa: E402

MAIN_GUARD = ROOT / ".claude/hooks/main_guard.py"
CURSOR_ADAPTER = ROOT / ".claude/hooks/cursor_adapter.py"


# Command text for the publish rule. Never executed: a reserved .invalid host and a TEST topic.
PUBLISH_CMD = " ".join(["mosquitto_pub", "-h", "example.invalid", "-t", "track/cmd/TEST", "-m", "NONE"])
OTHER_PUBLISH_CMD = " ".join(["mosquitto_pub", "-h", "example.invalid", "-t", "lab/test", "-m", "NONE"])


def in_process(command: str, cwd: str) -> tuple[int, str]:
    """Run the main guard in this process on `command` as data; returns (exit code, stdout)."""
    guard = load(MAIN_GUARD, "hart_main_guard_test")
    out = io.StringIO()
    saved = sys.stdin
    sys.stdin = io.StringIO(json.dumps({"tool_input": {"command": command}, "cwd": cwd}))
    try:
        with (
            mock_env(CLAUDE_PROJECT_DIR=cwd),
            contextlib.redirect_stdout(out),
            contextlib.redirect_stderr(io.StringIO()),
        ):
            code = guard.main()
    finally:
        sys.stdin = saved
    return code, out.getvalue()


def git_repo(test: unittest.TestCase) -> str:
    tmp = tempfile.TemporaryDirectory()
    test.addCleanup(tmp.cleanup)
    repo = os.path.realpath(tmp.name)
    subprocess.run(["git", "init", "-q", "-b", "main", repo], check=True)
    return repo


class MainGuard(unittest.TestCase):
    def setUp(self) -> None:
        self.repo = git_repo(self)

    def branch(self, name: str) -> None:
        subprocess.run(["git", "-C", self.repo, "checkout", "-q", "-b", name], check=True)

    def code(self, command: str) -> int:
        return run(MAIN_GUARD, command, self.repo).returncode

    def test_push_to_main_is_blocked(self) -> None:
        self.assertEqual(self.code("git push origin main"), 2)
        self.assertEqual(self.code("git push origin HEAD:main"), 2)
        self.assertEqual(self.code("git push -u origin HEAD"), 2)
        self.assertEqual(self.code("git status && git push"), 2)

    def test_force_push_is_blocked_on_any_branch(self) -> None:
        self.branch("agent/claude/x")
        self.assertEqual(self.code("git push --force origin HEAD"), 2)
        self.assertEqual(self.code("git push --force-with-lease"), 2)
        self.assertEqual(self.code("git push -fu origin HEAD"), 2)
        self.assertEqual(self.code("git push origin +HEAD"), 2)

    def test_agent_branch_push_passes(self) -> None:
        self.branch("agent/claude/x")
        self.assertEqual(self.code("git push -u origin HEAD"), 0)
        self.assertEqual(self.code("git push origin agent/claude/x"), 0)

    def test_commit_on_main_is_blocked(self) -> None:
        self.assertEqual(self.code("git commit -m x"), 2)
        self.assertEqual(self.code("git add -A && git commit -q -m x"), 2)

    def test_commit_on_agent_branch_passes(self) -> None:
        self.branch("agent/claude/x")
        self.assertEqual(self.code("git commit -m x"), 0)

    def test_branching_first_in_one_command_passes(self) -> None:
        self.assertEqual(self.code("git checkout -b agent/claude/x && git commit -m x"), 0)
        self.assertEqual(self.code("git checkout -q -b agent/claude/x && git push -u origin HEAD"), 0)
        self.assertEqual(self.code("git switch -c agent/claude/x && git push -u origin HEAD"), 0)

    def test_admin_merge_is_blocked(self) -> None:
        self.assertEqual(self.code("gh pr merge 3 --merge --admin"), 2)

    def test_searching_for_a_push_passes(self) -> None:
        self.assertEqual(self.code("grep -rn 'git push origin main' wiki"), 0)

    def test_other_repo_keeps_its_own_rules(self) -> None:
        with tempfile.TemporaryDirectory() as other:
            subprocess.run(["git", "init", "-q", "-b", "main", other], check=True)
            self.assertEqual(self.code(f"git -C {other} push origin main"), 0)
            self.assertEqual(self.code(f"cd {other} && git push origin main"), 0)
            self.assertEqual(self.code(f"git -C {other} commit -m x"), 0)

    def test_linked_worktree_counts_as_the_project(self) -> None:
        """A session started in the main checkout keeps the push and commit rules in a linked worktree."""
        git = ["git", "-C", self.repo, "-c", "user.name=t", "-c", "user.email=t@example.invalid"]
        subprocess.run([*git, "commit", "-q", "--allow-empty", "-m", "x"], check=True)
        tree = os.path.join(self.repo, ".claude", "worktrees", "x")
        subprocess.run([*git, "worktree", "add", "-q", "-b", "agent/claude/x", tree], check=True)

        def code(command: str, cwd: str) -> int:
            env = dict(os.environ, CLAUDE_PROJECT_DIR=self.repo, PATH=GIT_ONLY_PATH)
            payload = json.dumps({"tool_input": {"command": command}, "cwd": cwd})
            return subprocess.run(
                [sys.executable, str(MAIN_GUARD)], input=payload, capture_output=True, text=True, env=env
            ).returncode

        self.assertEqual(code("git push origin HEAD:main", tree), 2)
        os.makedirs(os.path.join(tree, "sub"))
        self.assertEqual(code("git push origin HEAD:main", os.path.join(tree, "sub")), 2)
        self.assertEqual(code(f"cd {tree} && git push origin HEAD:main", self.repo), 2)
        self.assertEqual(code(f"git -C {tree} push origin HEAD:main", self.repo), 2)
        self.assertEqual(code("git push -u origin HEAD", tree), 0)
        self.assertEqual(code(f"git -C {tree} push origin agent/claude/x", self.repo), 0)
        subprocess.run(["git", "-C", self.repo, "checkout", "-q", "-b", "agent/claude/y"], check=True)
        subprocess.run(["git", "-C", tree, "checkout", "-q", "main"], check=True)
        self.assertEqual(code("git commit -m x", tree), 2)
        self.assertEqual(code("git push", tree), 2)
        with tempfile.TemporaryDirectory() as other:
            subprocess.run(["git", "init", "-q", "-b", "main", other], check=True)
            self.assertEqual(code(f"git -C {other} push origin main", tree), 0)
            self.assertEqual(code(f"cd {other} && git commit -m x", tree), 0)

    def test_publish_asks(self) -> None:
        code, out = in_process(PUBLISH_CMD, self.repo)
        self.assertEqual(code, 0)
        self.assertEqual(json.loads(out)["hookSpecificOutput"]["permissionDecision"], "ask")

    def test_plain_merge_passes_quietly(self) -> None:
        done = run(MAIN_GUARD, "gh pr merge 3 --merge", self.repo)
        self.assertEqual((done.returncode, done.stdout), (0, ""))

    def test_other_publish_passes_quietly(self) -> None:
        self.assertEqual(in_process(OTHER_PUBLISH_CMD, self.repo), (0, ""))


class CursorGuard(unittest.TestCase):
    """Cursor sends {command, cwd, workspace_roots}; the adapter runs main_guard.py and answers {permission, ...}."""

    def setUp(self) -> None:
        self.repo = git_repo(self)
        self.hook = load(CURSOR_ADAPTER, "hart_cursor_adapter_test")

    def permission(self, command: str) -> str:
        data = {
            "command": command,
            "cwd": self.repo,
            "workspace_roots": [self.repo],
            "hook_event_name": "beforeShellExecution",
        }
        with mock_env(CURSOR_PROJECT_DIR=self.repo):
            return self.hook.run("main_guard.py", data)["permission"]

    def test_hooks_json_runs_the_guard(self) -> None:
        hooks = json.loads((ROOT / ".cursor/hooks.json").read_text())
        commands = [h["command"] for h in hooks["hooks"]["beforeShellExecution"]]
        self.assertIn("python3 .claude/hooks/cursor_adapter.py main_guard.py", commands)

    def test_main_rules_deny(self) -> None:
        self.assertEqual(self.permission("git commit -m x"), "deny")
        self.assertEqual(self.permission("git push origin main"), "deny")
        self.assertEqual(self.permission("gh pr merge 3 --admin"), "deny")

    def test_publish_asks(self) -> None:
        self.assertEqual(self.permission(PUBLISH_CMD), "ask")

    def test_ordinary_commands_allow(self) -> None:
        self.assertEqual(self.permission("git status"), "allow")
        self.assertEqual(self.permission("git checkout -b agent/cursor/x && git commit -m x"), "allow")

    def test_reply_is_cursor_json(self) -> None:
        """The hook as Cursor starts it: JSON in, one JSON reply out, exit 0."""
        payload = json.dumps(
            {
                "command": "git commit -m x",
                "cwd": self.repo,
                "workspace_roots": [self.repo],
                "hook_event_name": "beforeShellExecution",
            }
        )
        done = subprocess.run(
            [sys.executable, str(CURSOR_ADAPTER), "main_guard.py"],
            input=payload,
            capture_output=True,
            text=True,
            env=dict(os.environ, CURSOR_PROJECT_DIR=self.repo, PATH=HOOK_PATH),
        )
        self.assertEqual(done.returncode, 0, done.stderr)
        self.assertEqual(json.loads(done.stdout)["permission"], "deny")


class OperatingFlag(unittest.TestCase):
    """While the operating flag is set, what reaches the Pi and Windows waits; the Mac's own work does not."""

    HOSTS = {
        "HART_PI_SSH": "pi",
        "HART_PI_WEB_HOST": "RPi-JMRI.local",
        "HART_MQTT_BROKER": "10.1.2.3",
        "HART_WIN_SSH": "owner@winbox.local",
    }
    FAKE_HOSTS = {
        "HART_PI_SSH": "fakepi.test",
        "HART_PI_WEB_HOST": "fakeweb.test",
        "HART_MQTT_BROKER": "192.0.2.1",
        "HART_WIN_SSH": "user@fakewin.test",
    }

    def op_code(self, command: str, flag: str | None, hosts: dict[str, str] | None = None) -> int:
        """The guard's exit code with the operating flag file holding `flag` (None: no file) and the layout
        hosts named by `hosts` (HOSTS when None)."""
        with tempfile.TemporaryDirectory() as tmp:
            path = os.path.join(tmp, "operating")
            if flag is not None:
                Path(path).write_text(flag, encoding="utf-8")
            guard = load(MAIN_GUARD, "hart_main_guard_operating_test")
            guard.OPERATING_FLAG = path
            guard.main_checkout = lambda target: False
            guard.on_main = lambda target, branched: False
            saved = sys.stdin
            sys.stdin = io.StringIO(json.dumps({"tool_input": {"command": command}, "cwd": str(ROOT)}))
            try:
                with (
                    mock_env(CLAUDE_PROJECT_DIR=str(ROOT), HART_GUARD_OPERATING="", **(hosts or self.HOSTS)),
                    contextlib.redirect_stdout(io.StringIO()),
                    contextlib.redirect_stderr(io.StringIO()),
                ):
                    return guard.main()
            finally:
                sys.stdin = saved

    def test_only_what_reaches_the_layout_hosts_waits(self) -> None:
        owner = "by=owner\nsince=2026-11-18T15:00:00-0500\nreason=ops session\n"
        blocked = (
            "./tools/hosts/sync_hart_package.sh --pi --win",
            "./tools/hosts/sync_hart_package.sh --all",
            "./tools/hosts/sync_hart_package.sh --win",
            "make deploy-layout",
            "make -s deploy-all",
            'make redeploy COMMIT=abc HOSTS="--win"',
            'export HOSTS="--win"; make redeploy COMMIT=abc',
            'make redeploy COMMIT=abc HOSTS="--pi --win"',
            "./tools/hosts/redeploy_commit.sh abc --pi",
            'HOSTS="--pi --win" make redeploy COMMIT=abc',
            'export HOSTS="--pi"; make redeploy COMMIT=abc',
            "HOSTS=--all && make redeploy COMMIT=abc",
            "tools/hosts/pi_quit_panelpro.sh --for-deploy",
            "tools/hosts/pi_start_panelpro.sh",
            "tools/hosts/pi_sts_update.sh",
            "ssh pi 'pkill -f PanelPro'",
            "ssh pi pkill java",
            "ssh -o BatchMode=yes pi 'sudo reboot'",
            "ssh -p 2222 owner@winbox.local taskkill /IM python.exe",
            "bash -c 'tools/hosts/pi_quit_panelpro.sh --for-deploy'",
            'zsh -c "ssh pi pkill -f PanelPro"',
            "env HART_PI_RESTART=0 timeout 60 tools/hosts/pi_quit_panelpro.sh",
            "jmri/layouts/hart/scripts/speedmatch/drop_job.sh /tmp/job.py",
            "python3 jmri/layouts/hart/scripts/speedmatch/speedmatch.py drop /tmp/job.py",
            "python3 -u jmri/layouts/hart/scripts/speedmatch/speedmatch.py pom p.json --send",
            "python3 jmri/layouts/hart/scripts/speedmatch/speedmatch.py pom p.json --se",
            "python3 jmri/layouts/hart/scripts/speedmatch/speedmatch.py pom p.json --s --apply",
            "python3 -W ignore jmri/layouts/hart/scripts/speedmatch/speedmatch.py pom p.json --send",
            "python3 -X dev -W ignore -u jmri/layouts/hart/scripts/speedmatch/speedmatch.py drop /tmp/j.py",
            "python3 -Wignore jmri/layouts/hart/scripts/speedmatch/speedmatch.py drop /tmp/j.py",
            "cd jmri/layouts/hart/scripts/speedmatch && python3 -m speedmatch pom p.json --send",
            'make speedmatch ARGS="pom p.json --apply --consists-broken --send"',
            "make speedmatch ARGS='drop /tmp/job.py'",
        )
        for cmd in blocked:
            self.assertEqual(self.op_code(cmd, owner), 2, cmd)
            self.assertEqual(self.op_code(cmd, None), 0, cmd)  # no flag: allowed
        # the Mac's own work stays open; Windows stays guarded, as it runs the LCOS bridge
        for cmd in (
            "make tables-pull",
            "./tools/hosts/sync_hart_package.sh",
            "make panelpro-test",
            "osascript -e 'tell application \"PanelPro\" to quit'",
            "open -a /Applications/JMRI/PanelPro.app",
            "jmri/layouts/hart/scripts/run_sml_discover.sh",
            "make deploy-site",
            "./factory/check.sh",
            'make redeploy COMMIT=abc HOSTS="--mac"',
            "./tools/hosts/sync_hart_package.sh --stage-only /tmp/x",
            "ssh pi uptime",
            "ssh other-host pkill java",
            "ssh -p 2222 owner@winbox.local hostname",
            "cat tools/hosts/pi_quit_panelpro.sh",
            "tools/hosts/operating.sh off --owner",
            "tools/hosts/operating.sh status",
            "jmri/layouts/hart/scripts/speedmatch/drop_job.sh --fetch /tmp/x.log",
            "jmri/layouts/hart/scripts/speedmatch/drop_job.sh --kill",
            "python3 jmri/layouts/hart/scripts/speedmatch/speedmatch.py pom p.json --out /tmp/d.py",
            "python3 jmri/layouts/hart/scripts/speedmatch/speedmatch.py drop --kill",
            "python3 -W ignore jmri/layouts/hart/scripts/speedmatch/speedmatch.py pom p.json --out /tmp/d.py",
            "python3 -c 'print(1)'",
            'make speedmatch ARGS="job steps --loco x --out /tmp/j.py"',
            "make speedmatch",
        ):
            self.assertEqual(self.op_code(cmd, owner), 0, cmd)
        # a speed-matching run's own flag lets the run's next job through, never a host deploy
        speed = "by=speedmatch\nsince=2026-11-18T15:00:00-0500\nreason=job\n"
        self.assertEqual(self.op_code("jmri/layouts/hart/scripts/speedmatch/drop_job.sh /tmp/job.py", speed), 0)
        self.assertEqual(self.op_code("make deploy-layout", speed), 2)

    def test_ssh_behind_substitutions_pipes_and_wrappers_waits(self) -> None:
        owner = "by=owner\nsince=2026-11-18T15:00:00-0500\nreason=ops session\n"
        blocked = (
            "ssh fakepi.test reboot",
            "echo $(ssh fakepi.test reboot)",
            "echo `ssh fakepi.test reboot`",
            "echo $(echo $(ssh fakepi.test reboot))",
            "echo `echo \\`ssh fakepi.test reboot\\``",
            'echo "$(ssh fakepi.test reboot)"',
            "a=$(ssh fakepi.test reboot)",
            "echo fakepi.test | xargs -I{} ssh {} reboot",
            "echo fakepi.test | xargs -n1 -P2 -I {} ssh {} reboot",
            "echo reboot | xargs ssh fakepi.test",
            "bash -c 'ssh fakepi.test reboot'",
            'sh -c "ssh fakepi.test reboot"',
            "zsh -lc 'ssh fakepi.test reboot'",
            "env A=1 ssh fakepi.test reboot",
            "nohup ssh fakepi.test reboot",
            "time ssh fakepi.test reboot",
            "timeout -s KILL 10 ssh fakepi.test reboot",
            "sudo -u x ssh fakepi.test reboot",
            "nice -n 5 ssh fakepi.test reboot",
            "exec ssh fakepi.test reboot",
            "command ssh fakepi.test reboot",
            "watch -n 2 'ssh fakepi.test reboot'",
            "if ssh fakepi.test reboot; then :; fi",
            "while true; do ssh fakepi.test reboot; done",
            "until ssh fakepi.test reboot; do :; done",
            "for h in fakepi.test; do ssh $h reboot; done",
            "ls; ssh fakepi.test reboot",
            "true && ssh fakepi.test reboot",
            "false || ssh fakepi.test reboot",
            "ls | ssh fakepi.test reboot",
            "(ssh fakepi.test reboot)",
            "{ ssh fakepi.test reboot; }",
            "find . -exec ssh {} reboot \\;",
            "ssh user@fakewin.test taskkill /IM java.exe",
            "ssh $HART_PI_SSH reboot",
            "H=fakepi.test; ssh $H reboot",
            "cat <<EOF | ssh fakepi.test\nreboot\nEOF",
            "ssh fakepi.test bash -s <<EOF\nreboot\nEOF",
            "bash <<EOF\nssh fakepi.test reboot\nEOF",
            "2>/dev/null ssh fakepi.test reboot",
            "2>&1 ssh fakepi.test reboot",
            "setsid ssh fakepi.test reboot",
            "flock /tmp/l ssh fakepi.test reboot",
            "$(echo ssh) fakepi.test reboot",
            # lines the parser cannot split block when they name a layout host
            "echo $(ssh fakepi.test reboot",
            "ssh fakepi.test 'reboot",
            "echo `ssh fakepi.test reboot",
        )
        for cmd in blocked:
            with self.subTest(cmd=cmd):
                self.assertEqual(self.op_code(cmd, owner, self.FAKE_HOSTS), 2)
                self.assertEqual(self.op_code(cmd, None, self.FAKE_HOSTS), 0)
        for cmd in (
            "echo ssh",
            "echo ssh fakepi.test reboot",
            "grep fakepi.test file",
            "grep -rn 'ssh fakepi.test reboot' .",
            "ssh other.test reboot",
            "echo $(ssh other.test reboot)",
            "bash -c 'ssh other.test reboot'",
            "ssh fakepi.test uptime",
            "echo $(ssh fakepi.test uptime)",
            "ssh fakepi.test cat ~/x.sh",
            "echo 'unbalanced",
            "$(git rev-parse --show-toplevel)/factory/check.sh",
            "2>/dev/null ssh other.test reboot",
            "git commit -m \"$(cat <<'EOF'\nit's done on fakepi.test\nEOF\n)\"",
        ):
            with self.subTest(cmd=cmd):
                self.assertEqual(self.op_code(cmd, owner, self.FAKE_HOSTS), 0)

    def test_the_env_files_are_read_once_per_call(self) -> None:
        guard = load(MAIN_GUARD, "hart_main_guard_env_once")
        reads = []
        real = guard.layout_env
        guard.layout_env = lambda: reads.append(1) or real()
        guard.main_checkout = lambda target: False
        guard.on_main = lambda target, branched: False
        command = "ls; echo $(date); bash -c 'ls; pwd' && ssh other.test uptime"
        saved = sys.stdin
        sys.stdin = io.StringIO(json.dumps({"tool_input": {"command": command}, "cwd": str(ROOT)}))
        try:
            with (
                mock_env(CLAUDE_PROJECT_DIR=str(ROOT), HART_GUARD_OPERATING="1", **self.FAKE_HOSTS),
                contextlib.redirect_stderr(io.StringIO()),
            ):
                self.assertEqual(guard.main(), 0)
        finally:
            sys.stdin = saved
        self.assertEqual(len(reads), 1)

    def test_the_flag_can_be_forced(self) -> None:
        guard = load(MAIN_GUARD, "hart_main_guard_operating_force")
        guard.OPERATING_FLAG = "/nonexistent/flag"
        with mock_env(HART_GUARD_OPERATING="1"):
            self.assertIsNotNone(guard.operating())
        with mock_env(HART_GUARD_OPERATING="0"):
            self.assertIsNone(guard.operating())
        with mock_env(HART_GUARD_OPERATING=""):
            self.assertIsNone(guard.operating())


if __name__ == "__main__":
    unittest.main()
