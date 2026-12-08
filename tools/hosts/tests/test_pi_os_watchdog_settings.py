"""watchdog_settings.sh writes the Pi's wifi-watchdog settings from hart.env (docs/hosts/PI_OS_REBUILD.md, R26)."""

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
from hartlib import root  # noqa: E402

SCRIPT = root.REPO_ROOT / "tools/hosts/pi-os/watchdog_settings.sh"
HEADER = "# wifi-watchdog settings, written by tools/hosts/pi-os/watchdog_settings.sh from tools/env/hart.env\n"


class WatchdogSettings(unittest.TestCase):
    def setUp(self) -> None:
        holder = tempfile.TemporaryDirectory()
        self.addCleanup(holder.cleanup)
        self.tmp = Path(holder.name)
        self.out = self.tmp / "etc/default/wifi-watchdog"

    def write(self, hart_env: str) -> tuple[str, str]:
        env_file = self.tmp / "hart.env"
        env_file.write_text(hart_env, encoding="utf-8")
        env = {k: v for k, v in os.environ.items() if not k.startswith(("HART_", "_hart"))}
        env["HART_ENV_FILE"] = str(env_file)
        done = subprocess.run(["bash", str(SCRIPT), str(self.out)], env=env, capture_output=True, text=True, timeout=30)
        self.assertEqual(done.returncode, 0, done.stderr)
        return self.out.read_text(encoding="utf-8"), done.stderr

    def test_router_and_alternates_from_hart_env(self) -> None:
        got, err = self.write('HART_PI_WIFI_GW=10.1.2.1\nHART_PI_WIFI_ALT="10.1.2.5 10.1.2.8"\n')
        self.assertEqual(got, HEADER + 'GW=10.1.2.1\nALT="10.1.2.5 10.1.2.8"\n')
        self.assertEqual(err, "")

    def test_missing_values_leave_the_lines_out_and_warn(self) -> None:
        got, err = self.write("")
        self.assertEqual(got, HEADER)
        self.assertIn("no HART_PI_WIFI_GW", err)
        self.assertIn("no HART_PI_WIFI_ALT", err)

    def test_a_value_that_is_not_an_address_is_left_out(self) -> None:
        got, err = self.write('HART_PI_WIFI_GW="10.1.2.1; reboot"\nHART_PI_WIFI_ALT="10.1.2.5 $(id)"\n')
        self.assertEqual(got, HEADER + 'ALT="10.1.2.5"\n')
        self.assertIn("HART_PI_WIFI_GW is not an IPv4 address", err)

    def test_one_argument_only(self) -> None:
        done = subprocess.run(["bash", str(SCRIPT)], capture_output=True, text=True, timeout=30)
        self.assertEqual(done.returncode, 64)


if __name__ == "__main__":
    unittest.main()
