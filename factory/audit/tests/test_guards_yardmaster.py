from __future__ import annotations

import contextlib
import io
import json
import os
import subprocess
import sys
import tempfile
import time
import unittest
import unittest.mock
from typing import Any
from pathlib import Path

sys.path[:0] = [
    str(p / "tools/hartlib/src") for p in Path(__file__).resolve().parents if (p / "tools/hartlib/src").is_dir()
][:1] or sys.exit(f"no tools/hartlib/src above {__file__}")
import hartlib.root  # noqa: E402

hartlib.root.use("factory/audit/tests", ".claude/hooks")

from guards_case import GIT_ONLY_PATH, ROOT, load, mock_env, run, start  # noqa: E402

MAIN_GUARD = ROOT / ".claude/hooks/main_guard.py"
SUBAGENT_GUARD = ROOT / ".claude/hooks/subagent_guard.py"
HOSTS = {
    "HART_PI_SSH": "fakepi.test",
    "HART_PI_WEB_HOST": "fakeweb.test",
    "HART_MQTT_BROKER": "192.0.2.1",
    "HART_WIN_SSH": "user@fakewin.test",
}
HOLDERS = {
    "owner": "by=owner\nsince=x\nreason=ops\n",
    "speedmatch": "by=speedmatch\nsince=x\nreason=job\n",
    "agent": "by=agent\ntask=fix-l5\nlayout_off=no\nsince=x\n",
    "agent, no task": "by=agent\ntask=\nsince=x\n",
}
HOST_ACTIONS = (
    "./tools/hosts/sync_hart_package.sh --pi",
    "tools/hosts/pi_quit_panelpro.sh --for-deploy",
    "tools/hosts/pi_sts_update.sh",
    "ssh fakepi.test pkill java",
    "ssh user@fakewin.test taskkill /IM java.exe",
)
WIN_ACTS = (
    "ssh user@fakewin.test uptime",
    "ssh -p 2222 user@fakewin.test 'cd ~/hart && ./factory/check.sh'",
    'ssh "$HART_WIN_SSH" wsl.exe -d Ubuntu-24.04 -- nproc',
    "scp /tmp/x user@fakewin.test:/tmp/x",
    "rsync -a -e 'ssh -p 2222' /tmp/x fakewin.test:/tmp/",
    "rsync -a '--rsh=ssh -p 2222' /tmp/x fakewin.test:/tmp/",
    "rsync -aS /tmp/x fakewin.test:/tmp/",
    "sftp -b /tmp/put.txt user@fakewin.test",
    # why: the documented forms for the box (PowerShell, WSL, rsync into WSL, scp's port)
    "ssh -p 2222 user@fakewin.test \"wsl.exe -d Ubuntu-24.04 -- bash -s\" <<'EOF'\ncd ~/hart && git status\nEOF",
    "ssh -p 2222 user@fakewin.test powershell -EncodedCommand SQBuAHYAbwBrAGUA",
    "ssh -p 2222 user@fakewin.test 'type C:\\JMRI_UserFiles\\x.txt'",
    'rsync -a -e "ssh -p 2222" --rsync-path="wsl.exe -d Ubuntu-24.04 -u u rsync" /tmp/x fakewin.test:/tmp/x',
    "scp -P 2222 /tmp/x user@fakewin.test:/tmp/x",
)
FIELD_PUBLISH = " ".join(["mosquitto_pub", "-h", "example.invalid", "-t", "track/cmd/TEST", "-m", "NONE"])
JMRI_WRITES = (
    'curl -X POST http://fakeweb.test:12080/json/turnout/IT1 -d \'{"data":{"state":4}}\'',
    "curl -s --data '{}' http://fakeweb.test:12080/json/signalMast/SM1",
    "curl --request PUT 'http://192.0.2.7:12080/json/route/R1'",
    "wget --post-data='{}' http://fakeweb.test/json/turnout/IT2",
    'wget --method=PUT -O- "http://192.0.2.7:12080/json/light/IL1"',
    "http POST fakeweb.test:12080/json/turnout/IT1 data:='{\"state\":2}'",
    "https fakeweb.test/json/signalHead/SH1 state:=4",
    "python3 -c \"import requests; requests.post('http://192.0.2.7:12080/json/turnout/IT1', json={})\"",
    'python3 -c \'import urllib.request as u; u.urlopen(u.Request("http://h:12080/json/lights/IL1", data=b"{}"))\'',
    'bash -c "curl -X PUT http://h/json/turnout/IT3"',
)
GRANTS = (
    "tools/hosts/operating.sh on --by agent fix-l5",
    "tools/hosts/operating.sh on --by agent fix-l5 --layout-off",
    "tools/hosts/operating.sh on --layout-off",
    "tools/hosts/operating.sh on",
    "tools/hosts/operating.sh on ops session",
    "tools/hosts/operating.sh on --by owner",
    "tools/hosts/operating.sh on --by speedmatch",
    "tools/hosts/operating.sh off --owner",
    "tools/hosts/operating.sh off --by agent other-task",
    "bash tools/hosts/operating.sh on --by agent fix-l5",
    "sh ./tools/hosts/operating.sh off --owner",
    "env A=1 /abs/path/tools/hosts/operating.sh on --by agent fix-l5",
    "'tools/hosts/operating.sh' 'on' '--by' 'agent' 'fix-l5'",
    "O=tools/hosts/operating.sh; $O on --by agent fix-l5",
    "bash -c 'tools/hosts/operating.sh on --by agent fix-l5 --layout-off'",
    "cd tools/hosts && ./operating.sh on --by agent fix-l5",
    "echo on | xargs tools/hosts/operating.sh",
    "cp tools/hosts/operating.sh /tmp/o.sh && /tmp/o.sh on --by agent fix-l5",
    "printf 'by=agent\\ntask=fix-l5\\n' > ~/.hart_operating",
    "HART_OPERATING_FLAG=/tmp/f tools/hosts/operating.sh on --by agent fix-l5",
    "cat tools/hosts/operating.sh > /tmp/o.sh",
    "hart-python -c \"import os; os.system('tools/hosts/operating.sh on')\"",
    "hart-python - <<'X'\nimport os; os.system('tools/hosts/operating.sh on')\nX",
)
OWN_CLEARS = (
    "tools/hosts/operating.sh status",
    "tools/hosts/operating.sh guard deploy",
    "tools/hosts/operating.sh off --by agent fix-l5",
    "cat tools/hosts/operating.sh",
)
SPEEDMATCH_CLEARS = ("tools/hosts/operating.sh off --by speedmatch", "tools/hosts/operating.sh off")
MIMIC_STARTS = (
    "python3 tools/mqtt-mimic/lcos_mqtt_mimic.py --host broker.invalid",
    "tools/mqtt-mimic/lcos_mqtt_mimic.py",
    "cd tools/mqtt-mimic && python3 -m mimic_http",
    "nohup python3 lcos_mqtt_mimic.py &",
    "hart-python tools/mqtt-mimic/lcos_mqtt_mimic.py",
    "for m in lcos_mqtt_mimic.py; do python3 $m; done",
)
MIMIC_READS = (
    "cat tools/mqtt-mimic/mimic_bus.py",
    "grep -n publish tools/mqtt-mimic/mimic_bus.py",
    "for BASH_X in mimic; do echo $BASH_X; done",
    "> /tmp/mimic.log",
)


