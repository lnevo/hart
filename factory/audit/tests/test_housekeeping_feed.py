"""housekeeping.refresh_feed and the feed file in the main checkout's fast-forward: archive/history/wiki/projects/test-cleanup.md, lane G."""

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
FEED = "www/admin/data/build-times.json"
git = T.git


class Feed(unittest.TestCase):
    base: Path
    repo: Path
    tree: Path

    def setUp(self) -> None:
        T.FastForward.setUp(cast(Any, self))

    def test_a_gitignored_feed_does_not_stop_the_fast_forward_and_is_rebuilt_after_it(self) -> None:
        other = self.base / "other"
        (other / ".gitignore").write_text(f"/{FEED}\n", encoding="utf-8")
        git("add", ".gitignore", cwd=other)
        git("-c", "user.name=t", "-c", "user.email=t@example.invalid", "commit", "-q", "-m", "ignore", cwd=other)
        git("push", "-q", "origin", "main", cwd=other)
        feed = self.repo / FEED
        feed.parent.mkdir(parents=True)
        feed.write_text("refreshed\n", encoding="utf-8")  # why: the feed as the last refresh left it
        self.assertEqual(
            HK.fast_forward_main(self.tree)[1], ["main checkout: fast-forwarded 3 commit(s) to origin/main"]
        )
        self.assertEqual(git("check-ignore", FEED, cwd=self.repo), FEED)
        self.assertEqual(feed.read_text(encoding="utf-8"), "refreshed\n")
        script = self.repo / "www/scripts/build_times_feed.py"
        script.parent.mkdir(parents=True, exist_ok=True)
        script.write_text("", encoding="utf-8")
        calls: list[list[str]] = []

        def run(args: list[str], cwd: object, timeout: float) -> subprocess.CompletedProcess[str]:
            calls.append(list(args))
            return HK.run_cmd(args, cwd, timeout) if args[0] == "git" else subprocess.CompletedProcess(args, 0, "", "")

        self.assertEqual(HK.refresh_feed(self.tree, run), ["build-times feed: refreshed and sent to the website"])
        self.assertEqual(calls[-2][1], str(script))
        self.assertEqual(calls[-1][1:], [str(self.repo / "www/scripts/deploy_hartrailroad.sh"), "--feed"])

        def unsent(args: list[str], cwd: object, timeout: float) -> subprocess.CompletedProcess[str]:
            return (
                subprocess.CompletedProcess(args, 1, "", "no login") if args[0] == "bash" else run(args, cwd, timeout)
            )

        self.assertEqual(
            HK.refresh_feed(self.tree, unsent), ["build-times feed: refreshed, not sent (exit 1: no login)"]
        )

    def test_a_feed_that_fails_is_one_line_and_never_raises_and_any_branch_refreshes(self) -> None:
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

        def run_sent(args: list[str], cwd: object, timeout: float) -> subprocess.CompletedProcess[str]:
            return subprocess.CompletedProcess(args, 0, "", "") if args[0] == "bash" else HK.run_cmd(args, cwd, timeout)

        git("checkout", "-q", "-b", "side", cwd=self.repo)
        (self.repo / "a.txt").write_text("edit\n", encoding="utf-8")  # why: the feed is gitignored, so neither stops it
        self.assertEqual(HK.refresh_feed(self.tree, run_sent), ["build-times feed: refreshed and sent to the website"])
