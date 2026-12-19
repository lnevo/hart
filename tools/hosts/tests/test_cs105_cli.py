"""ops/hart-ops/bin/cs105.sh sends each subcommand to its drop, stamped; consist attach, detach and reboot need the agent holder.

Stub `ssh` and `scp` on PATH stand in for the Pi: ssh answers the watcher's files from a scratch folder and scp keeps
the dropped script there, so nothing here touches the network or the CS-105."""

from __future__ import annotations

import hashlib
import os
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

sys.path[:0] = [
    str(p / "tools/hartlib/src") for p in Path(__file__).resolve().parents if (p / "tools/hartlib/src").is_dir()
][:1] or sys.exit(f"no tools/hartlib/src above {__file__}")
from hartlib import root  # noqa: E402

ROOT = root.REPO_ROOT
CLI = ROOT / "ops/hart-ops/bin/cs105.sh"
CONSIST = ROOT / "jmri/layouts/hart/scripts/cs105_consist.py"
REBOOT = ROOT / "jmri/layouts/hart/scripts/cs105_reboot.py"
ROSTER = ROOT / "external/jmri-cs105-roster-sync/cs105_roster_sync.py"
CLEAR = ("HART_PI_SSH", "PI_HOST", "HART_ENV_FILE", "HART_REPO_ROOT", "_hart_env_loaded", "CS105_TIMEOUT")
# why: the holder check reads the main checkout from git and the cwd, so a holder run uses a scratch checkout of links
HOLDER_TREE = (
    "ops/hart-ops/bin/cs105.sh",
    "tools/env/load_env.sh",
    "tools/env/defaults.env",
    "tools/hosts/operating.sh",
    "tools/hosts/jmri_cmd_stamp.py",
    "jmri/layouts/hart/scripts/cs105_consist.py",
    "jmri/layouts/hart/scripts/cs105_reboot.py",
)
OWNER = "by=owner\nsince=now\nreason=session\n"
ATTACH = ("consist", "attach", "06.01.00.00.C8.49", "06.01.00.00.CA.B2")
DETACH = ("consist", "detach", "06.01.00.00.C8.49", "06.01.00.00.CA.B2")

SSH = """#!/bin/sh
echo "$*" >> "$FAKE_PI/ssh.log"
for last; do :; done
case "$last" in
  "test -f /tmp/jmri_watcher.ready") exit 0 ;;
  "test -f /tmp/jmri_cmd.py") exit 1 ;;
  "test -f /tmp/jmri_cmd.out") exit 0 ;;
  "cat /tmp/jmri_cmd.out") printf 'ok\\nstarted\\n' ;;
  "cat /tmp/cs105_consist."*".log 2>/dev/null") cat "$FAKE_PI/consist.log" ;;
esac
exit 0
"""
SCP = """#!/bin/sh
n=0
for a; do n=$((n+1)); done
i=0
for a; do i=$((i+1)); [ "$i" -eq $((n-1)) ] && cp "$a" "$FAKE_PI/dropped.py"; done
exit 0
"""