class Mimic(unittest.TestCase):
    def test_a_mimic_start_is_named_and_a_read_is_not(self) -> None:
        guard = load(MAIN_GUARD, "hart_main_guard_mimic_test")
        for cmd in MIMIC_STARTS:
            self.assertTrue(guard.yardmaster.mimic_start(cmd), cmd)
        for cmd in MIMIC_READS:
            self.assertFalse(guard.yardmaster.mimic_start(cmd), cmd)


JMRI_READS = ("curl -s http://fakeweb.test:12080/json/turnouts", "curl http://fakeweb.test:12080/json/route/R1")


class MainGuard(unittest.TestCase):
    def setUp(self) -> None:
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.tmp = Path(os.path.realpath(tmp.name))
        self.flag = self.tmp / "operating"
        self.own = self.tmp / ".claude/worktrees/fix-l5"
        self.other = self.tmp / ".claude/worktrees/other-task"
        self.spoof = self.tmp / "spoof/.claude/worktrees/fix-l5"
        for d in (self.own, self.other, self.spoof):
            d.mkdir(parents=True)
        self.out = ""

    def code(self, command: str, flag: str | None, cwd: Path | str, session: str = "s1") -> int:
        self.flag.unlink(missing_ok=True)
        if flag is not None:
            self.flag.write_text(flag, encoding="utf-8")
        guard = load(MAIN_GUARD, "hart_main_guard_yardmaster_test")
        guard.OPERATING_FLAG = str(self.flag)
        guard.main_checkout = lambda target: False
        guard.on_main = lambda target, branched: False
        guard.yardmaster.ROOT = str(self.tmp)
        self.addCleanup(setattr, guard.yardmaster, "ROOT", None)
        saved = sys.stdin
        data = {"tool_input": {"command": command}, "cwd": str(cwd), "session_id": session}
        sys.stdin = io.StringIO(json.dumps(data))
        err = io.StringIO()
        try:
            with (
                mock_env(CLAUDE_PROJECT_DIR=str(ROOT), HART_GUARD_OPERATING="", **HOSTS),
                contextlib.redirect_stdout(io.StringIO()),
                contextlib.redirect_stderr(err),
            ):
                return guard.main()
        finally:
            sys.stdin = saved
            self.out = err.getvalue()

    def test_host_actions_pass_idle_and_for_the_agent_holders_own_task_only(self) -> None:
        for cmd in HOST_ACTIONS:
            with self.subTest(cmd=cmd):
                self.assertEqual(self.code(cmd, None, self.other), 0)
                self.assertEqual(self.code(cmd, HOLDERS["agent"], self.own), 0)
                for name, flag in HOLDERS.items():
                    self.assertEqual(self.code(cmd, flag, self.other), 2, name)
                    self.assertEqual(self.code(cmd, flag, ROOT), 2, name)
                for name in ("owner", "speedmatch", "agent, no task"):
                    self.assertEqual(self.code(cmd, HOLDERS[name], self.own), 2, name)

    def test_the_windows_box_is_open_with_the_flag_clear_and_closed_to_every_act_while_set(self) -> None:
        # why: R74 (owner, 16:16 2026-12-21): idle, agents do on Windows what they do on the Mac; set, nothing there
        for cmd in WIN_ACTS:
            with self.subTest(cmd=cmd):
                self.assertEqual(self.code(cmd, None, self.other), 0)
                self.assertEqual(self.code(cmd, HOLDERS["agent"], self.own), 0)
                for name, flag in HOLDERS.items():
                    self.assertEqual(self.code(cmd, flag, self.other), 2, name)
        for cmd in ("ssh fakepi.test uptime", "scp fakepi.test:/tmp/x /tmp/y", "rsync -a /tmp/x other.test:/tmp/"):
            self.assertEqual(self.code(cmd, HOLDERS["owner"], self.other), 0, cmd)

    def test_a_speed_matching_job_waits_unless_speed_matching_holds_the_flag(self) -> None:
        job = "jmri/layouts/hart/scripts/speedmatch/drop_job.sh /tmp/job.py"
        self.assertEqual(self.code(job, HOLDERS["speedmatch"], self.other), 0)
        for name in ("owner", "agent", "agent, no task"):
            self.assertEqual(self.code(job, HOLDERS[name], self.other), 2, name)

    def test_only_the_agent_holders_session_publishes_a_field_command(self) -> None:
        inline = f"hart-python -c \"send('{FIELD_PUBLISH.split()[4]}')\""
        for cmd in (FIELD_PUBLISH, inline):
            with self.subTest(cmd=cmd):
                self.assertEqual(self.code(cmd, HOLDERS["agent"], self.own, session="s1"), 0, self.out)
                self.assertEqual(self.code(cmd, HOLDERS["agent"], self.own, session="s2"), 2)
                for cwd in (self.own, self.other):
                    self.assertEqual(self.code(cmd, None, cwd), 2)
                for name, flag in HOLDERS.items():
                    self.assertEqual(self.code(cmd, flag, self.other), 2, name)
                for name in ("owner", "speedmatch", "agent, no task"):
                    self.assertEqual(self.code(cmd, HOLDERS[name], self.own), 2, name)

    def test_the_agent_holder_publishes_to_a_signal_topic(self) -> None:
        cmd = " ".join(["mosquitto_pub", "-h", "example.invalid", "-t", "track/signalhead/1", "-m", "NONE"])
        self.assertEqual(self.code(cmd, HOLDERS["agent"], self.own), 0, self.out)

    def test_a_field_command_in_inline_code_is_blocked_and_harmless_code_passes(self) -> None:
        code = f"send('{FIELD_PUBLISH.split()[4]}')"
        for cmd in (f'hart-python -c "{code}"', f"hart-python - <<'X'\n{code}\nX", f"uv run - <<'X'\n{code}\nX"):
            with self.subTest(cmd=cmd):
                self.assertEqual(self.code(cmd, None, self.own), 2)
                self.assertIn("[field-command]", self.out)
        for cmd in ("hart-python factory/x.py", "hart-python -c 'print(1)'", "uv run - <<'X'\nprint(1)\nX"):
            self.assertEqual(self.code(cmd, HOLDERS["owner"], self.own), 0, cmd)

    def test_a_jmri_layout_command_passes_only_for_the_agent_holders_task(self) -> None:
        for cmd in JMRI_WRITES:
            with self.subTest(cmd=cmd):
                self.assertEqual(self.code(cmd, HOLDERS["agent"], self.own), 0)
                self.assertEqual(self.code(cmd, None, self.own), 2)
                for name, flag in HOLDERS.items():
                    self.assertEqual(self.code(cmd, flag, self.other), 2, name)
        for cmd in JMRI_READS:
            self.assertEqual(self.code(cmd, None, self.other), 0, cmd)

    def test_an_agent_never_grants_or_takes_the_flag_in_any_form(self) -> None:
        for cmd in GRANTS:
            for name, flag in {"idle": None, **HOLDERS}.items():
                with self.subTest(cmd=cmd, holder=name):
                    self.assertEqual(self.code(cmd, flag, self.own), 2)
        self.code(GRANTS[1], None, self.own)
        self.assertIn("! tools/hosts/operating.sh on --by agent fix-l5 --layout-off", self.out)

    def test_an_agent_reads_the_flag_and_clears_only_its_own_task(self) -> None:
        for cmd in OWN_CLEARS:
            with self.subTest(cmd=cmd):
                self.assertEqual(self.code(cmd, HOLDERS["agent"], self.own), 0)
        self.assertEqual(self.code(OWN_CLEARS[2], HOLDERS["agent"], self.other), 2)
        self.assertEqual(self.code(OWN_CLEARS[2], HOLDERS["agent"], self.spoof), 2)

    def test_an_agent_never_clears_a_speedmatch_holder(self) -> None:
        for cmd in SPEEDMATCH_CLEARS:
            for name in ("speedmatch", "agent"):
                with self.subTest(cmd=cmd, holder=name):
                    self.assertEqual(self.code(cmd, HOLDERS[name], self.own), 2)
        job = "jmri/layouts/hart/scripts/speedmatch/drop_job.sh /tmp/job.py"
        self.assertEqual(self.code(job, HOLDERS["speedmatch"], self.other), 0)

    def test_only_the_holder_session_in_its_worktree_starts_the_mimic(self) -> None:
        for cmd in MIMIC_STARTS:
            with self.subTest(cmd=cmd):
                self.assertEqual(self.code(cmd, HOLDERS["agent"], self.own, session="s1"), 0)
                self.assertEqual(self.code(cmd, HOLDERS["agent"], self.own, session="s2"), 2)
                self.assertEqual(self.code(cmd, HOLDERS["agent"], self.other, session="s1"), 2)
                self.assertEqual(self.code(cmd, None, self.own), 2)
                self.assertEqual(self.code(cmd, HOLDERS["owner"], self.own), 2)
        for cmd in MIMIC_READS:
            self.assertEqual(self.code(cmd, None, self.other), 0, cmd)

    def test_the_speed_match_job_still_sets_its_own_flag_and_gives_no_rights(self) -> None:
        job = "jmri/layouts/hart/scripts/speedmatch/drop_job.sh /tmp/job.py"
        self.assertEqual(self.code(job, None, self.other), 0)
        self.assertEqual(self.code(job, HOLDERS["speedmatch"], self.other), 0)
        for cmd in (*HOST_ACTIONS, *JMRI_WRITES):
            self.assertEqual(self.code(cmd, HOLDERS["speedmatch"], self.own), 2, cmd)

    def test_only_a_cwd_inside_the_main_checkouts_worktree_holds_the_layout(self) -> None:
        cmd = HOST_ACTIONS[0]
        for cwd in (self.spoof, self.other, self.tmp, "", self.tmp / "gone/.claude/worktrees/fix-l5", "/tmp"):
            with self.subTest(cwd=cwd):
                self.assertEqual(self.code(cmd, HOLDERS["agent"], cwd), 2)
        self.assertEqual(self.code(cmd, HOLDERS["agent"], self.own / "."), 0)

    def test_only_the_first_session_of_the_task_holds_the_layout(self) -> None:
        cmd = JMRI_WRITES[0]
        self.assertEqual(self.code(cmd, HOLDERS["agent"], self.own, session=""), 2)
        self.assertEqual(self.code(cmd, HOLDERS["agent"], self.own, session="s1"), 0)
        self.assertEqual(self.code(cmd, HOLDERS["agent"], self.own, session="s2"), 2)
        self.assertEqual(self.code(cmd, HOLDERS["agent"], self.own, session="s1"), 0)
        renewed = HOLDERS["agent"].replace("since=x", "since=y")
        self.assertEqual(self.code(cmd, renewed, self.own, session="s2"), 0)

    def test_an_unreadable_flag_blocks_host_actions(self) -> None:
        if os.geteuid() == 0:
            self.skipTest("root reads any file")
        self.flag.write_text(HOLDERS["agent"], encoding="utf-8")
        self.flag.chmod(0)
        try:
            guard = load(MAIN_GUARD, "hart_main_guard_yardmaster_unreadable")
            guard.OPERATING_FLAG = str(self.flag)
            with mock_env(HART_GUARD_OPERATING=""):
                flag = guard.operating()
            self.assertFalse(guard.holds_layout(flag, str(self.own), "s1"))
        finally:
            self.flag.chmod(0o600)


