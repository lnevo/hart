"""No private mDNS host in tracked files outside archive/ (R4; docs/hosts/DEPLOY.md)."""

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

ROOT = hartlib.root.REPO_ROOT
PUBLIC_MDNS = {"rpi-jmri.local"}
MDNS_NAME = re.compile(r"(?<![\w.$-])([A-Za-z0-9][\w-]*\.local)(?![\w-]|\.\w|\s*\()", re.I)
CODE_SUFFIXES = {".py", ".js", ".mjs", ".ts"}

# why: fixtures list their made-up values; None (any value) only for this file
ALLOWED: dict[str, tuple[str, frozenset[str] | None]] = {
    "factory/audit/tests/test_guards.py": (
        "a made-up Windows host for the operating-flag guard",
        frozenset({"winbox.local"}),
    ),
    "factory/audit/tests/test_guards_operating_env.py": ("a made-up Windows host", frozenset({"fakewin.local"})),
    "factory/audit/tests/test_public_text.py": (
        "a made-up host the public-text check reads",
        frozenset({"host.local"}),
    ),
    "factory/audit/tests/test_private_hosts.py": ("this list and the test's made-up values", None),
    "tools/hosts/tests/test_patch_windows_mqtt.py": (
        "a made-up Windows host for the profile patch",
        frozenset({"winbox.local"}),
    ),
}


def in_code_text(line: str, start: int) -> bool:
    # why: in code, `n.local` outside a string or a comment is an attribute, not a host
    before = line[:start]
    return before.count('"') % 2 == 1 or before.count("'") % 2 == 1 or "#" in before or "//" in before


def private_values(rel: str, text: str) -> list[tuple[int, str]]:
    code = Path(rel).suffix in CODE_SUFFIXES
    found: list[tuple[int, str]] = []
    # why: most files hold none, and every match needs this in the whole text
    if ".local" not in text.lower():
        return found
    for n, line in enumerate(text.splitlines(), 1):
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
    def test_no_private_mdns_host_in_tracked_files(self) -> None:
        found = problems(tracked_files())
        self.assertEqual(found, [], "R4: move each value into tools/env/hart.env, or name the file in ALLOWED")

    def test_finds_private_hosts_outside_the_allowlist(self) -> None:
        files = {
            "a.sh": b"BROKER=10.200.0.9\nWIN=owner@box-1.local\n",
            "b.md": b"http://RPi-JMRI.local:12080 is public\n",
            "c.py": b'x = self.local\ny = threading.local()\nh = "user@winbox.local"  # ssh to box.local\n',
            "factory/audit/tests/test_guards.py": b'HOST = "winbox.local"\nOTHER = "box-2.local"\n',
            "e.bin": b"\0 box-1.local",
        }
        self.assertEqual(
            problems(list(files), read=files.__getitem__),
            [
                "a.sh:2: box-1.local",
                "c.py:3: winbox.local",
                "c.py:3: box.local",
                "factory/audit/tests/test_guards.py:2: box-2.local",
            ],
        )


if __name__ == "__main__":
    unittest.main()