class Cs105Cli(unittest.TestCase):
    def setUp(self) -> None:
        self.tmp = tempfile.TemporaryDirectory()
        self.pi = Path(self.tmp.name)
        stub = self.pi / "bin"
        stub.mkdir()
        for name, text in (("ssh", SSH), ("scp", SCP)):
            (stub / name).write_text(text, encoding="utf-8")
            (stub / name).chmod(0o755)
        (self.pi / "consist.log").write_text("06.01.00.00.C8.49 listeners: 1\nEND\n", encoding="utf-8")
        (self.pi / "hart.env").write_text("", encoding="utf-8")
        self.flag = self.pi / "operating"
        self.env = {k: v for k, v in os.environ.items() if k not in CLEAR}
        self.env.update(
            PATH=f"{stub}:/usr/bin:/bin",
            FAKE_PI=str(self.pi),
            HART_PI_SSH="fakepi.invalid",
            HART_ENV_FILE=str(self.pi / "hart.env"),
            HART_OPERATING_FLAG=str(self.flag),
            CS105_TIMEOUT="3",
        )
        self.cli, self.cwd = CLI, self.pi

    def tearDown(self) -> None:
        self.tmp.cleanup()

    def hold(self) -> None:
        main = self.pi / "main"
        for rel in HOLDER_TREE:
            (main / rel).parent.mkdir(parents=True, exist_ok=True)
            (main / rel).symlink_to(ROOT / rel)
        subprocess.run(["git", "init", "-q", str(main)], check=True)
        self.cwd = main / ".claude/worktrees/fix-cs"
        self.cwd.mkdir(parents=True)
        self.cli = main / "ops/hart-ops/bin/cs105.sh"
        self.flag.write_text("by=agent\ntask=fix-cs\nsince=t1\nlayout_off=no\nreason=consist\n", encoding="utf-8")
        Path(f"{self.flag}.session").write_text("since=t1\nsession=s1\n", encoding="utf-8")

    def run_cli(self, *args: str) -> subprocess.CompletedProcess:
        return subprocess.run(
            ["bash", str(self.cli), *args], env=self.env, capture_output=True, text=True, cwd=self.cwd, timeout=60
        )

    def dropped(self) -> str:
        stamp, body = (self.pi / "dropped.py").read_bytes().split(b"\n", 1)
        self.assertEqual(stamp.decode(), f"# hart-job writer=cs105 sha256={hashlib.sha256(body).hexdigest()}")
        return body.decode("utf-8")

    def ssh_calls(self) -> str:
        log = self.pi / "ssh.log"
        return log.read_text(encoding="utf-8") if log.exists() else ""

    # dispatch

    def test_help_and_bad_subcommands(self) -> None:
        self.assertEqual(self.run_cli("--help").returncode, 0)
        for args in ((), ("bogus",), ("reboot", "extra"), ("consist",), ("consist", "merge")):
            done = self.run_cli(*args)
            self.assertEqual(done.returncode, 2, (args, done.stderr))
        self.assertEqual(self.ssh_calls(), "")

    def test_reboot_drops_the_reboot_script_for_the_agent_holder(self) -> None:
        self.hold()
        done = self.run_cli("reboot")
        self.assertEqual(done.returncode, 0, done.stderr)
        self.assertEqual(self.dropped(), REBOOT.read_text(encoding="utf-8"))
        self.assertIn("restarting the CS-105 (up to 3s)", done.stdout)
        self.assertIn("fakepi.invalid mv /tmp/jmri_cmd.py.tmp /tmp/jmri_cmd.py", self.ssh_calls())

    def test_reboot_needs_the_agent_holder_and_force_only_the_owners_session(self) -> None:
        for flag in (None, OWNER, "by=speedmatch\nsince=now\nreason=job\n"):
            with self.subTest(flag=flag):
                if flag is not None:
                    self.flag.write_text(flag, encoding="utf-8")
                done = self.run_cli("reboot")
                self.assertEqual(done.returncode, 3, done.stderr)
                self.assertIn("REFUSED", done.stderr)
                self.assertIn("cs105.sh reboot --force", done.stderr)
        for flag in (None, "by=speedmatch\nsince=now\nreason=job\n"):
            with self.subTest(force=flag):
                self.flag.unlink(missing_ok=True)
                if flag is not None:
                    self.flag.write_text(flag, encoding="utf-8")
                done = self.run_cli("reboot", "--force")
                self.assertEqual(done.returncode, 3, done.stderr)
                self.assertIn("the owner does not hold the layout", done.stderr)
        self.assertEqual(self.ssh_calls(), "")
        self.flag.write_text(OWNER, encoding="utf-8")
        done = self.run_cli("reboot", "--force")
        self.assertEqual(done.returncode, 0, done.stderr)
        self.assertEqual(self.dropped(), REBOOT.read_text(encoding="utf-8"))

    def test_roster_sync_prepends_its_settings(self) -> None:
        if not ROSTER.is_file():
            self.skipTest("external/jmri-cs105-roster-sync is not checked out here")
        done = self.run_cli("roster-sync")
        self.assertEqual(done.returncode, 0, done.stderr)
        self.assertTrue(
            self.dropped().startswith('CS105_APPLY=False\nCS105_RENAME=False\nCS105_ONLY=""\nCS105_NAMES="id"\n')
        )
        self.assertIn("[PLAN]", done.stdout)
        done = self.run_cli("roster-sync", "--apply", "--rename", "--only", "1993,572", "--names", "road")
        self.assertEqual(done.returncode, 0, done.stderr)
        self.assertTrue(
            self.dropped().startswith(
                'CS105_APPLY=True\nCS105_RENAME=True\nCS105_ONLY="1993,572"\nCS105_NAMES="road"\n'
            )
        )
        self.assertTrue(self.dropped().endswith(ROSTER.read_text(encoding="utf-8")))
        for args in (("--force",), ("--names", "full"), ("--only", '1993"; import os'), ("--only",)):
            self.assertEqual(self.run_cli("roster-sync", *args).returncode, 2, args)

    # consist

    def test_consist_query_drops_the_consist_script_and_prints_its_log(self) -> None:
        done = self.run_cli("consist", "query", "06.01.00.00.C8.49", "06.01.00.00.CA.B2")
        self.assertEqual(done.returncode, 0, done.stderr)
        head = 'ACTION = "query"\nNODES = ["06.01.00.00.C8.49", "06.01.00.00.CA.B2", ]\n'
        self.assertTrue(self.dropped().startswith(head), self.dropped()[:200])
        self.assertRegex(self.dropped(), r'\nLOGF = "/tmp/cs105_consist\.\d{14}\.\d+\.log"\n')
        self.assertTrue(self.dropped().endswith(CONSIST.read_text(encoding="utf-8")))
        self.assertIn("06.01.00.00.C8.49 listeners: 1\nEND", done.stdout)

    def test_consist_attach_and_detach_set_lead_follow_and_flags(self) -> None:
        self.hold()
        done = self.run_cli("consist", "attach", "06.01.00.00.C8.49", "06.01.00.00.CA.B2")
        self.assertEqual(done.returncode, 0, done.stderr)
        self.assertIn(
            'ACTION = "attach"\nNODES = []\nLEAD = "06.01.00.00.C8.49"\nFOLLOW = "06.01.00.00.CA.B2"\nFLAGS = 6\n',
            self.dropped(),
        )
        done = self.run_cli("consist", "attach", "06.01.00.00.C8.49", "06.01.00.00.CA.B2", "--flags", "2")
        self.assertEqual(done.returncode, 0, done.stderr)
        self.assertIn("FLAGS = 2\n", self.dropped())
        done = self.run_cli("consist", "detach", "06.01.00.00.CA.B2", "06.01.00.00.C8.49")
        self.assertEqual(done.returncode, 0, done.stderr)
        self.assertIn('ACTION = "detach"\n', self.dropped())

    def test_consist_bad_arguments_send_nothing(self) -> None:
        for args in (
            ("query",),
            ("query", "06.01.00.00.C8"),
            ("attach", "06.01.00.00.C8.49"),
            ("attach", "06.01.00.00.C8.49", "06.01.00.00.C8.49"),
            ("attach", "06.01.00.00.C8.49", "06.01.00.00.CA.B2", "--flags", "256"),
            ("attach", "06.01.00.00.C8.49", "06.01.00.00.CA.B2", "--flags"),
            ("detach", "06.01.00.00.C8.49", "06.01.00.00.CA.B2", "--flags", "6"),
        ):
            done = self.run_cli("consist", *args)
            self.assertEqual(done.returncode, 2, (args, done.stderr))
        self.assertEqual(self.ssh_calls(), "")

    def test_roster_sync_apply_is_refused_while_operating_but_the_plan_runs(self) -> None:
        self.flag.write_text("by=owner\nsince=now\nreason=session\n", encoding="utf-8")
        done = self.run_cli("roster-sync", "--apply")
        self.assertEqual(done.returncode, 3, done.stderr)
        self.assertIn("REFUSED: the operating flag is set, so cs105.sh roster-sync --apply", done.stderr)
        self.assertEqual(self.ssh_calls(), "")
        if not ROSTER.is_file():
            self.skipTest("external/jmri-cs105-roster-sync is not checked out here")
        self.assertEqual(self.run_cli("roster-sync").returncode, 0)

    def test_consist_query_runs_while_operating(self) -> None:
        self.flag.write_text("by=owner\nsince=now\nreason=session\n", encoding="utf-8")
        done = self.run_cli("consist", "query", "06.01.00.00.C8.49")
        self.assertEqual(done.returncode, 0, done.stderr)
        self.assertIn('ACTION = "query"', self.dropped())

    def test_consist_attach_and_detach_are_refused_unless_the_agent_holder_runs_them(self) -> None:
        agent = "by=agent\ntask=fix-cs\nsince=t1\nlayout_off=no\nreason=consist\n"
        for flag, says in (
            (None, "no Yardmaster holds the layout"),
            (OWNER, "only for the agent task that holds the layout"),
            ("by=speedmatch\nsince=now\nreason=job\n", "only for the agent task that holds the layout"),
            (agent, "only for the agent task that holds the layout"),
        ):
            with self.subTest(flag=flag):
                self.flag.unlink(missing_ok=True)
                if flag is not None:
                    self.flag.write_text(flag, encoding="utf-8")
                    Path(f"{self.flag}.session").write_text("since=t1\nsession=s1\n", encoding="utf-8")
                for args in (ATTACH, DETACH):
                    done = self.run_cli(*args)
                    self.assertEqual(done.returncode, 3, done.stderr)
                    self.assertIn(says, done.stderr)
        self.assertEqual(self.ssh_calls(), "")
        self.assertFalse((self.pi / "dropped.py").exists())

    def test_the_holder_tasks_flag_from_an_older_grant_refuses(self) -> None:
        self.hold()
        Path(f"{self.flag}.session").write_text("since=older\nsession=s1\n", encoding="utf-8")
        done = self.run_cli(*ATTACH)
        self.assertEqual(done.returncode, 3, done.stderr)
        self.assertEqual(self.ssh_calls(), "")

    def test_an_unreadable_flag_still_refuses(self) -> None:
        self.flag.mkdir()  # exists, but is no readable flag file
        done = self.run_cli("consist", "attach", "06.01.00.00.C8.49", "06.01.00.00.CA.B2")
        self.assertEqual(done.returncode, 3, done.stderr)
        self.assertEqual(self.ssh_calls(), "")

    def test_an_error_in_the_consist_log_fails(self) -> None:
        (self.pi / "consist.log").write_text("ERROR no LCC connection\nEND\n", encoding="utf-8")
        done = self.run_cli("consist", "query", "06.01.00.00.C8.49")
        self.assertEqual(done.returncode, 1, done.stdout)
        self.assertIn("ERROR no LCC connection", done.stdout)


if __name__ == "__main__":
    unittest.main()
