"""Chrome start of ux_cdp.py (lane CM-4): archive/history/wiki/projects/ux-eight.md."""

from __future__ import annotations

import contextlib
import io
import sys
import tempfile
import unittest
from pathlib import Path
from unittest import mock

sys.path[:0] = [
    str(p / "tools/hartlib/src") for p in Path(__file__).resolve().parents if (p / "tools/hartlib/src").is_dir()
][:1] or sys.exit(f"no tools/hartlib/src above {__file__}")
import hartlib.root  # noqa: E402

hartlib.root.use("www/scripts")
import ux_cdp  # noqa: E402


class FakeChrome(unittest.TestCase):
    # why: a shell script stands in for Chrome; each start appends a line to starts.txt so the retry is counted
    def setUp(self) -> None:
        self.dir = tempfile.TemporaryDirectory()
        self.root = Path(self.dir.name)
        self.starts = self.root / "starts.txt"

    def tearDown(self) -> None:
        self.dir.cleanup()

    def chrome(self, body: str) -> str:
        path = self.root / "chrome"
        path.write_text(f"#!/bin/sh\necho start >> '{self.starts}'\n{body}\n", encoding="utf-8")
        path.chmod(0o755)
        return str(path)

    def start(self, chrome: str, timeout: float) -> tuple[str, str]:
        log = io.StringIO()
        with contextlib.redirect_stderr(log), self.assertRaises(ux_cdp.CdpError) as caught:
            ux_cdp.Browser(chrome, timeout=timeout)
        return str(caught.exception), log.getvalue()

    def test_a_chrome_that_exits_is_named_with_its_code_and_last_stderr_lines(self) -> None:
        lines = "\n".join(f"echo 'line {i}' >&2" for i in range(12))
        msg, log = self.start(self.chrome(f"{lines}\necho 'shm: no space' >&2\nexit 3"), 5)
        self.assertIn("did not open its DevTools port: it exited with code 3; stderr: ", msg)
        self.assertTrue(msg.endswith("line 11 | shm: no space"), msg)
        self.assertNotIn("line 4 |", msg)
        self.assertEqual(2, len(self.starts.read_text().splitlines()))
        self.assertEqual(1, log.count("Chrome start flake, trying once more"))

    def test_a_chrome_that_never_writes_the_port_file_is_named_as_timed_out_and_stopped(self) -> None:
        msg, _ = self.start(self.chrome("echo 'waiting' >&2\nexec sleep 30"), 0.5)
        self.assertIn("it was still running after 0.5 s; stderr: waiting", msg)
        self.assertEqual(2, len(self.starts.read_text().splitlines()))

    def test_the_profile_with_the_stderr_file_is_removed_after_a_failed_start(self) -> None:
        made: list[str] = []
        real = tempfile.mkdtemp

        def mkdtemp(prefix: str) -> str:
            made.append(real(prefix=prefix, dir=self.root))
            return made[-1]

        with mock.patch.object(ux_cdp.tempfile, "mkdtemp", mkdtemp):
            self.start(self.chrome("exit 1"), 5)
        self.assertEqual(2, len(made))
        self.assertFalse(any(Path(p).exists() for p in made))

    def test_a_second_start_that_opens_the_port_is_used_after_one_flake_line(self) -> None:
        log = io.StringIO()
        launch = mock.Mock(side_effect=[ux_cdp.CdpError("x did not open its DevTools port"), ("9222", "/devtools/b")])
        with (
            mock.patch.object(ux_cdp.Browser, "_launch", launch),
            mock.patch.object(ux_cdp, "WebSocket") as ws,
            contextlib.redirect_stderr(log),
        ):
            ws.return_value.recv.side_effect = ux_cdp.CdpError("closed")
            ux_cdp.Browser("chrome", timeout=1)
        ws.assert_called_once_with("127.0.0.1", 9222, "/devtools/b")
        self.assertEqual(
            "ux_cdp: Chrome start flake, trying once more: x did not open its DevTools port\n", log.getvalue()
        )


class StartFailure(unittest.TestCase):
    def test_an_empty_stderr_is_said(self) -> None:
        self.assertEqual(
            "c did not open its DevTools port: it was still running after 30 s; stderr: empty",
            ux_cdp.start_failure("c", None, 30, "\n\n"),
        )


if __name__ == "__main__":
    unittest.main()