class YardmasterModule(unittest.TestCase):
    def setUp(self) -> None:
        import yardmaster  # noqa: PLC0415

        self.ym = yardmaster

    def test_the_main_checkout_comes_from_git_not_the_cwd(self) -> None:
        root = self.ym.repo_root()
        self.assertTrue(root and Path(root, ".git").is_dir(), root)
        self.assertEqual(self.ym.session_task("/tmp"), "")
        self.assertEqual(self.ym.session_task(""), "")
        with tempfile.TemporaryDirectory() as tmp:
            main, tree = os.path.realpath(tmp) + "/main", os.path.realpath(tmp) + "/tree"
            who = ("-c", "user.email=t@t", "-c", "user.name=t")
            for args in (
                ("init", "-q", main),
                ("-C", main, *who, "commit", "-q", "--allow-empty", "-m", "base"),
                ("-C", main, "worktree", "add", "-q", tree),
            ):
                subprocess.run(["git", *args], check=True, capture_output=True)
            self.assertEqual(self.ym._git_common(tree), main + "/.git")
            self.assertEqual(self.ym._git_common(tmp), "")
            for err in (subprocess.TimeoutExpired("git", 5), FileNotFoundError("git")):
                with unittest.mock.patch.object(subprocess, "run", side_effect=err) as ran:
                    self.assertEqual(self.ym._git_common(tree), "")
                    self.assertEqual(ran.call_args.kwargs["timeout"], 5)

    def test_a_grant_message_names_the_owner_command(self) -> None:
        found = self.ym.grant_problem("tools/hosts/operating.sh off --owner", "")
        self.assertIn("! tools/hosts/operating.sh off --owner", found or "")
        self.assertIsNone(self.ym.grant_problem("tools/hosts/operating.sh status", ""))

    def test_reads_of_the_json_api_are_not_writes(self) -> None:
        for cmd in JMRI_READS:
            self.assertFalse(self.ym.jmri_write(cmd), cmd)
        for cmd in JMRI_WRITES:
            self.assertTrue(self.ym.jmri_write(cmd), cmd)


