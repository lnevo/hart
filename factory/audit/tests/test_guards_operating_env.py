"""The operating flag's ssh check with no hart.env (wiki/decisions/ADR-025-operating-flag.md, R26)."""

from __future__ import annotations

import contextlib
import io
import json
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

hartlib.root.use("factory/audit/tests")

from guards_case import ROOT, load  # noqa: E402

MAIN_GUARD = ROOT / ".claude/hooks/main_guard.py"
OWNER_FLAG = "by=owner\nsince=2026-12-06T15:00:00-0500\nreason=ops session\n"
HOST_NAMES = ("HART_PI_SSH", "HART_WIN_SSH", "HART_PI_WEB_HOST", "HART_MQTT_BROKER")


class OperatingWithoutHartEnv(unittest.TestCase):
    def guard(self, command: str, flag: bool, own: str | None = None, main: str | None = None) -> tuple[int, str]:
        with tempfile.TemporaryDirectory() as tmp:
            flag_file, own_env, main_env = (Path(tmp) / n for n in ("operating", "own.env", "main.env"))
            if flag:
                flag_file.write_text(OWNER_FLAG, encoding="utf-8")
            for path, text in ((own_env, own), (main_env, main)):
                if text is not None:
                    path.write_text(text, encoding="utf-8")
            guard = load(MAIN_GUARD, "hart_main_guard_no_hart_env")
            guard.OPERATING_FLAG = str(flag_file)
            guard.ENV_FILES = [guard.ENV_FILES[0], str(own_env)]
            guard.main_checkout_env_file = lambda checkout: str(main_env)
            guard.main_checkout = lambda target: False
            guard.on_main = lambda target, branched: False
            env = {k: v for k, v in os.environ.items() if k not in HOST_NAMES}
            env.update(CLAUDE_PROJECT_DIR=str(ROOT), HART_GUARD_OPERATING="")
            out = io.StringIO()
            stdin = io.StringIO(json.dumps({"tool_input": {"command": command}, "cwd": str(ROOT)}))
            with (
                mock.patch.dict(os.environ, env, clear=True),
                mock.patch.object(sys, "stdin", stdin),
                contextlib.redirect_stdout(out),
                contextlib.redirect_stderr(out),
            ):
                return guard.main(), out.getvalue()

    def test_flag_set_and_no_hart_env_blocks_an_ssh_to_a_host_it_does_not_know(self) -> None:
        for command in ("ssh user@unknown.test taskkill /IM java.exe", "ssh 192.0.2.7 reboot", "ssh unknown.test"):
            with self.subTest(command=command):
                code, out = self.guard(command, flag=True)
                self.assertEqual(code, 2, out)
                self.assertIn("tools/env/hart.env is missing", out)
        code, out = self.guard("ssh pi pkill java", flag=True)
        self.assertEqual(code, 2, out)
        self.assertNotIn("hart.env is missing", out)

    def test_flag_set_and_no_hart_env_still_lets_a_harmless_remote_command_through(self) -> None:
        self.assertEqual(self.guard("ssh unknown.test uptime", flag=True)[0], 0)

    def test_flag_set_and_a_hart_env_keeps_unknown_hosts_open(self) -> None:
        text = "HART_WIN_SSH=user@fakewin.test\nHART_MQTT_BROKER=192.0.2.1\n"
        for own, main in ((text, None), (None, text)):
            with self.subTest(own=own is not None):
                self.assertEqual(self.guard("ssh other.test reboot", True, own, main)[0], 0)
                code, out = self.guard("ssh user@fakewin.test taskkill /IM java.exe", True, own, main)
                self.assertEqual(code, 2, out)
                self.assertNotIn("hart.env is missing", out)

    def test_flag_set_and_a_hart_env_without_the_windows_host_blocks_an_ssh_to_a_host_it_does_not_know(self) -> None:
        broker_only = "HART_MQTT_BROKER=192.0.2.1\n"
        for own, main in ((broker_only, None), (None, broker_only), (broker_only, "HART_WIN_SSH=\n")):
            with self.subTest(own=own, main=main):
                code, out = self.guard("ssh owner@fakewin.local taskkill /IM java.exe", True, own, main)
                self.assertEqual(code, 2, out)
                self.assertIn("tools/env/hart.env is missing or incomplete", out)

    def test_flag_clear_and_no_hart_env_allows_any_ssh(self) -> None:
        for command in ("ssh user@unknown.test taskkill /IM java.exe", "ssh unknown.test", "ssh pi reboot"):
            with self.subTest(command=command):
                self.assertEqual(self.guard(command, flag=False)[0], 0)


if __name__ == "__main__":
    unittest.main()
