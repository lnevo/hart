from __future__ import annotations

import os
import sys
import tempfile
import unittest
from pathlib import Path
from unittest import mock

sys.path[:0] = [
    str(p / "tools/hartlib/src") for p in Path(__file__).resolve().parents if (p / "tools/hartlib/src").is_dir()
][:1] or sys.exit(f"no tools/hartlib/src above {__file__}")
import hartlib.root  # noqa: E402

hartlib.root.use("tools/mqtt-mimic")
import mimic_bus as MB  # noqa: E402

WORKTREE_TASK = MB.worktree_task

FAKE_HOST = "broker.invalid"
HOLDERS = {
    "idle": None,
    "owner": "by=owner\nsince=x\nreason=ops\n",
    "speedmatch": "by=speedmatch\nsince=x\nreason=job\n",
    "agent, layout on": "by=agent\ntask=fix-l5\nlayout_off=no\nsince=x\n",
    "agent, no task": "by=agent\ntask=\nlayout_off=yes\nsince=x\n",
    "agent, layout off": "by=agent\ntask=fix-l5\nlayout_off=yes\nsince=x\n",
}


class Yardmaster(unittest.TestCase):
    def setUp(self) -> None:
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.flag = Path(tmp.name) / "operating"
        env = mock.patch.dict(os.environ, {"HART_OPERATING_FLAG": str(self.flag)})
        env.start()
        self.addCleanup(env.stop)
        with mock.patch.object(MB, "_which", lambda name: f"/fake/{name}"):
            self.bus = MB.Bus(FAKE_HOST, 1883)
        calls = mock.patch.object(MB.subprocess, "check_call")
        self.calls = calls.start()
        self.addCleanup(calls.stop)
        self.task = "fix-l5"
        where = mock.patch.object(MB, "worktree_task", lambda: self.task)
        where.start()
        self.addCleanup(where.stop)

    def hold(self, text: str | None, session: str = "since=x\nsession=s1\n") -> None:
        self.flag.unlink(missing_ok=True)
        Path(f"{self.flag}.session").unlink(missing_ok=True)
        if text is not None:
            self.flag.write_text(text, encoding="utf-8")
        if session:
            Path(f"{self.flag}.session").write_text(session, encoding="utf-8")

    def test_only_the_recorded_holder_in_its_own_worktree_publishes(self) -> None:
        self.hold(HOLDERS["agent, layout off"])
        self.assertEqual(MB.yardmaster_refusal(), "")
        self.task = "other"
        self.assertIn("worktree of task fix-l5", MB.yardmaster_refusal())
        self.task = ""
        self.assertIn("worktree of task fix-l5", MB.yardmaster_refusal())
        self.task = "fix-l5"
        for record in ("", "since=old\nsession=s1\n", "since=x\nsession=\n"):
            with self.subTest(record=record):
                self.hold(HOLDERS["agent, layout off"], record)
                self.assertIn("holder session", MB.yardmaster_refusal())
                with self.assertRaises(MB.YardmasterRefused):
                    self.bus.set_occupancy("100", "ACTIVE")
                self.calls.assert_not_called()

    def test_the_worktree_task_is_read_from_the_main_checkout_not_the_cwd(self) -> None:
        root = MB.main_checkout()
        self.assertIsNotNone(root)
        with tempfile.TemporaryDirectory() as other:
            fake = Path(other) / ".claude/worktrees/fix-l5"
            fake.mkdir(parents=True)
            here = os.getcwd()
            os.chdir(fake)
            try:
                self.assertEqual(WORKTREE_TASK(), "")
            finally:
                os.chdir(here)

    def test_only_an_agent_holder_with_the_layout_off_publishes(self) -> None:
        for name, text in HOLDERS.items():
            with self.subTest(holder=name):
                self.hold(text)
                self.calls.reset_mock()
                if name == "agent, layout off":
                    self.bus.set_occupancy("100", "ACTIVE")
                    self.assertEqual(self.calls.call_count, 1)
                else:
                    with self.assertRaises(MB.YardmasterRefused):
                        self.bus.set_occupancy("100", "ACTIVE")
                    self.calls.assert_not_called()

    @unittest.skipIf(os.geteuid() == 0, "root reads any file")
    def test_an_unreadable_flag_refuses(self) -> None:
        self.hold(HOLDERS["agent, layout off"])
        self.flag.chmod(0)
        try:
            self.assertIn("cannot be read", MB.yardmaster_refusal())
        finally:
            self.flag.chmod(0o600)

    def test_a_command_topic_is_never_published(self) -> None:
        self.hold(HOLDERS["agent, layout off"])
        with self.assertRaisesRegex(ValueError, "never publishes a command topic"):
            self.bus.publish("track/cmd/turnout/7", "THROWN")
        self.calls.assert_not_called()

    def test_release_clears_each_retained_topic_it_published(self) -> None:
        self.hold(HOLDERS["agent, layout off"])
        self.bus.set_occupancy("100", "ACTIVE")
        self.bus.set_occupancy("100", "INACTIVE")
        self.bus.set_occupancy("101", "ACTIVE")
        self.hold(None)
        self.calls.reset_mock()
        self.assertEqual(self.bus.release(), [])
        cleared = [c.args[0] for c in self.calls.call_args_list]
        self.assertEqual([c[-1] for c in cleared], ["track/sensor/100", "track/sensor/101"])
        self.assertTrue(all("-r" in c and "-n" in c for c in cleared))
        self.assertEqual(self.bus.retained, set())

    def test_a_topic_that_cannot_be_cleared_is_named_and_kept(self) -> None:
        self.hold(HOLDERS["agent, layout off"])
        self.bus.set_occupancy("100", "ACTIVE")
        self.calls.side_effect = OSError("gone")
        self.assertEqual(self.bus.release(), ["track/sensor/100"])
        self.assertEqual(self.bus.retained, {"track/sensor/100"})

    def test_a_test_run_with_any_holder_reaches_only_the_fake_broker(self) -> None:
        real = os.environ.get("HART_MQTT_BROKER", "")
        for name, text in HOLDERS.items():
            with self.subTest(holder=name):
                self.hold(text)
                try:
                    self.bus.set_occupancy("100", "ACTIVE")
                except MB.YardmasterRefused:
                    pass
                self.bus.release()
        for call in self.calls.call_args_list:
            args = call.args[0]
            self.assertEqual(args[args.index("-h") + 1], FAKE_HOST)
            if real:
                self.assertNotIn(real, args)


if __name__ == "__main__":
    unittest.main()
