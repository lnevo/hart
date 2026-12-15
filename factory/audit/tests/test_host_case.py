"""factory/audit/tests/host_case.py (wiki/projects/code-sweep.md)."""

from __future__ import annotations

import socket
import subprocess
import sys
import unittest
from pathlib import Path

sys.path[:0] = [
    str(p / "tools/hartlib/src") for p in Path(__file__).resolve().parents if (p / "tools/hartlib/src").is_dir()
][:1] or sys.exit(f"no tools/hartlib/src above {__file__}")
import hartlib.root  # noqa: E402

hartlib.root.use("factory/audit/tests")
from host_case import HostTouched, fake_scan, host_call, no_host  # noqa: E402
from worktrees_case import WT  # noqa: E402  (loads worktrees.py, which imports worktree_busy)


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

    def test_fake_scan_replaces_the_process_scan(self) -> None:
        fake_scan(self, [(7, "/w/x/sub")])
        with no_host():
            busy = WT.Busy.scan()
            self.assertIn("process 7", busy.why("/w/x") or "")


if __name__ == "__main__":
    unittest.main()
