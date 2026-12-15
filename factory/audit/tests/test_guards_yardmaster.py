"""main_guard.py and subagent_guard.py under wiki/rulings.toml, the Yardmaster, points 3, 4 and 6."""

from __future__ import annotations

import contextlib
import io
import json
import os
import sys
import tempfile
import unittest
from pathlib import Path

sys.path[:0] = [
    str(p / "tools/hartlib/src") for p in Path(__file__).resolve().parents if (p / "tools/hartlib/src").is_dir()
][:1] or sys.exit(f"no tools/hartlib/src above {__file__}")
import hartlib.root  # noqa: E402

hartlib.root.use("factory/audit/tests")

from guards_case import ROOT, load, mock_env, run  # noqa: E402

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
FIELD_PUBLISH = " ".join(["mosquitto_pub", "-h", "example.invalid", "-t", "track/cmd/TEST", "-m", "NONE"])
JMRI_WRITES = (
    'curl -X POST http://fakeweb.test:12080/json/turnout/IT1 -d \'{"data":{"state":4}}\'',
    "curl -s --data '{}' http://fakeweb.test:12080/json/signalMast/SM1",
)
JMRI_READS = ("curl -s http://fakeweb.test:12080/json/turnouts", "curl http://fakeweb.test:12080/json/route/R1")


class MainGuard(unittest.TestCase):
    def setUp(self) -> None:
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.tmp = Path(os.path.realpath(tmp.name))
        self.flag = self.tmp / "operating"
        self.own = self.tmp / ".claude/worktrees/fix-l5"
        self.other = self.tmp / ".claude/worktrees/other-task"
        for d in (self.own, self.other):
            d.mkdir(parents=True)

    def code(self, command: str, flag: str | None, cwd: Path) -> int:
        self.flag.unlink(missing_ok=True)
        if flag is not None:
            self.flag.write_text(flag, encoding="utf-8")
        guard = load(MAIN_GUARD, "hart_main_guard_yardmaster_test")
        guard.OPERATING_FLAG = str(self.flag)
        guard.main_checkout = lambda target: False
        guard.on_main = lambda target, branched: False
        saved = sys.stdin
        sys.stdin = io.StringIO(json.dumps({"tool_input": {"command": command}, "cwd": str(cwd)}))
        try:
            with (
                mock_env(CLAUDE_PROJECT_DIR=str(ROOT), HART_GUARD_OPERATING="", **HOSTS),
                contextlib.redirect_stdout(io.StringIO()),
                contextlib.redirect_stderr(io.StringIO()),
            ):
                return guard.main()
        finally:
            sys.stdin = saved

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

    def test_a_speed_matching_job_waits_unless_speed_matching_holds_the_flag(self) -> None:
        job = "jmri/layouts/hart/scripts/speedmatch/drop_job.sh /tmp/job.py"
        self.assertEqual(self.code(job, HOLDERS["speedmatch"], self.other), 0)
        for name in ("owner", "agent", "agent, no task"):
            self.assertEqual(self.code(job, HOLDERS[name], self.other), 2, name)

    def test_a_field_command_publish_is_blocked_whoever_holds_the_flag(self) -> None:
        self.assertEqual(self.code(FIELD_PUBLISH, None, self.own), 2)
        for name, flag in HOLDERS.items():
            self.assertEqual(self.code(FIELD_PUBLISH, flag, self.own), 2, name)

    def test_a_jmri_layout_command_passes_only_for_the_agent_holders_task(self) -> None:
        for cmd in JMRI_WRITES:
            with self.subTest(cmd=cmd):
                self.assertEqual(self.code(cmd, HOLDERS["agent"], self.own), 0)
                self.assertEqual(self.code(cmd, None, self.own), 2)
                for name, flag in HOLDERS.items():
                    self.assertEqual(self.code(cmd, flag, self.other), 2, name)
        for cmd in JMRI_READS:
            self.assertEqual(self.code(cmd, None, self.other), 0, cmd)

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
            self.assertFalse(guard.holds_layout(flag, str(self.own)))
        finally:
            self.flag.chmod(0o600)


class SubagentGuard(unittest.TestCase):

    def test_host_actions_and_layout_commands_are_blocked_under_every_holder(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            own = Path(os.path.realpath(tmp)) / ".claude/worktrees/fix-l5"
            own.mkdir(parents=True)
            flag = Path(tmp) / "operating"
            for name, text in {"idle": None, **HOLDERS}.items():
                flag.unlink(missing_ok=True)
                if text is not None:
                    flag.write_text(text, encoding="utf-8")
                for cmd in (*HOST_ACTIONS, FIELD_PUBLISH, *JMRI_WRITES):
                    with self.subTest(holder=name, cmd=cmd), mock_env(HART_OPERATING_FLAG=str(flag), **HOSTS):
                        done = run(SUBAGENT_GUARD, cmd, str(own), agent="process-engineer", agent_id="a1")
                        self.assertEqual(done.returncode, 2)


if __name__ == "__main__":
    unittest.main()
