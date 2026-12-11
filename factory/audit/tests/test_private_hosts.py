"""No house LAN address or private mDNS host in tracked files outside archive/ (R26; docs/hosts/DEPLOY.md)."""

from __future__ import annotations

import re
import subprocess
import sys
import unittest
from pathlib import Path

sys.path[:0] = [
    str(p / "tools/hartlib/src") for p in Path(__file__).resolve().parents if (p / "tools/hartlib/src").is_dir()
][:1] or sys.exit(f"no tools/hartlib/src above {__file__}")
import hartlib.root  # noqa: E402

hartlib.root.use("www/scripts")
from prepare_github_pages import PRIVATE_ADDRESS, PUBLISHED_ADDRESSES  # noqa: E402

ROOT = hartlib.root.REPO_ROOT
PUBLIC_MDNS = {"rpi-jmri.local"}
MDNS_NAME = re.compile(r"(?<![\w.$-])([A-Za-z0-9][\w-]*\.local)(?![\w-]|\.\w|\s*\()", re.I)
CODE_SUFFIXES = {".py", ".js", ".mjs", ".ts"}

# why: fixtures list their made-up values; None (any value) only for this file
ALLOWED: dict[str, tuple[str, frozenset[str] | None]] = {
    "cats/scripts/tests/test_home_apps_host.py": (
        "made-up addresses for the home page's link rewrite",
        frozenset({"10.1.2.3", "10.1.2.5", "10.1.2.8"}),
    ),
    "factory/audit/tests/test_decisions.py": (
        "made-up addresses the decision text check must refuse",
        frozenset({"192.168.77.20", "10.9.8.5", "10.77.0.9", "172.20.3.4"}),
    ),
    "factory/audit/tests/test_guards.py": (
        "a made-up broker and Windows host for the operating-flag guard",
        frozenset({"10.1.2.3", "winbox.local"}),
    ),
    "factory/audit/tests/test_guards_operating_env.py": ("a made-up Windows host", frozenset({"fakewin.local"})),
    "factory/audit/tests/test_public_text.py": (
        "a made-up host the public-text check reads",
        frozenset({"host.local"}),
    ),
    "factory/audit/tests/test_remote_portal.py": (
        "a guest address in the remote dispatcher VPN range",
        frozenset({"10.99.0.17"}),
    ),
    "factory/audit/tests/test_private_hosts.py": ("this list and the test's made-up values", None),
    "tools/hosts/tests/test_pi_os_watchdog_settings.py": (
        "made-up router and alternate hosts for the Pi's watchdog settings",
        frozenset({"10.1.2.1", "10.1.2.5", "10.1.2.8"}),
    ),
    "tools/hosts/tests/test_sts_jmri_ops_settings.py": (
        "a made-up Pi address for the restore",
        frozenset({"10.1.2.3"}),
    ),
    "tools/hosts/tests/test_wifi_watchdog.py": (
        "made-up router and alternate hosts for the watchdog",
        frozenset({"10.1.2.1", "10.1.2.5", "10.1.2.8"}),
    ),
    "tools/hosts/tests/test_patch_windows_mqtt.py": (
        "made-up broker addresses and Windows host for the profile patch",
        frozenset({"10.1.2.3", "192.168.77.2", "winbox.local"}),
    ),
    "www/scripts/tests/test_prepare_pages_stages.py": (
        "made-up addresses the site build's scrubber must find",
        frozenset({"10.1.2.1", "10.1.2.3"}),
    ),
    "www/scripts/tests/test_wiring_json_check.py": (
        "a made-up node address the wiring page must scrub",
        frozenset({"10.1.2.3"}),
    ),
}


def in_code_text(line: str, start: int) -> bool:
    # why: in code, `n.local` outside a string or a comment is an attribute, not a host
    before = line[:start]
    return before.count('"') % 2 == 1 or before.count("'") % 2 == 1 or "#" in before or "//" in before


def private_values(rel: str, text: str) -> list[tuple[int, str]]:
    code = Path(rel).suffix in CODE_SUFFIXES
    found = []
    for n, line in enumerate(text.splitlines(), 1):
        found += [(n, a) for a in PRIVATE_ADDRESS.findall(line) if a not in PUBLISHED_ADDRESSES]
        for m in MDNS_NAME.finditer(line):
            if m.group(1).lower() not in PUBLIC_MDNS and (not code or in_code_text(line, m.start())):
                found.append((n, m.group(1)))
    return found


def tracked_files() -> list[str]:
    done = subprocess.run(["git", "-C", str(ROOT), "ls-files", "-z"], capture_output=True, text=True, check=True)
    return [p for p in done.stdout.split("\0") if p and not p.startswith("archive/")]


def problems(files: list[str], read=lambda rel: (ROOT / rel).read_bytes()) -> list[str]:
    out = []
    for rel in files:
        allowed = ALLOWED.get(rel, ("", frozenset()))[1]
        if allowed is None:
            continue
        try:
            data = read(rel)
        except (FileNotFoundError, IsADirectoryError):
            continue
        if b"\0" in data:
            continue
        try:
            text = data.decode("utf-8")
        except UnicodeDecodeError:
            continue
        out += [f"{rel}:{n}: {v}" for n, v in private_values(rel, text) if v not in allowed]
    return out


class PrivateHostsTest(unittest.TestCase):
    def test_no_lan_address_or_private_mdns_host_in_tracked_files(self) -> None:
        found = problems(tracked_files())
        self.assertEqual(found, [], "R26: move each value into tools/env/hart.env, or name the file in ALLOWED")

    def test_finds_private_addresses_and_hosts_outside_the_allowlist(self) -> None:
        files = {
            "a.sh": b"BROKER=10.200.0.9\nGW=172.20.1.1 # x\nNAS=192.168.1.4\nWIN=owner@box-1.local\n",
            "b.md": b"VPN 10.99.0.150 and http://RPi-JMRI.local:12080 are public; 100.64.1.1 is not private\n",
            "c.py": b'x = self.local\ny = threading.local()\nh = "user@winbox.local"  # ssh to box.local\n',
            "factory/audit/tests/test_guards.py": b'HOST = "10.1.2.3"\nOTHER = "10.1.2.4"\n',
            "jmri/layouts/hart/data/sts_jmri_ops_settings.json": b'{"url": "http://10.200.0.9:12080"}\n',
            "tools/hosts/pi-os/rootfs/system/usr/local/sbin/wifi-watchdog": b"GW=10.200.0.1\nALT=(10.200.0.36)\n",
            "e.bin": b"\0 10.200.0.9",
        }
        self.assertEqual(
            problems(list(files), read=files.__getitem__),
            [
                "a.sh:1: 10.200.0.9",
                "a.sh:2: 172.20.1.1",
                "a.sh:3: 192.168.1.4",
                "a.sh:4: box-1.local",
                "c.py:3: winbox.local",
                "c.py:3: box.local",
                "factory/audit/tests/test_guards.py:2: 10.1.2.4",
                "jmri/layouts/hart/data/sts_jmri_ops_settings.json:1: 10.200.0.9",
                "tools/hosts/pi-os/rootfs/system/usr/local/sbin/wifi-watchdog:1: 10.200.0.1",
                "tools/hosts/pi-os/rootfs/system/usr/local/sbin/wifi-watchdog:2: 10.200.0.36",
            ],
        )


if __name__ == "__main__":
    unittest.main()