class SubagentGuard(unittest.TestCase):
    guard: Any

    @classmethod
    def setUpClass(cls) -> None:
        # why: the combinations call main() in this process; a hook start per combination took about 15 s
        cls.guard = load(SUBAGENT_GUARD, "hart_subagent_guard_yardmaster")

    def exit_code(self, cmd: str, own: Path, flag: Path) -> int:
        payload = json.dumps(
            {"tool_input": {"command": cmd}, "cwd": str(own), "agent_type": "process-engineer", "agent_id": "a1"}
        )
        env = {"HART_OPERATING_FLAG": str(flag), "CLAUDE_PROJECT_DIR": str(own), "PATH": GIT_ONLY_PATH, **HOSTS}
        with (
            mock_env(**env),
            unittest.mock.patch("main_guard.OPERATING_FLAG", str(flag)),
            unittest.mock.patch.object(sys, "stdin", io.StringIO(payload)),
            contextlib.redirect_stderr(io.StringIO()),
        ):
            return int(self.guard.main())

    def test_the_rsync_path_form_names_only_wsl_distribution_and_user_in_linear_time(self) -> None:
        # why: CodeQL py/redos (alert 33): " -- --" had two parses per pair; wsl -e hid a program from the layout scan
        rsync_path = self.guard.RSYNC_PATH
        for text in (
            "--rsync-path=rsync",
            "--rsync-path=wsl.exe -d Ubuntu-24.04 -u u rsync",
            "--rsync-path=wsl --distribution Ubuntu --user u -- rsync",
            "--rsync-path=wsl -- rsync",
        ):
            self.assertTrue(rsync_path.fullmatch(text), text)
        for text in (
            "--rsync-path=ssh fakepi.test rsync",
            "--rsync-path=wsl x rsync",
            "--rsync-path=wsl -d x y rsync",
            "--rsync-path=wsl -e operating.sh rsync",
            "--rsync-path=wsl --exec mqtt rsync",
            "--rsync-path=wsl -d -- rsync",
            "--rsync-path=wsl -- -- rsync",
        ):
            self.assertFalse(rsync_path.fullmatch(text), text)
        with tempfile.TemporaryDirectory() as tmp:
            own = Path(os.path.realpath(tmp)) / ".claude/worktrees/fix-l5"
            own.mkdir(parents=True)
            cmd = "rsync -a --rsync-path='wsl -e operating.sh rsync' /tmp/x fakewin.test:/tmp/x"
            self.assertEqual(self.exit_code(cmd, own, Path(tmp) / "operating"), 2)
        start = time.monotonic()
        self.assertIsNone(rsync_path.fullmatch("--rsync-path=wsl --" + " -- --" * 40 + "!"))
        self.assertLess(time.monotonic() - start, 1.0)

    def test_host_actions_and_layout_commands_are_blocked_under_every_holder(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            own = Path(os.path.realpath(tmp)) / ".claude/worktrees/fix-l5"
            own.mkdir(parents=True)
            flag = Path(tmp) / "operating"
            for name, text in {"idle": None, **HOLDERS}.items():
                flag.unlink(missing_ok=True)
                if text is not None:
                    flag.write_text(text, encoding="utf-8")
                for cmd in (*HOST_ACTIONS, FIELD_PUBLISH, *JMRI_WRITES, *GRANTS, *MIMIC_STARTS):
                    # why: the Windows box is open while the flag is clear (the next test)
                    if name == "idle" and "fakewin" in cmd:
                        continue
                    with self.subTest(holder=name, cmd=cmd):
                        self.assertEqual(self.exit_code(cmd, own, flag), 2)

    def test_the_windows_box_is_open_with_the_flag_clear_and_closed_under_every_holder(self) -> None:
        # why: R74 (owner, 16:16 2026-12-21); the broker, field topics, JMRI writes and hops stay closed there
        closed = (
            "ssh user@fakewin.test mosquitto_pub -h 192.0.2.1 -t x -m y",
            "ssh user@fakewin.test 'python3 -c \"import paho\"'",
            "ssh user@fakewin.test curl -X POST http://localhost:12080/json/turnout/IT1",
            "ssh user@fakewin.test ssh fakepi.test reboot",
            "ssh user@fakewin.test cat track/cmd",
            "ssh -o ProxyCommand='ssh fakepi.test' user@fakewin.test rm x",
            "rsync -a -e 'ssh -J fakepi.test' /tmp/x fakewin.test:/tmp/",
            "scp /tmp/x fakewin.test:/tmp/x fakepi.test:/tmp/y",
            "scp -qJ fakepi.test /tmp/x fakewin.test:/tmp/",
            "scp -qF /tmp/cfg /tmp/x fakewin.test:/tmp/",
            "rsync -a --rsync-path='ssh fakepi.test rsync' /tmp/x fakewin.test:/tmp/",
            "ssh fakepi.test rm x",
            "ssh user@otherwin.test rm x",
        )
        with tempfile.TemporaryDirectory() as tmp:
            own = Path(os.path.realpath(tmp)) / ".claude/worktrees/fix-l5"
            own.mkdir(parents=True)
            flag = Path(tmp) / "operating"
            for cmd in (*WIN_ACTS, "ssh user@fakewin.test taskkill /IM java.exe"):
                with self.subTest(cmd=cmd):
                    self.assertEqual(self.exit_code(cmd, own, flag), 0)
            for cmd in closed:
                with self.subTest(cmd=cmd):
                    self.assertEqual(self.exit_code(cmd, own, flag), 2)
            for name, text in HOLDERS.items():
                flag.write_text(text, encoding="utf-8")
                for cmd in (*WIN_ACTS, "ssh user@fakewin.test cat x"):
                    with self.subTest(holder=name, cmd=cmd):
                        self.assertEqual(self.exit_code(cmd, own, flag), 2)
            # why: a flag file that cannot be checked counts as set (fail closed)
            locked = Path(tmp) / "locked"
            locked.mkdir(mode=0)
            try:
                self.assertEqual(self.exit_code(WIN_ACTS[0], own, locked / "operating"), 2)
            finally:
                locked.chmod(0o700)

    def test_the_started_hook_blocks_a_host_action_with_the_flag_set(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            own = Path(os.path.realpath(tmp)) / ".claude/worktrees/fix-l5"
            own.mkdir(parents=True)
            flag = Path(tmp) / "operating"
            flag.write_text(HOLDERS["agent"], encoding="utf-8")
            with mock_env(HART_OPERATING_FLAG=str(flag), **HOSTS):
                done = run(SUBAGENT_GUARD, HOST_ACTIONS[0], str(own), agent="process-engineer", agent_id="a1", by=start)
            self.assertEqual(done.returncode, 2)
            self.assertIn("BLOCKED", done.stderr)

    def test_an_unreadable_payload_blocks_in_process_too(self) -> None:
        with (
            unittest.mock.patch.object(sys, "stdin", io.StringIO("not json")),
            contextlib.redirect_stderr(io.StringIO()),
        ):
            self.assertEqual(self.guard.main(), 2)


if __name__ == "__main__":
    unittest.main()
