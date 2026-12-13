"""UX slices follow the built sitemap, wiki/projects/loose-ends.md (lane LE-12)."""

from __future__ import annotations

import contextlib
import io
import sys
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

BASE = "http://127.0.0.1:8000"
# why: the built site after the /guides/ pages were parked (dee4cc30b): they are off the sitemap
SITEMAP = [
    "/",
    "/about/",
    "/crew/",
    "/crew/ck1.html",
    "/behind/",
    "/behind/agents.html",
    "/exam/answers.html",
    "/play/answers.html",
]
# why: git history of www/ still has the parked /guides/ pages (LE-12b)
HISTORY = [*SITEMAP, "/guides/", "/guides/cats-ctc.html"]
SLICES = [
    {"n": 1, "name": "hubs", "count": 3, "pages": "`/`, about, guides", "also": []},
    {"n": 2, "name": "guides", "count": 2, "pages": "/guides/ (the hub, cats-ctc)", "also": []},
    {"n": 3, "name": "crew", "count": 4, "pages": "/crew/ (the hub, ck1), /behind/ (the hub, agents)", "also": []},
]


class _Reply(io.BytesIO):
    def __enter__(self) -> _Reply:
        return self

    def __exit__(self, *exc: object) -> None:
        self.close()


def _sitemap(paths: list[str]) -> _Reply:
    locs = "".join(f"<url><loc>{BASE}{p}</loc></url>" for p in paths)
    return _Reply(f"<urlset>{locs}</urlset>".encode())


def run(slices: list[dict[str, Any]], paths: list[str] = SITEMAP) -> tuple[dict[int, list[str]], str]:
    err = io.StringIO()
    with (
        mock.patch.object(ux_measure.report_card_measures, "load", return_value={"ux": {"slices": slices}}),
        mock.patch.object(ux_measure.urllib.request, "urlopen", return_value=_sitemap(paths)),
        mock.patch.object(ux_measure.ux_pages, "site_history", return_value=HISTORY),
        contextlib.redirect_stderr(err),
    ):
        got = ux_measure.slice_pages("abc", BASE, {"aliases": {}})
    return got, err.getvalue()


class SlicesFollowTheSitemap(unittest.TestCase):
    def test_a_parked_page_is_reported_and_the_rest_of_its_slice_is_measured(self) -> None:
        got, err = run(SLICES)
        self.assertEqual(["/", "/about/"], got[1])
        self.assertIn("slice 1: parked, not on", err)
        self.assertIn("guides; the rest is measured", err)

    def test_a_slice_whose_pages_are_all_parked_drops_out(self) -> None:
        got, err = run(SLICES)
        self.assertEqual([1, 3], sorted(got))
        self.assertIn("slice 2: parked", err)
        self.assertIn("the whole slice drops out", err)
        self.assertEqual(["/behind/", "/behind/agents.html", "/crew/", "/crew/ck1.html"], got[3])

    def test_slices_all_on_the_sitemap_say_nothing(self) -> None:
        got, err = run([SLICES[2]])
        self.assertEqual({3: ["/behind/", "/behind/agents.html", "/crew/", "/crew/ck1.html"]}, got)
        self.assertEqual("", err)

    def test_a_name_on_two_pages_still_fails(self) -> None:
        with self.assertRaisesRegex(ux_measure.UxError, "more than one sitemap page"):
            run([{"n": 1, "name": "x", "count": 1, "pages": "answers", "also": []}])

    def test_a_misspelled_name_that_was_never_a_page_fails(self) -> None:
        with self.assertRaisesRegex(ux_measure.UxError, r"never a page in www/: \{1: \['abuot'\]\}"):
            run([{"n": 1, "name": "x", "count": 2, "pages": "`/`, abuot", "also": []}])

    def test_the_parked_names_come_back_per_slice(self) -> None:
        with (
            mock.patch.object(ux_measure.report_card_measures, "load", return_value={"ux": {"slices": SLICES}}),
            mock.patch.object(ux_measure.urllib.request, "urlopen", return_value=_sitemap(SITEMAP)),
            mock.patch.object(ux_measure.ux_pages, "site_history", return_value=HISTORY),
            contextlib.redirect_stderr(io.StringIO()),
        ):
            _, parked = ux_measure.slice_plan("abc", BASE, {"aliases": {}})
        self.assertEqual({1: ["guides"], 2: ["/guides/hub", "/guides/cats-ctc"]}, parked)

    def test_no_slice_page_on_the_sitemap_fails(self) -> None:
        with self.assertRaisesRegex(ux_measure.UxError, "no slice page is on the sitemap"):
            run(SLICES, paths=["/elsewhere/"])


if __name__ == "__main__":
    unittest.main()
