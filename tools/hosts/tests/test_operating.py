"""tools/hosts/operating.sh: set, show and clear the operating flag the main guard reads."""

from __future__ import annotations

import os
import re
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

sys.path[:0] = [
    str(p / "tools/hartlib/src") for p in Path(__file__).resolve().parents if (p / "tools/hartlib/src").is_dir()
][:1] or sys.exit(f"no tools/hartlib/src above {__file__}")
from hartlib import root  # noqa: E402

SCRIPT = root.REPO_ROOT / "tools/hosts/operating.sh"


class OperatingFlag(unittest.TestCase):
    def setUp(self) -> None:
        self.tmp = tempfile.TemporaryDirectory()
        self.flag = Path(self.tmp.name) / "operating"

    def tearDown(self) -> None:
        self.tmp.cleanup()

    def run_it(self, *args: str) -> subprocess.CompletedProcess:
        env = dict(os.environ, HART_OPERATING_FLAG=str(self.flag))
        return subprocess.run(["bash", str(SCRIPT), *args], capture_output=True, text=True, env=env)

    def fields(self) -> dict:
        return dict(line.split("=", 1) for line in self.flag.read_text().splitlines())

    def test_owner_flag_set_shown_and_cleared_only_with_owner(self) -> None:
        self.assertEqual(self.run_it("status").returncode, 1)
        self.assertEqual(self.run_it("on", "ops", "session").returncode, 0)
        got = self.fields()
        self.assertEqual((got["by"], got["reason"]), ("owner", "ops session"))
        self.assertTrue(got["since"])
        shown = self.run_it("status")
        self.assertEqual(shown.returncode, 0)
        self.assertIn("by=owner", shown.stdout)
        refused = self.run_it("off")
        self.assertEqual(refused.returncode, 1)
        self.assertIn("--owner", refused.stderr)
        self.assertTrue(self.flag.exists())
        self.assertEqual(self.run_it("off", "--owner").returncode, 0)
        self.assertFalse(self.flag.exists())
        self.assertEqual(self.run_it("off").returncode, 0)  # already clear

    def test_speedmatch_flag_cleared_only_by_its_own_clear_and_never_overwritten(self) -> None:
        self.assertEqual(self.run_it("on", "--by", "speedmatch", "job x").returncode, 0)
        again = self.run_it("on", "--by", "speedmatch", "other")  # a second run's on keeps the first
        self.assertIn("already set", again.stdout)
        self.assertEqual(self.fields()["by"], "speedmatch")
        self.assertEqual(self.run_it("off").returncode, 1)
        self.assertEqual(self.fields()["by"], "speedmatch")
        self.assertEqual(self.run_it("off", "--by", "speedmatch").returncode, 0)
        self.assertFalse(self.flag.exists())
        status = self.run_it("status")
        self.assertEqual((status.returncode, status.stdout), (1, "not operating\n"))

    def test_the_owner_takes_over_a_speedmatch_flag(self) -> None:
        self.run_it("on", "--by", "speedmatch", "job x")
        took = self.run_it("on", "ops session")
        self.assertEqual(took.returncode, 0)
        self.assertIn("taken over", took.stdout)
        self.assertEqual(self.fields()["by"], "owner")
        self.assertEqual(self.run_it("off").returncode, 1)  # the run's agent can no longer clear it
        self.assertTrue(self.flag.exists())
        self.assertEqual(list(self.flag.parent.glob("operating.*")), [])  # no temp file left behind

    def test_an_agent_holder_names_its_task_and_only_it_or_the_owner_clears_it(self) -> None:
        self.assertEqual(self.run_it("on", "--by", "agent", "fix-l5", "--layout-off", "mimic run").returncode, 0)
        got = self.fields()
        self.assertEqual(
            (got["by"], got["task"], got["layout_off"], got["reason"]), ("agent", "fix-l5", "yes", "mimic run")
        )
        self.assertIn("task=fix-l5", self.run_it("status").stdout)
        for wrong in (("off",), ("off", "--by", "speedmatch"), ("off", "--by", "agent", "other")):
            self.assertEqual(self.run_it(*wrong).returncode, 1, wrong)
            self.assertTrue(self.flag.exists())
        self.assertIn("already set", self.run_it("on", "--by", "agent", "other").stdout)
        self.assertEqual(self.run_it("off", "--by", "agent", "fix-l5").returncode, 0)
        self.assertFalse(self.flag.exists())
        self.run_it("on", "--by", "agent", "fix-l5")
        self.assertEqual(self.fields()["layout_off"], "no")
        self.assertEqual(self.run_it("off", "--owner").returncode, 0)

    def test_an_agent_cannot_clear_the_owner_or_speedmatch_flag(self) -> None:
        self.run_it("on", "ops")
        self.assertEqual(self.run_it("off", "--by", "agent", "fix-l5").returncode, 1)
        self.assertEqual(self.fields()["by"], "owner")
        self.flag.unlink()
        self.run_it("on", "--by", "speedmatch", "job")
        self.assertEqual(self.run_it("off", "--by", "agent", "fix-l5").returncode, 1)
        self.assertEqual(self.run_it("off", "--by", "speedmatch").returncode, 0)

    def test_the_owner_takes_over_an_agent_flag(self) -> None:
        self.run_it("on", "--by", "agent", "fix-l5")
        self.assertIn("was agent", self.run_it("on", "ops").stdout)
        self.assertEqual(self.run_it("off", "--by", "agent", "fix-l5").returncode, 1)

    def test_the_guard_passes_only_the_recorded_holder_in_its_own_worktree(self) -> None:
        main = Path(self.tmp.name) / "main"
        (main / "tools/hosts").mkdir(parents=True)
        subprocess.run(["git", "init", "-q", str(main)], check=True)
        script = main / "tools/hosts/operating.sh"
        script.write_text(SCRIPT.read_text())
        for task in ("fix-l5", "other"):
            (main / ".claude/worktrees" / task).mkdir(parents=True)
        self.run_it("on", "--by", "agent", "fix-l5")
        record = Path(f"{self.flag}.session")

        def guard(cwd: Path, task_env: str = "") -> int:
            env = dict(os.environ, HART_OPERATING_FLAG=str(self.flag), HART_YARDMASTER_TASK=task_env)
            return subprocess.run(["bash", str(script), "guard"], cwd=cwd, env=env, capture_output=True).returncode

        own = main / ".claude/worktrees/fix-l5"
        self.assertEqual(guard(own), 3)
        record.write_text(f"since={self.fields()['since']}\nsession=s1\n")
        self.assertEqual(guard(own), 0)
        self.assertEqual(guard(main / ".claude/worktrees/other", "fix-l5"), 3)
        self.assertEqual(guard(main, "fix-l5"), 3)
        record.write_text("since=older\nsession=s1\n")
        self.assertEqual(guard(own), 3)
        self.flag.unlink()
        self.run_it("on", "ops")
        self.assertEqual(guard(own), 3)

    def test_holder_passes_only_the_recorded_agent_holder_and_refuses_idle(self) -> None:
        main = Path(self.tmp.name) / "main"
        (main / "tools/hosts").mkdir(parents=True)
        subprocess.run(["git", "init", "-q", str(main)], check=True)
        script = main / "tools/hosts/operating.sh"
        script.write_text(SCRIPT.read_text())
        own = main / ".claude/worktrees/fix-l5"
        own.mkdir(parents=True)

        def holder(cwd: Path) -> subprocess.CompletedProcess:
            env = dict(os.environ, HART_OPERATING_FLAG=str(self.flag))
            return subprocess.run(
                ["bash", str(script), "holder", "a test command"], cwd=cwd, env=env, capture_output=True, text=True
            )

        idle = holder(own)
        self.assertEqual(idle.returncode, 3)
        self.assertIn("no Yardmaster holds the layout, so a test command is not sent", idle.stderr)
        self.run_it("on", "--by", "agent", "fix-l5")
        self.assertEqual(holder(own).returncode, 3)
        Path(f"{self.flag}.session").write_text(f"since={self.fields()['since']}\nsession=s1\n")
        self.assertEqual(holder(own).returncode, 0)
        self.assertEqual(holder(main).returncode, 3)
        self.flag.unlink()
        for by in (("on", "ops"), ("on", "--by", "speedmatch", "job")):
            self.flag.unlink(missing_ok=True)
            self.run_it(*by)
            done = holder(own)
            self.assertEqual(done.returncode, 3, by)
            self.assertIn("only for the agent task that holds the layout", done.stderr)

    @unittest.skipIf(os.geteuid() == 0, "root reads any file")
    def test_holder_fails_closed_on_an_unreadable_flag(self) -> None:
        self.flag.mkdir()
        done = self.run_it("holder", "a test command")
        self.assertEqual(done.returncode, 3)
        self.assertIn("cannot be read", done.stderr)

    def test_a_task_name_starting_with_a_dash_is_refused(self) -> None:
        for args in (("on", "--by", "agent", "--layout-off"), ("on", "--by", "agent", "-x")):
            with self.subTest(args=args):
                done = self.run_it(*args)
                self.assertEqual(done.returncode, 2)
                self.assertIn("not starting with -", done.stderr)
                self.assertFalse(self.flag.exists())

    def test_setting_and_clearing_drops_the_recorded_session(self) -> None:
        record = Path(f"{self.flag}.session")
        record.write_text("since=old\nsession=s1\n")
        self.assertEqual(self.run_it("on", "--by", "agent", "fix-l5").returncode, 0)
        self.assertFalse(record.exists())
        record.write_text("since=x\nsession=s1\n")
        self.assertEqual(self.run_it("off", "--by", "agent", "fix-l5").returncode, 0)
        self.assertFalse(record.exists())

    def test_bad_arguments_stop(self) -> None:
        for bad in (
            ("--by", "agent"),
            ("--by", "agent", "a b"),
            ("--layout-off",),
            ("--by", "speedmatch", "--layout-off"),
        ):
            self.assertEqual(self.run_it("on", *bad).returncode, 2, bad)
            self.assertFalse(self.flag.exists())
        self.assertEqual(self.run_it("on", "--by", "someone").returncode, 2)
        self.assertFalse(self.flag.exists())
        self.assertEqual(self.run_it("sideways").returncode, 2)

    def test_guard_is_open_when_clear_and_refuses_when_set(self) -> None:
        self.assertEqual(self.run_it("guard", "a test deploy").returncode, 0)
        self.run_it("on", "ops", "session")
        done = self.run_it("guard", "a test deploy")
        self.assertEqual(done.returncode, 3)
        self.assertIn("the operating flag is set", done.stderr)
        self.assertIn("ops session", done.stderr)
        self.assertIn("a test deploy waits", done.stderr)

    def test_guard_override_goes_ahead_and_says_so(self) -> None:
        self.run_it("on", "ops")
        env = dict(os.environ, HART_OPERATING_FLAG=str(self.flag), HART_DEPLOY_WHILE_OPERATING="1")
        done = subprocess.run(["bash", str(SCRIPT), "guard"], capture_output=True, text=True, env=env)
        self.assertEqual(done.returncode, 0)
        self.assertIn("HART_DEPLOY_WHILE_OPERATING=1", done.stderr)

    @unittest.skipIf(os.geteuid() == 0, "root reads any file")
    def test_guard_fails_closed_on_an_unreadable_flag(self) -> None:
        self.run_it("on", "ops")
        self.flag.chmod(0)
        try:
            done = self.run_it("guard")
        finally:
            self.flag.chmod(0o600)
        self.assertEqual(done.returncode, 3)
        self.assertIn("cannot be read", done.stderr)


class AdrTestPointers(unittest.TestCase):
    def test_named_classes_are_in_the_named_files(self) -> None:
        adr = (root.REPO_ROOT / "archive/history/wiki/decisions/ADR-025-operating-flag.md").read_text(encoding="utf-8")
        pairs = re.findall(r"`(\w+)` in `(tools/\S+?\.py)`", adr)
        self.assertTrue(pairs, "ADR-025 names no test class")
        for cls, path in pairs:
            with self.subTest(cls=cls, path=path):
                source = (root.REPO_ROOT / path).read_text(encoding="utf-8")
                self.assertRegex(source, rf"(?m)^class {cls}\b")


if __name__ == "__main__":
    unittest.main()
