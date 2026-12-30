"""The subagent guard allows and stops the commands it promises to (wiki/projects/code-sweep.md)."""

from __future__ import annotations

import json
import subprocess
import tempfile
import unittest
from pathlib import Path

from guards_case import GIT_ONLY_PATH, ROOT, call, load, mock_env, run
import hartlib.root

hartlib.root.use(".claude/hooks")
import subagent_git  # noqa: E402

SUBAGENT_GUARD = ROOT / ".claude/hooks/subagent_guard.py"
GUARD = load(SUBAGENT_GUARD, "hart_subagent_guard_inproc")


def problem(command: str, agent: str = "process-engineer") -> str:
    # why: the in-process verdict sees the PATH and CLAUDE_PROJECT_DIR that run() gives a started hook
    with mock_env(CLAUDE_PROJECT_DIR=str(ROOT), PATH=GIT_ONLY_PATH):
        return GUARD.problem(command, str(ROOT), agent)


def start(command: str, agent: str = "process-engineer") -> int:
    return run(SUBAGENT_GUARD, command, str(ROOT), agent).returncode


class SubagentGuard(unittest.TestCase):
    def test_the_makefile_does_not_expand_ready_values(self) -> None:
        out = subprocess.run(
            ["make", "-n", "ready", "FILES=x", "MSG=$(shell echo EXPANDED >&2)"],
            cwd=ROOT,
            capture_output=True,
            text=True,
            timeout=60,
        )
        self.assertNotIn("EXPANDED", out.stderr)
        self.assertIn("--msg '$(shell echo EXPANDED >&2)'", out.stdout)

    def test_deploys_are_blocked_through_make(self) -> None:
        self.assertEqual(run(SUBAGENT_GUARD, "make deploy-site", str(ROOT)).returncode, 2)
        self.assertEqual(run(SUBAGENT_GUARD, "make check", str(ROOT)).returncode, 0)

    def test_make_land_is_blocked(self) -> None:  # it merges a PR
        self.assertEqual(start("make land PR=12"), 2)
        for command in ("make land PR=12", "make land PR=12 SQUASH=1", "make -s land PR=12"):
            with self.subTest(command=command):
                self.assertNotEqual(problem(command), "")
        self.assertEqual(problem("grep -n land Makefile"), "")
        self.assertEqual(start("grep -n land Makefile"), 0)
        for command in (
            "make highball PR=12",
            "make highball-wait PR=12",
            "python3 factory/ship.py highball 12",
            "make takeover PROJECT=x",
            "python3 factory/agent/lanes.py takeover x",
            "python3 factory/agent/takeover_resync.py . wiki/projects/p.md --name n --at x",
        ):
            with self.subTest(command=command):
                self.assertEqual(start(command), 2)
        for command in ("make ready TITLE=x BODY_FILE=b.md", "make wt TOPIC=x", "python3 factory/ship.py wt land-x"):
            with self.subTest(command=command):
                self.assertEqual(start(command), 0)

    def test_clear_commands_are_blocked_since_a_subagent_shell_has_its_parent_pid(self) -> None:
        for command in (
            "make clear-self HANDOVER=h.md TASKS=closed",
            "make clear-ready HANDOVER=h.md",
            "make clear-session PID=1",
            "python3 factory/agent/clear_self.py start h.md",
            "hart-python factory/agent/clear_session.py ready h.md",
        ):
            with self.subTest(command=command):
                self.assertEqual(start(command), 2)
        self.assertEqual(start("grep -n clear factory/agent/clear_self.py"), 0)
        self.assertEqual(start("make check"), 0)

    def test_ship_py_land_run_directly_is_blocked(self) -> None:  # make land's script, called without make
        self.assertEqual(start("grep -n merge factory/ship.py"), 0)
        self.assertEqual(start("python3 factory/ship.py land --pr 12"), 2)
        for command in (
            "python3 factory/ship.py land --pr 12",
            "python3 factory/ship.py land-wait --pr 12",
            "factory/ship.py land --pr 12",
            "./factory/ship.py land --pr 12",
            "python3 -u factory/ship.py land --pr 12",
            "bash tools/hosts/pi_quit_panelpro.sh",
            "env python3 factory/ship.py land --pr 12",
            "cd factory && python3 ship.py land --pr 12",
        ):
            with self.subTest(command=command):
                self.assertNotEqual(problem(command), "")
        for command in (
            "grep -n land factory/ship.py",
            "python3 -m unittest factory/audit/tests/test_ship_land.py",
            "python3 -m mypy factory/ship.py",
            "ruff check factory/ship.py",
            "python3 -m py_compile factory/ship.py",
            "python3 -m ruff check factory/ship.py",
            "python3 -c 'import ast' factory/ship.py",
            "python3 factory/audit/check_x.py factory/ship.py land",
        ):
            with self.subTest(command=command):
                self.assertEqual(problem(command), "")

    def test_pulls_from_the_pi_are_blocked(self) -> None:
        self.assertEqual(start("grep -n roster-pull Makefile"), 0)
        self.assertEqual(start("make ops-pull"), 2)
        for command in (
            "make ops-pull",
            "make roster-pull",
            "ops/hart-ops/bin/pull_ops.sh",
            "./ops/hart-ops/bin/pull_roster.sh",
            "bash ops/hart-ops/bin/pull_roster.sh",
            "timeout 60 ops/hart-ops/bin/pull_roster.sh",
        ):
            with self.subTest(command=command):
                self.assertNotEqual(problem(command), "")
        for command in ("grep -n roster-pull Makefile", "sed -n 1,20p ops/hart-ops/bin/pull_roster.sh"):
            with self.subTest(command=command):
                self.assertEqual(problem(command), "")

    def test_ssh_that_only_reads_is_allowed(self) -> None:
        self.assertEqual(start("timeout 10 ssh pi uptime"), 0)
        for command in (
            "ssh pi tail -n 50 ~/JMRI_UserFiles/messages.log",
            "ssh -p 2222 user@example.invalid cat C:/x/deploy_stamp.txt",
            'ssh pi "pgrep -fl PanelPro; sha256sum ~/JMRI_UserFiles/tables.xml"',
            "ssh -o ConnectTimeout=5 pi systemctl status mosquitto | head",
            "ssh pi git -C ~/sts log -1 --oneline",
            "ssh pi git -C ~/sts log -p -1",
            "grep -rn sshd docs",
            "ssh pi cat ~/hart/pi_quit_panelpro.sh",
            "ssh -p 2222 -o ConnectTimeout=5 win type C:/JMRI_UserFiles/cats/deploy_stamp.txt",
            "timeout 10 ssh pi uptime",
            "make check && git log -1",
            "git log --oneline -3 # recent",
            "ssh pi cat x 2>&1 | head",
            "ssh pi tail -n 5 x 2>/dev/null",
            "tools/hosts/deploy_status.sh --pi --win",
            "python3 -m unittest factory.audit.tests.test_guards",
            "timeout 30 grep -rn deploy docs",
            "timeout 30 grep -rn 'git push' .",
            "time grep -r sync_hart_package.sh .",
            "env FOO=1 grep -rn ssh .",
            "if grep -q 'make deploy' f; then echo y; fi",
            "timeout 60 grep -e if -e then -e else -e elif -e do -e while -e until src",
            'make deploy-status HOSTS="--pi --win"',
            "gh pr view 5",
            "gh api repos/o/r/pulls",
            "git branch --list",
            "uv run pytest -q",
            "ssh pi journalctl -u mosquitto -n 50",
        ):
            with self.subTest(command=command):
                self.assertEqual(problem(command), "")

    def test_a_read_only_agent_runs_no_ssh_on_the_pi_and_reads_the_windows_box(self) -> None:
        hosts = {
            "HART_PI_SSH": "me@fakepi.test",
            "HART_WIN_SSH": "me@fakewin.test",
            "HART_PI_WEB_HOST": "fakeweb.test",
            "HART_MQTT_BROKER": "192.0.2.1",
        }
        reads = (
            "ssh fakepi.test uptime",
            "ssh -o ConnectTimeout=5 me@FAKEPI.test tail -n 50 x.log | head",
            "ssh me@192.0.2.1 cat x",
            'ssh "$HART_PI_SSH" uptime',
            "H=fakepi.test; ssh $H uptime",
            "bash -c 'ssh fakepi.test uptime'",
        )
        with mock_env(**hosts):
            for command in reads:
                for agent in ("panel-tracer", "advisor", ""):
                    with self.subTest(command=command, agent=agent):
                        self.assertIn("[ssh-not-read-only] A read-only agent", problem(command, agent))
                with self.subTest(command=command, agent="process-engineer"):
                    self.assertEqual(problem(command), "")
            in_python = "python3 -c \"import subprocess; subprocess.run(['ssh', 'fakepi.test', 'uptime'])\""
            self.assertTrue(problem(in_python, "panel-tracer").startswith("[host-program]"))
            for command in ("ssh me@fakewin.test type C:/x.txt", 'ssh "$HART_WIN_SSH" type C:/x.txt'):
                with self.subTest(command=command):
                    self.assertEqual(problem(command, "panel-tracer"), "")
            done = run(SUBAGENT_GUARD, reads[0], str(ROOT), "panel-tracer")
        self.assertEqual(done.returncode, 2)
        self.assertIn("name the exact command in your report for the owner to run", done.stderr)

    def test_ssh_that_writes_or_opens_a_shell_is_blocked(self) -> None:
        self.assertEqual(start("ssh pi rm -f /tmp/x"), 2)
        # why: the quoted remote command must still reach the guard through the real hook entry point
        self.assertEqual(start("ssh pi 'cat a > /tmp/jmri_cmd.py'"), 2)
        for command in (
            "ssh pi",
            "ssh pi rm -f /tmp/x",
            "ssh pi 'cat a > /tmp/jmri_cmd.py'",
            "ssh pi 'ls; touch x'",
            "ssh pi find /tmp -delete",
            "ssh pi sed -i s/a/b/ f",
            "ssh pi systemctl restart mosquitto",
            "ssh -L 8080:localhost:80 pi cat x",
            "ssh pi 'echo $(reboot)'",
            "ssh pi 'cat x | tee y'",
            "bash -c 'ssh pi rm x'",
            "ls && ssh pi reboot",
            "ssh pi 'unbalanced",
            "scp a pi:b",
            # found in review: comments, ssh options, writing programs and shell wrappers
            "echo a#; gh pr merge 5",
            "ssh pi 'cat x#; rm -rf y'",
            "ssh -o ProxyCommand='rm x' pi cat y",
            "ssh -o LocalForward=8080:localhost:80 pi cat x",
            "ssh -F cfg pi cat x",
            "ssh pi sed -n 'w /tmp/jmri_cmd.py' f",
            "ssh pi sed s/x/y/e f",
            "ssh pi git -C ~/sts/sts-docker branch -D active",
            "ssh pi git log --output=/tmp/jmri_cmd.py",
            "ssh pi uniq a /tmp/jmri_cmd.py",
            "ssh pi sort -uo /tmp/x a",
            "ssh -p 2222 win 'echo (Remove-Item C:/x)'",
            "ssh -p 2222 win 'echo $env:PATH'",
            "bash -lc 'gh pr merge 5'",
            "FOO='a b' gh pr merge 5",
            "python3 'tools/my dir/serial_to_mqtt.py'",
            # second review: env, wrappers, option values, cmd quoting, crashes, paths
            'ssh pi "GIT_CONFIG_COUNT=1 GIT_CONFIG_KEY_0=core.fsmonitor GIT_CONFIG_VALUE_0=reboot git status"',
            "ssh pi \"GIT_PAGER='rm x' git -p log\"",
            "timeout 10 ssh pi rm -rf x",
            "sudo ssh pi reboot",
            "{ ssh pi rm x; }",
            "(ssh pi rm x)",
            "env A=1 ssh pi rm x",
            "ssh pi git --namespace log push",
            "ssh pi systemctl -p status restart mosquitto",
            "ssh pi git -C x -C log reset",
            "ssh win \"type 'a & del y'\"",
            "ssh -o '' pi cat x",
            "ssh pi /tmp/x/cat y",
            "timeout 5 gh pr merge 5",
            "sudo make deploy-layout",
            "./tools/hosts/sync_hart_package.sh --pi --win",
            "./tools/hosts/deploy/ship_pi.sh /tmp/stage/pi",
            "bash tools/hosts/deploy/ship_win.sh /tmp/stage/win",
            "run_serial_mqtt.cmd verbose",
            # third review: wrapper option values, conditions, interpreters, host scripts, follow
            "sudo -u pi gh pr merge 5",
            "timeout -s KILL 10 gh pr merge 5",
            "env -u X gh pr merge 5",
            "sudo -u pi ssh pi rm x",
            "if gh pr merge 5; then :; fi",
            "while ssh pi rm x; do :; done",
            "watch -n 2 'gh pr merge 5'",
            "xargs -I {} gh pr merge 5",
            "make redeploy COMMIT=abc HOSTS=--pi",
            "./tools/hosts/redeploy_commit.sh abc --pi",
            "tools/hosts/pi_quit_panelpro.sh --for-deploy",
            "tools/hosts/pi_sts_update.sh",
            "make ops-pull",
            "make sts-pull",
            "bash -x tools/hosts/sync_hart_package.sh --pi",
            "python3 -u serial_to_mqtt.py",
            "python3.11 serial_to_mqtt.py",
            "uv run tools/x/serial_to_mqtt.py",
            "dash -c 'gh pr merge 5'",
            "ssh pi tail -f /var/log/syslog",
            "ssh pi docker logs --follow web",
            "ssh pi git status",
            # fourth review: substitution, grouping, launchers, inline code, gh, find -exec, follow flags
            "(gh pr merge 5)",
            "echo $(gh pr merge 5)",
            "a=$(gh pr merge 5)",
            "echo `gh pr merge 5`",
            "uv run gh pr merge 5",
            "uv run make deploy-layout",
            "gh pr merge 5 --merge",
            "gh api -X DELETE repos/o/r/git/refs/heads/x",
            "find . -maxdepth 0 -exec gh pr merge 5 \\;",
            "ssh pi journalctl -xef",
            "ssh pi tail -n5 -qf x",
            "ssh pi docker logs --tail 5 -tf web",
            'ssh pi "head x >/dev/null_evil"',
        ):
            with self.subTest(command=command):
                self.assertNotEqual(problem(command), "")

    def test_gh_run_reads_and_writes_pass(self) -> None:
        guard = load(SUBAGENT_GUARD, "hart_subagent_guard_gh_run")
        for command in (
            "gh run list --limit 5",
            "gh run view 123 --log-failed",
            "gh run watch 123",
            "gh -R o/r run view 5",
        ):
            with self.subTest(command=command):
                self.assertEqual(guard.problem(command), "")
        # why: guard cut (owner 12-20): a rerun, cancel or workflow run publishes nothing; merge and approve stay blocked
        for command in ("gh run rerun 123", "gh run cancel 123", "gh workflow run check.yml"):
            with self.subTest(command=command):
                self.assertEqual(guard.problem(command), "")

    def test_git_fetch_passes(self) -> None:
        guard = load(SUBAGENT_GUARD, "hart_subagent_guard_fetch")
        for command in ("git fetch origin", "git fetch origin main && git log origin/main -1", "git fetch --prune"):
            with self.subTest(command=command):
                self.assertEqual(guard.problem(command), "")

    def test_quoted_dollars_and_unguarded_commands_stay_allowed(self) -> None:
        self.assertEqual(start("echo $HOME"), 0)
        for command in (
            "git log --grep='$F'",
            "grep -n '$HOME' x",
            'grep "$HOME" x',
            'grep -n "foo\\$" x',
            "echo $HOME",
            "cd $HOME && git log",
            "git log --format='%H $x'",
            "$HOME/bin/python3 x.py",
            "$(git rev-parse --show-toplevel)/factory/check.sh",
            "make ready FILES=x MSG='fix: costs $5'",
            "rg -n 'git \\$X' tools",
            "sed -n '1,$p' f",
        ):
            with self.subTest(command=command):
                self.assertEqual(problem(command), "")

    def test_the_guard_cut_lets_worktree_habits_through(self) -> None:
        for command in (
            "git add a.py b.py",
            "git stash",
            "git restore a.py",
            "git checkout -b agent/claude/x",
            "P=/usr/bin/python3; $P -m unittest x",
            "for f in $(ls); do python3 $f; done",
            "make ready ETA=+30m ONEOFF=1 TITLE=t BODY_FILE=/tmp/b.md",
            "GIT_PAGER=cat git log",
            "gh pr edit 5 --body-file /tmp/b.md",
            "gh pr comment 5 --body x",
            "python3 - <<'X'\nprint('git push is only text here')\nX",
            "python3 -c 'import json; print(1)'",
            "hart-python -c 'print(1)'",
            "hart-python factory/x.py",
        ):
            with self.subTest(command=command):
                self.assertEqual(problem(command), "")

    def test_inline_code_or_an_expanded_program_naming_a_host_tool_is_blocked(self) -> None:
        for command in (
            "python3 -c \"import subprocess; subprocess.run(['ssh', 'pi', 'reboot'])\"",
            "python3 - <<'X'\nimport paho.mqtt.client\nX",
            "hart-python -c 'import paho.mqtt.client'",
            "hart-python - <<'X'\nimport paho.mqtt.client\nX",
            "uv run - <<'X'\nimport paho.mqtt.client\nX",
            "uv run --cache-dir .cache - <<'X'\nimport paho.mqtt.client\nX",
            "uv run --cache-dir .cache hart-python -c 'import paho.mqtt.client'",
            "node -e \"require('child_process').exec('scp a pi:b')\"",
            "perl -e 'system(\"tools/hosts/pi_quit_panelpro.sh\")'",
        ):
            with self.subTest(command=command):
                self.assertTrue(problem(command).startswith("[host-program]"), command)
        self.assertTrue(problem("P=ssh; $P pi 'rm x'").startswith("[ssh-not-read-only]"))

    def test_a_launcher_option_with_a_value_does_not_hide_the_launcher_line(self) -> None:
        line = "uv --color never run coverage run mimic_bus.py"
        self.assertTrue(problem(line).startswith("[layout-command]"))
        self.assertTrue(problem(f"uv --color never run gh pr merge 5; {line}").startswith("[layout-command]"))

    def test_a_value_set_after_a_leading_cd_is_read_in_later_commands(self) -> None:
        for command, rule in (
            ("cd /d && M=make && true; $M land PR=1", "[host-program]"),
            ("cd /d && S=land && true; make $S PR=1", "[host-program]"),
            ("cd /d && V=merge && true; gh pr $V 1", "[gh-write]"),
        ):
            with self.subTest(command=command):
                self.assertTrue(problem(command).startswith(rule))
        self.assertEqual(problem("cd /d && V=view && true; gh pr $V 1"), "")

    def test_repo_and_release_changes_block_and_other_gh_edits_pass(self) -> None:
        for command in ("gh repo edit --visibility private", "gh release edit v1"):
            with self.subTest(command=command):
                self.assertNotEqual(problem(command), "")
        for command in ("gh pr edit 5 --title t", "gh pr comment 5 --body x", "gh issue edit 5", "gh label edit x"):
            with self.subTest(command=command):
                self.assertEqual(problem(command), "")

    def test_a_stopping_subagent_is_let_go_with_no_demand_and_its_commands_are_still_judged(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            main = Path(tmp, "main")
            subprocess.run(["git", "init", "-q", str(main)], check=True)
            agents = main / ".claude/agents"
            agents.mkdir(parents=True)
            (agents / "tool-fixer.md").write_text("---\nname: tool-fixer\n---\n", encoding="utf-8")
            lines = [{"type": "assistant", "message": {"id": f"m{i}"}} for i in range(12)]
            transcript = Path(tmp, "agent.jsonl")
            transcript.write_text("".join(json.dumps(line) + "\n" for line in lines), encoding="utf-8")
            payload = {
                "hook_event_name": "SubagentStop",
                "agent_type": "tool-fixer",
                "cwd": str(main),
                "agent_transcript_path": str(transcript),
            }
            for changed in ({}, {"cwd": 5}, {"tool_input": None}):
                text = json.dumps({**payload, **changed})
                done = call(SUBAGENT_GUARD, text)
                self.assertEqual((done.returncode, done.stdout), (0, ""), text)
        self.assertEqual(start("make land PR=12"), 2)


class HookParts(unittest.TestCase):
    def test_a_graphql_query_reads_and_a_field_on_a_rest_endpoint_writes(self) -> None:
        self.assertFalse(subagent_git.gh_api_writes(["graphql", "-f", "query=query{viewer{login}}"]))
        self.assertTrue(subagent_git.gh_api_writes(["graphql", "-f", "query=mutation{x}"]))
        self.assertTrue(subagent_git.gh_api_writes(["repos/o/r/issues", "-f", "title=x"]))
        self.assertFalse(subagent_git.gh_api_writes(["user"]))
        self.assertTrue(subagent_git.gh_api_writes(["-X", "POST", "user"]))

    def test_the_script_word_comes_after_options_and_their_values(self) -> None:
        self.assertEqual(1, GUARD.script_index("python3", ["-u", "x.py"]))
        self.assertEqual(2, GUARD.script_index("python3.11", ["-W", "ignore", "x.py"]))
        self.assertEqual(1, GUARD.script_index("bash", ["-x", "t.sh"]))

    def test_inline_code_gives_minus_one(self) -> None:
        self.assertEqual(-1, GUARD.script_index("python3", ["-c", "print(1)"]))

    def test_a_redirect_inside_quotes_stays(self) -> None:
        self.assertIn("'a 2>&1 b'", GUARD.strip_harmless_redirects("echo 'a 2>&1 b' x"))


if __name__ == "__main__":
    unittest.main()
