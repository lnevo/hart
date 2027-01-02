"""Slice names off the sitemap: parked if git history has the page, a typo if not, archive/history/wiki/projects/loose-ends.md (LE-12b)."""

from __future__ import annotations

import subprocess
import sys
import tempfile
import unittest
from pathlib import Path
from typing import Any
from unittest import mock

sys.path[:0] = [
    str(p / "tools/hartlib/src") for p in Path(__file__).resolve().parents if (p / "tools/hartlib/src").is_dir()
][:1] or sys.exit(f"no tools/hartlib/src above {__file__}")
import hartlib.root  # noqa: E402

hartlib.root.use("www/scripts", "factory/agent")
import ux_measure  # noqa: E402
import ux_pages  # noqa: E402

SITEMAP = ["/", "/about/", "/crew/", "/crew/ck1.html"]
HISTORY = [*SITEMAP, "/guides/", "/guides/cats-ctc.html", "/docs/html/Old.html"]


def git(repo: Path, *args: str) -> None:
    subprocess.run(
        ["git", "-c", "user.email=t@example.invalid", "-c", "user.name=t", "-C", str(repo), *args],
        check=True,
        capture_output=True,
    )


class SitePaths(unittest.TestCase):
    def test_an_index_file_is_its_folder_and_other_pages_keep_their_name(self) -> None:
        self.assertEqual("/", ux_pages.site_path("www/index.html"))
        self.assertEqual("/guides/", ux_pages.site_path("www/guides/index.html"))
        self.assertEqual("/guides/cats-ctc.html", ux_pages.site_path("www/guides/cats-ctc.html"))

    def test_history_keeps_a_deleted_page_and_only_html_under_www(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            repo = Path(tmp)
            git(repo, "init", "-q")
            for rel in ("www/index.html", "www/guides/index.html", "www/guides/cats-ctc.html", "www/a.css", "b.html"):
                (repo / rel).parent.mkdir(parents=True, exist_ok=True)
                (repo / rel).write_text("x\n")
            git(repo, "add", ".")
            git(repo, "commit", "-q", "-m", "one")
            git(repo, "rm", "-q", "-r", "www/guides")
            git(repo, "commit", "-q", "-m", "park")
            self.assertEqual(["/", "/guides/", "/guides/cats-ctc.html"], ux_pages.site_history(repo, "HEAD"))

    def test_history_of_an_unknown_commit_fails(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            git(Path(tmp), "init", "-q")
            with self.assertRaisesRegex(ValueError, "git log nope"):
                ux_pages.site_history(Path(tmp), "nope")


class Parked(unittest.TestCase):
    def resolve(self, pages: str, aliases: dict[str, list[str]] | None = None) -> ux_pages.Resolved:
        return ux_pages.resolve([{"n": 1, "pages": pages}], SITEMAP, aliases or {}, HISTORY)

    def test_a_page_in_history_off_the_sitemap_is_parked(self) -> None:
        got = self.resolve("`/`, about, guides, /guides/ (the hub, cats-ctc)")
        self.assertEqual({1: ["/guides/hub", "/guides/cats-ctc", "guides"]}, got.parked)
        self.assertEqual({}, got.unresolved)
        self.assertEqual({1: ["/", "/about/"]}, got.live())

    def test_a_name_never_in_www_fails(self) -> None:
        got = self.resolve("about, abuot, /crew/ (the hub, ck2)")
        self.assertEqual({1: ["/crew/ck2", "abuot"]}, got.unresolved)
        with self.assertRaisesRegex(ValueError, "never a page in www/"):
            got.live()

    def test_an_alias_target_is_parked_or_a_typo_by_the_same_history(self) -> None:
        got = self.resolve("about, the standards", {"the standards": ["/docs/html/Old.html", "/docs/html/Nwe.html"]})
        self.assertEqual({1: ["/docs/html/Old.html"]}, got.parked)
        self.assertEqual({1: ["/docs/html/Nwe.html"]}, got.unresolved)

    def test_with_no_history_every_name_off_the_sitemap_fails(self) -> None:
        got = ux_pages.resolve([{"n": 1, "pages": "about, guides"}], SITEMAP, {})
        self.assertEqual({1: ["guides"]}, got.unresolved)
        with self.assertRaises(ValueError):
            got.live()


class RunResult(unittest.TestCase):
    def test_the_parked_names_are_in_the_run_result_and_the_json(self) -> None:
        args = ux_measure.argparse.Namespace(commit="HEAD", base="http://site", pages=None, workers=1, fresh=False)
        plan = ({1: ["/a/"]}, {2: ["/guides/", "/guides/cats-ctc"]})
        page: dict[str, Any] = {"error": "not measured in this test"}
        with tempfile.TemporaryDirectory() as tmp:
            with (
                mock.patch.object(ux_measure, "CACHE", Path(tmp)),
                mock.patch.object(ux_measure, "slice_plan", return_value=plan),
                mock.patch.object(ux_measure.ux_page_cache, "html_digests", return_value={"/a/": "s1"}),
                mock.patch.object(ux_measure, "measure", return_value={"/a/": page}),
                mock.patch.object(ux_measure, "check_links", return_value={"status": {}, "ids": {}}),
                mock.patch.object(ux_measure, "dark_pass", side_effect=lambda pages, *_: (pages, None)),
                mock.patch.object(ux_measure, "add_facts"),
            ):
                _, result = ux_measure.run(args, lambda m: None)
        self.assertEqual({"2": ["/guides/", "/guides/cats-ctc"]}, result["parked"])
        with mock.patch("builtins.print") as out:
            ux_measure.print_json(result)
        self.assertIn('"parked"', out.call_args.args[0])


if __name__ == "__main__":
    unittest.main()
