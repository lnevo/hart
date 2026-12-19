"""housekeeping.refresh_feed and the feed file in the main checkout's fast-forward: wiki/projects/test-cleanup.md, lane G."""

from __future__ import annotations

import subprocess
import sys
import unittest
from pathlib import Path
from typing import Any, cast

sys.path[:0] = [
    str(p / "tools/hartlib/src") for p in Path(__file__).resolve().parents if (p / "tools/hartlib/src").is_dir()
][:1] or sys.exit(f"no tools/hartlib/src above {__file__}")
import hartlib.root  # noqa: E402

hartlib.root.use("factory/audit/tests")
import test_housekeeping as T  # noqa: E402

HK = T.HK
git = T.git


class Feed(unittest.TestCase):
    base: Path
    repo: Path
    tree: Path

    def setUp(self) -> None:
        T.FastForward.setUp(cast(Any, self))

    def test_a_refreshed_feed_does_not_stop_the_fast_forward_and_is_rebuilt_after_it(self) -> None:
        other = self.base / "other"
        feed = other / HK.FEED
        feed.parent.mkdir(parents=True)
        for text in ("old\n", "newer\n"):
            feed.write_text(text, encoding="utf-8")
            git("add", "-f", HK.FEED, cwd=other)
            git("-c", "user.name=t", "-c", "user.email=t@example.invalid", "commit", "-q", "-m", "feed", cwd=other)
            git("push", "-q", "origin", "main", cwd=other)
            if text == "old\n":
                git("fetch", "-q", "origin", cwd=self.repo)
                git("merge", "-q", "--ff-only", "origin/main", cwd=self.repo)
        (self.repo / HK.FEED).write_text("refreshed\n", encoding="utf-8")  # why: the feed as the last refresh left it
        self.assertEqual(
            HK.fast_forward_main(self.tree)[1], ["main checkout: fast-forwarded 1 commit(s) to origin/main"]
        )
        self.assertEqual((self.repo / HK.FEED).read_text(encoding="utf-8"), "newer\n")
        script = self.repo / "www/scripts/build_times_feed.py"
        script.parent.mkdir(parents=True, exist_ok=True)
        script.write_text("", encoding="utf-8")
        calls: list[list[str]] = []

        def run(args: list[str], cwd: object, timeout: float) -> subprocess.CompletedProcess[str]:
            calls.append(list(args))
            return HK.run_cmd(args, cwd, timeout) if args[0] == "git" else subprocess.CompletedProcess(args, 0, "", "")

        self.assertEqual(HK.refresh_feed(self.tree, run), ["build-times feed: refreshed in the main checkout"])
        self.assertEqual(calls[-1][1], str(script))

    def test_a_feed_that_fails_or_a_checkout_that_is_not_clean_main_is_one_line_and_never_raises(self) -> None:
        script = self.repo / "www/scripts/build_times_feed.py"
        script.parent.mkdir(parents=True, exist_ok=True)
        script.write_text("", encoding="utf-8")

        def broken(args: list[str], cwd: object, timeout: float) -> subprocess.CompletedProcess[str]:
            if args[0] == "git":
                return HK.run_cmd(args, cwd, timeout)
            return subprocess.CompletedProcess(args, 3, "", "no gh")

        self.assertEqual(HK.refresh_feed(self.tree, broken), ["build-times feed: not refreshed (exit 3: no gh)"])

        def raises(args: list[str], cwd: object, timeout: float) -> subprocess.CompletedProcess[str]:
            raise subprocess.TimeoutExpired(args, timeout)

        self.assertTrue(
            HK.refresh_feed(self.tree, raises)[0].startswith("build-times feed: not refreshed (TimeoutExpired")
        )
        git("checkout", "-q", "-b", "side", cwd=self.repo)
        self.assertEqual(HK.refresh_feed(self.tree), ["build-times feed: not refreshed: on side, not main"])
