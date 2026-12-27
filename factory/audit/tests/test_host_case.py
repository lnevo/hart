"""factory/audit/tests/host_case.py (wiki/projects/code-sweep.md)."""

from __future__ import annotations

import os
import socket
import subprocess
import sys
import time
import unittest
from pathlib import Path
from unittest import mock

sys.path[:0] = [
    str(p / "tools/hartlib/src") for p in Path(__file__).resolve().parents if (p / "tools/hartlib/src").is_dir()
][:1] or sys.exit(f"no tools/hartlib/src above {__file__}")
import hartlib.root  # noqa: E402

hartlib.root.use("factory/audit/tests")
from host_case import HostTouched, host_call, new_york, no_host  # noqa: E402


class NoHost(unittest.TestCase):
    def test_ps_lsof_and_a_socket_raise_inside_the_block(self) -> None:
        for argv in (["ps", "-o", "lstart=", "-p", "1"], ["/usr/sbin/lsof", "-nP"], "ps -A"):
            with self.subTest(argv=argv), self.assertRaises(HostTouched), no_host():
                subprocess.run(argv, capture_output=True, check=False)
        with self.assertRaises(HostTouched), no_host():
            socket.create_connection(("127.0.0.1", 9))

    def test_a_caught_try_still_fails_at_the_end_of_the_block(self) -> None:
        with self.assertRaisesRegex(HostTouched, "the test read the host: ps"), no_host():
            try:
                subprocess.run(["ps", "-A"], capture_output=True, check=False)
            except HostTouched:
                pass

    def test_git_worktree_list_is_refused_unless_allowed_and_other_commands_run(self) -> None:
        self.assertEqual(host_call(["git", "-C", "/r", "worktree", "list", "--porcelain"], False), "git worktree list")
        self.assertIsNone(host_call(["git", "worktree", "list"], True))
        self.assertIsNone(host_call(["git", "log", "--format=%H list"], False))
        with no_host() as touched:
            done = subprocess.run([sys.executable, "-c", "print(1)"], capture_output=True, text=True, check=True)
        self.assertEqual((done.stdout, touched), ("1\n", []))


class NewYork(unittest.TestCase):
    def test_the_clock_is_new_york_s_in_the_test_and_the_host_s_after_it(self) -> None:
        self.addCleanup(time.tzset)
        for zone in ({"TZ": "Asia/Tokyo"}, {}):
            with self.subTest(zone=zone), mock.patch.dict(os.environ, zone):
                if not zone:
                    os.environ.pop("TZ", None)
                time.tzset()
                before, inner = (os.environ.get("TZ"), time.tzname), unittest.TestCase()
                new_york(inner)
                self.assertEqual(time.tzname, ("EST", "EDT"))
                inner.doCleanups()
                self.assertEqual((os.environ.get("TZ"), time.tzname), before)


if __name__ == "__main__":
    unittest.main()
