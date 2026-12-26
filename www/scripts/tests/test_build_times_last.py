"""The last build-times feed kept outside git (build_times_last.py): wiki/projects/timings.md."""

import os
import subprocess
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
import build_times_last as last  # noqa: E402

FEED = '{"series":[]}\n'


def git(repo: Path, *args: str) -> None:
    subprocess.run(
        ["git", "-C", str(repo), "-c", "user.name=t", "-c", "user.email=t@example.invalid", *args],
        check=True,
        capture_output=True,
    )


class Last(unittest.TestCase):
    def setUp(self) -> None:
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name)
        self.copy = self.root / "cache/last-feed.json"
        self.out = self.root / "www" / last.REL

    def write(self, path: Path, text: str, mtime: int) -> None:
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(text, encoding="utf-8")
        os.utime(path, (mtime, mtime))

    def test_keep_writes_the_copy_whole(self) -> None:
        last.keep('{"series":[]}\n', self.copy)
        self.assertEqual(self.copy.read_text(encoding="utf-8"), '{"series":[]}\n')
        self.assertEqual(sorted(p.name for p in self.copy.parent.iterdir()), ["last-feed.json"])

    def test_keep_uses_a_temp_file_of_its_own_and_leaves_none_behind(self) -> None:
        self.write(self.copy.with_name(self.copy.name + ".tmp"), "another build's temp", 1_000)
        last.keep(FEED, self.copy)
        self.assertEqual(self.copy.read_text(encoding="utf-8"), FEED)
        self.assertEqual(self.copy.stat().st_mode & 0o777, 0o644)
        names = sorted(p.name for p in self.copy.parent.iterdir())
        self.assertEqual(names, ["last-feed.json", "last-feed.json.tmp"])
        self.assertEqual(self.copy.with_name("last-feed.json.tmp").read_text(encoding="utf-8"), "another build's temp")

    def test_a_failed_write_leaves_the_old_file_and_no_temp(self) -> None:
        self.write(self.copy, FEED, 1_000)
        with mock.patch.object(last.os, "replace", side_effect=OSError("disk full")), self.assertRaises(OSError):
            last.write_whole(self.copy, "new")
        self.assertEqual(self.copy.read_text(encoding="utf-8"), FEED)
        self.assertEqual(sorted(p.name for p in self.copy.parent.iterdir()), ["last-feed.json"])

    def test_prior_skips_a_newer_file_that_is_not_a_feed(self) -> None:
        for text in ("{trunc", "[]", '{"series": 3}', ""):
            with self.subTest(text=text):
                self.write(self.out, text, 2_000)
                self.write(self.copy, FEED, 1_000)
                self.assertEqual(last.prior(self.out, self.root, self.copy), self.copy)

    def test_nothing_that_parses_seeds_the_copy_from_git(self) -> None:
        repo = self.committed_feed()
        self.write(self.out, "{trunc", 2_000)
        self.write(self.copy, "not json", 1_000)
        self.assertEqual(last.prior(self.out, repo, self.copy), self.copy)
        self.assertEqual(self.copy.read_text(encoding="utf-8"), '{"series":[1]}\n')

    def test_a_file_that_does_not_parse_with_no_git_feed_stops_the_build(self) -> None:
        repo = self.root / "repo"
        git(self.root, "init", "-q", str(repo))
        self.write(self.out, "{trunc", 2_000)
        with self.assertRaisesRegex(last.FeedError, "no build-times feed could be read from .*build-times.json"):
            last.prior(self.out, repo, self.copy)
        self.assertEqual(self.out.read_text(encoding="utf-8"), "{trunc")

    def test_prior_reads_the_later_written_of_the_out_file_and_the_copy(self) -> None:
        self.write(self.out, FEED, 2_000)
        self.write(self.copy, FEED, 1_000)
        self.assertEqual(last.prior(self.out, self.root, self.copy), self.out)
        os.utime(self.copy, (3_000, 3_000))  # why: a worktree's preview copy is older than the main build's kept copy
        self.assertEqual(last.prior(self.out, self.root, self.copy), self.copy)

    def test_prior_reads_the_copy_when_the_out_file_is_missing(self) -> None:
        self.write(self.copy, FEED, 1_000)
        self.assertEqual(last.prior(self.out, self.root, self.copy), self.copy)

    def committed_feed(self) -> Path:
        repo = self.root / "repo"
        feed = repo / last.TRACKED
        feed.parent.mkdir(parents=True)
        git(repo.parent, "init", "-q", str(repo))
        feed.write_text('{"series":[1]}\n', encoding="utf-8")
        git(repo, "add", last.TRACKED)
        git(repo, "commit", "-qm", "feed")
        git(repo, "rm", "-q", "--cached", last.TRACKED)
        git(repo, "commit", "-qm", "the feed leaves git")
        feed.unlink()  # why: a merge of that commit removes the file from the checkout
        return repo

    def test_with_no_file_and_no_copy_the_last_committed_feed_seeds_the_copy(self) -> None:
        repo = self.committed_feed()
        self.assertEqual(last.prior(repo / last.TRACKED, repo, self.copy), self.copy)
        self.assertEqual(self.copy.read_text(encoding="utf-8"), '{"series":[1]}\n')

    def test_with_nothing_anywhere_prior_names_a_missing_copy(self) -> None:
        repo = self.root / "repo"
        git(self.root, "init", "-q", str(repo))
        self.assertFalse(last.prior(self.out, repo, self.copy).exists())

    def test_place_copies_the_newest_feed_and_says_so(self) -> None:
        portal, dist = self.root / "www", self.root / "dist"
        self.write(self.copy, "copy", 1_000)
        self.assertIn("copied from", last.place(dist, portal, self.copy))
        self.assertEqual((dist / last.REL).read_text(encoding="utf-8"), "copy")
        self.write(self.out, "main", 2_000)
        last.place(dist, portal, self.copy)
        self.assertEqual((dist / last.REL).read_text(encoding="utf-8"), "main")
        self.assertIn("is the newest", last.place(portal, portal, self.copy))

    def test_place_with_no_feed_leaves_the_tree_alone(self) -> None:
        dist = self.root / "dist"
        self.assertIn("the site keeps its copy", last.place(dist, self.root / "www", self.copy))
        self.assertFalse((dist / last.REL).exists())


if __name__ == "__main__":
    unittest.main()
