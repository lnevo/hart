"""wifi-watchdog with stub ping, ip and logger: settings file, fallbacks (docs/hosts/PI_OS_REBUILD.md, R26)."""

from __future__ import annotations

import shutil
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

sys.path[:0] = [
    str(p / "tools/hartlib/src") for p in Path(__file__).resolve().parents if (p / "tools/hartlib/src").is_dir()
][:1] or sys.exit(f"no tools/hartlib/src above {__file__}")
from hartlib import root  # noqa: E402

SCRIPT = root.REPO_ROOT / "tools/hosts/pi-os/rootfs/system/usr/local/sbin/wifi-watchdog"
BASH = shutil.which("bash") or "/bin/bash"


class WifiWatchdogSettings(unittest.TestCase):
    def setUp(self) -> None:
        holder = tempfile.TemporaryDirectory()
        self.addCleanup(holder.cleanup)
        self.tmp = Path(holder.name)
        self.bin = self.tmp / "bin"
        self.bin.mkdir()
        self.pings = self.tmp / "pings"
        self.up = self.tmp / "up"
        self.route = self.tmp / "route"
        self.stub("ping", f'for h; do :; done; echo "$h" >> "{self.pings}"; grep -qx "$h" "{self.up}" 2>/dev/null')
        self.stub("ip", f'cat "{self.route}" 2>/dev/null; exit 0')
        self.stub("logger", "exit 0")
        self.conf = self.tmp / "wifi-watchdog.conf"

    def stub(self, name: str, body: str) -> None:
        path = self.bin / name
        path.write_text(f"#!/bin/sh\n{body}\n", encoding="utf-8")
        path.chmod(0o755)

    def run_watchdog(self, calls: str, up: tuple[str, ...] = ()) -> tuple[str, list[str], str]:
        self.up.write_text("".join(f"{h}\n" for h in up), encoding="utf-8")
        program = f'source "{SCRIPT}"\nPATH="{self.bin}:/usr/bin:/bin"\n{calls}\n'
        env = {
            "PATH": f"{self.bin}:/usr/bin:/bin",
            "WIFI_WATCHDOG_CONF": str(self.conf),
            "WIFI_WATCHDOG_LOG": str(self.tmp / "log"),
        }
        done = subprocess.run([BASH, "-c", program], env=env, capture_output=True, text=True, timeout=30)
        self.assertEqual(done.returncode, 0, done.stderr)
        pinged = self.pings.read_text(encoding="utf-8").split() if self.pings.exists() else []
        events = self.tmp / "log/events.log"
        return done.stdout, pinged, events.read_text(encoding="utf-8") if events.exists() else ""

    def test_settings_file_gives_router_and_alternates(self) -> None:
        self.conf.write_text('# from hart.env\nGW=10.1.2.1\nALT="10.1.2.5 10.1.2.8"\n', encoding="utf-8")
        out, pinged, _ = self.run_watchdog('read_conf; echo "$GW|${ALT[*]}"; link_ok && echo up', up=("10.1.2.8",))
        self.assertEqual(out.splitlines(), ["10.1.2.1|10.1.2.5 10.1.2.8", "up"])
        self.assertEqual(pinged, ["10.1.2.1", "10.1.2.5", "10.1.2.8"])

    def test_a_stall_is_reported_when_nothing_answers(self) -> None:
        self.conf.write_text("GW=10.1.2.1\nALT=10.1.2.5\n", encoding="utf-8")
        out, pinged, _ = self.run_watchdog("read_conf; link_ok || echo stalled")
        self.assertEqual(out.strip(), "stalled")
        self.assertEqual(pinged, ["10.1.2.1", "10.1.2.5"])

    def test_no_settings_file_takes_the_default_route_and_skips_alternates(self) -> None:
        self.route.write_text("default via 10.1.2.1 proto dhcp metric 600\n", encoding="utf-8")
        out, pinged, events = self.run_watchdog('read_conf; link_ok || echo stalled; echo "$GW|$ROUTER|${#ALT[@]}"')
        self.assertEqual(out.splitlines(), ["stalled", "|10.1.2.1|0"])
        self.assertEqual(pinged, ["10.1.2.1"])
        self.assertIn("router 10.1.2.1 taken from the default route", events)

    def test_a_new_default_route_is_followed(self) -> None:
        self.route.write_text("default via 10.1.2.1 proto dhcp metric 600\n", encoding="utf-8")
        calls = (
            "read_conf; link_ok || echo stalled; link_ok || echo stalled\n"
            f'echo "default via 10.1.2.5 proto dhcp metric 600" > "{self.route}"\n'
            'link_ok && echo up; echo "$ROUTER"'
        )
        out, pinged, events = self.run_watchdog(calls, up=("10.1.2.5",))
        self.assertEqual(out.splitlines(), ["stalled", "stalled", "up", "10.1.2.5"])
        self.assertEqual(pinged, ["10.1.2.1", "10.1.2.1", "10.1.2.5"])
        self.assertEqual(events.count("router 10.1.2.1 taken from the default route"), 1, events)
        self.assertIn("router 10.1.2.5 taken from the default route", events)

    def test_no_router_known_never_reports_a_stall(self) -> None:
        out, pinged, events = self.run_watchdog("read_conf; link_ok && echo ok; link_ok && echo ok")
        self.assertEqual(out.splitlines(), ["ok", "ok"])
        self.assertEqual(pinged, [])
        self.assertEqual(events.count("stall checks skipped"), 1, events)

    def test_settings_are_read_not_run(self) -> None:
        marker = self.tmp / "ran"
        self.conf.write_text(f"GW=$(touch {marker})\ntouch {marker}\n", encoding="utf-8")
        self.run_watchdog("read_conf")
        self.assertFalse(marker.exists())


if __name__ == "__main__":
    unittest.main()
