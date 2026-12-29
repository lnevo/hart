"""Scripted UX scoring on fixture pages, wiki/projects/ux-eight.md (lane U-L0)."""

from __future__ import annotations

import argparse
import atexit
import contextlib
import copy
import functools
import http.server
import sys
import tempfile
import threading
import unittest
from pathlib import Path
from typing import Any
from unittest import mock

sys.path[:0] = [
    str(p / "tools/hartlib/src") for p in Path(__file__).resolve().parents if (p / "tools/hartlib/src").is_dir()
][:1] or sys.exit(f"no tools/hartlib/src above {__file__}")
import hartlib.root  # noqa: E402

hartlib.root.use("www/scripts", "factory/agent")
import ux_cdp  # noqa: E402
import ux_contrast  # noqa: E402
import ux_facts  # noqa: E402
import ux_measure  # noqa: E402
import ux_pages  # noqa: E402
import ux_remote  # noqa: E402

RUBRIC = ux_measure.load_rubric()
HEAD = '<meta charset="utf-8"><meta name="viewport" content="width=device-width, initial-scale=1"><style>body{margin:0;font:16px/1.5 sans-serif}</style>'


def page(body: str, head: str = "") -> str:
    return f'<!doctype html><html lang="en"><head>{HEAD}{head}</head><body>{body}</body></html>'


LINKS = "".join(f'<li><a href="/p{i}">Page number {i}</a></li>' for i in range(6))
H2S = "".join(f'<h2 id="s{i}">Section {i}</h2><p>Text.</p>' for i in range(4))
FIXTURES = {
    "nav-none.html": page(f"<main>{H2S}</main>"),
    "nav-jump.html": page(
        f'<main><nav class="jump" aria-label="On this page"><a href="#s0">S0</a> <a href="#s1">S1</a></nav>{H2S}</main>'
    ),
    "nav-classname.html": page(
        f'<main><div class="jumpstart"><a href="#s0">S0</a> <a href="#s1">S1</a></div>{H2S}</main>'
    ),
    "nav-hidden.html": page(
        f'<main><nav class="jump" aria-label="On this page" hidden><a href="#s0">S0</a><a href="#s1">S1</a></nav>{H2S}</main>'
    ),
    # why: ops.css sets html{scroll-behavior:smooth}; the sticky header's logo is dark on a light bar (UA-8)
    "smooth.html": page(
        "<style>html{scroll-behavior:smooth}header{position:sticky;top:0;background:#f3f6f8;padding:8px 16px}"
        ".brand{color:#0a3d4a;font-size:27px;text-decoration:none}section{height:500px;background:#223;color:#fff}</style>"
        '<header><a class="brand" href="/">Logo</a></header><main>'
        + "".join(f'<section><h2>Part {i}</h2><a href="/p{i}">Link {i}</a></section>' for i in range(14))
        + "</main>"
    ),
    "wide.html": page('<main><div style="width:600px">wide</div></main>'),
    "narrow.html": page("<main><p>fits</p></main>"),
    # why: the dense list grows each 24 px link to 40 px with padding and an equal negative margin, so neighbours overlap
    "dense.html": page(
        "<style>ul{list-style:none;margin:40px 0;padding:0}a{display:block;width:200px;line-height:24px;"
        f"padding:8px 0;margin:-8px 0}}</style><main><ul>{LINKS}</ul></main>"
    ),
    "spaced.html": page(
        "<style>ul{list-style:none;margin:0;padding:0}a{display:block;width:200px;line-height:40px}</style>"
        f"<main><ul>{LINKS}</ul></main>"
    ),
    "covered.html": page(
        '<main style="position:relative"><button style="width:48px;height:48px">Go</button>'
        '<div style="position:absolute;inset:0;background:#fff8"></div></main>'
    ),
    "running.html": page(
        "<style>.sr{position:absolute;width:1px;height:1px;overflow:hidden;clip:rect(0 0 0 0)}"
        ".skip{position:absolute;top:-3rem;left:0;padding:12px}</style>"
        '<a class="skip" href="#m">Skip to content</a><main id="m"><p>This sentence carries plenty of words around '
        '<a href="/in">a link</a> so it is running text.</p><a class="sr" href="/sr">hidden</a>'
        '<ul><li><a href="/alone" style="display:inline-block;width:60px;height:44px">Alone</a></li></ul></main>'
    ),
    "wrapped.html": page(
        '<main><ul style="width:140px;list-style:none;padding:0"><li><a href="/w" style="line-height:44px">'
        "A long link that wraps onto lines</a></li></ul></main>"
    ),
    "keyboard.html": page(
        '<main><div id="bare" style="overflow-x:auto;width:200px"><div style="width:900px">wide</div></div>'
        '<div id="ok" tabindex="0" style="overflow-x:auto;width:200px"><div style="width:900px">wide</div></div>'
        '<div role="tablist" id="tl"><span role="tab" tabindex="-1">A</span><span role="tab" tabindex="-1">B</span></div>'
        "</main>"
    ),
    "clarity-loading.html": page(
        "<main><h1>Sheets</h1><p>" + "A lede about the sheets. " * 20 + "</p><p>This page needs JavaScript.</p>"
        "<p>Loading…</p><script>document.querySelector('main').append('x'.repeat(2000))</script></main>"
    ),
    "clarity-noscript.html": page(
        "<main><h1>Sheets</h1><p>This page needs JavaScript.</p><noscript><p>"
        + "The full table as text. " * 60
        + "</p></noscript></main>"
    ),
    "clarity-thin.html": page("<main><h1>Map</h1><p>A short line.</p></main>"),
    "h1-noscript.html": page(
        "<main><h1>One</h1><noscript><h1>Two</h1></noscript></main>",
        '<meta name="description" content="d"><link rel="canonical" href="/x">',
    ),
    "consistent.html": page(
        "<main><h1>One</h1></main>", '<meta name="description" content="d"><link rel="canonical" href="/x">'
    ),
    # why: like /plants/, buttons drawn after load and a hidden panel make an early or loose count drift
    "plants.html": page(
        '<main><div role="tablist"><button role="tab" tabindex="0" style="width:120px;height:44px">Plants</button>'
        '<button role="tab" tabindex="-1" style="width:120px;height:44px">Lines</button></div>'
        '<section id="a"><div class="year-pick"></div></section><section hidden><a href="/h">Hidden</a></section>'
        "<script>setTimeout(() => { const pick = document.querySelector('.year-pick');"
        " for (let y = 1900; y < 1912; y++) { const b = document.createElement('button'); b.textContent = y;"
        " b.style.cssText = 'width:52px;height:28px;margin:2px'; pick.append(b) } }, 300)</script></main>"
    ),
    # why: Chrome gives links in a closed details a box; only the summaries and the open details are seen
    "details.html": page(
        "<style>summary,a{display:block;height:44px;width:200px}</style><main>"
        '<details><summary>More</summary><a href="/in">In</a><details><summary>Inner</summary></details></details>'
        '<details open><summary>Open</summary><a href="/shown">Shown</a></details>'
        '<a href="/none" style="display:none">None</a><a href="/vis" style="visibility:hidden">Vis</a>'
        '<a href="/zero" style="height:0;width:0;overflow:hidden">Zero</a></main>'
    ),
    # why: the reversed list makes the probe scroll up the page, which leaves targets under the sticky header
    "sticky.html": page(
        '<header style="position:sticky;top:0;height:56px;background:#fff"><a href="/" '
        'style="display:inline-block;width:48px;height:48px">H</a></header><main><ul style="display:flex;'
        'flex-direction:column-reverse;list-style:none;margin:0;padding:0">'
        + "".join(
            f'<li><a href="/s{i}" style="display:block;width:200px;height:44px;margin:12px 0">S{i}</a></li>'
            for i in range(30)
        )
        + "</ul></main>"
    ),
    "fixed.html": page(
        '<header style="position:fixed;top:0;left:0;right:0;height:56px;background:#fff"><a href="/" '
        'style="display:inline-block;width:48px;height:48px">H</a></header><main><a href="/under" '
        'style="display:block;width:200px;height:44px">Under</a><div style="height:2000px"></div></main>'
    ),
    "a11y.html": page('<main><h1>Pic</h1><img src="/none.png" width="40" height="40"></main>'),
}


@functools.cache
def chrome() -> ux_cdp.Browser:
    # why: one Chrome for every test file of the process (factory/check.sh's "unit-portal tiny" job)
    browser = ux_cdp.Browser()
    atexit.register(browser.close)
    return browser


def shared_chrome() -> Any:
    # why: code under test that opens its own `with ux_cdp.Browser()` gets the one Chrome and leaves it running
    return mock.patch.object(ux_cdp, "Browser", return_value=contextlib.nullcontext(chrome()))


class Quiet(http.server.SimpleHTTPRequestHandler):
    def log_message(self, *args: Any) -> None:
        pass


def chrome_found() -> bool:
    try:
        ux_cdp.find_chrome()
    except (ux_cdp.CdpError, OSError):
        return False
    return True


class Rules(unittest.TestCase):
    def test_a_ladder_step_holds_its_limit(self) -> None:
        steps = RUBRIC["ladders"]["pages"]
        self.assertEqual(10, ux_measure.ladder(steps, 0))
        self.assertEqual(9.5, ux_measure.ladder(steps, 100 / 98))
        self.assertEqual(8, ux_measure.ladder(steps, 10))
        self.assertEqual(7.5, ux_measure.ladder(steps, 10.2))
        self.assertEqual(2, ux_measure.ladder(steps, 100))

    def test_every_area_has_a_name_a_ladder_and_a_reason(self) -> None:
        for key in ux_measure.AREAS:
            spec = RUBRIC["areas"][key]
            self.assertIn(spec["ladder"], RUBRIC["ladders"])
            self.assertTrue(spec["why"].strip(), key)
        for steps in (RUBRIC["ladders"]["pages"], RUBRIC["ladders"]["targets"]):
            self.assertEqual(sorted(steps), steps)
            self.assertEqual(sorted((s for _, s in steps), reverse=True), [s for _, s in steps])
            self.assertTrue(all(s * 2 == int(s * 2) for _, s in steps))

    def page_data(self, **over: Any) -> dict[str, Any]:
        d: dict[str, Any] = {
            "status": 200,
            "weight": {"arrival": 100_000, "after_scroll": 200_000},
            "bad_requests": [],
            "layout": {"scroll_width": 375},
            "nav": {"h2": 2, "jump": False},
            "links": {"links": [], "ids": []},
            "consistency": {"description": True, "viewport": True, "lang": True, "canonical": True, "h1": 1},
            "keyboard": {"fails": []},
            "keyboard_desktop": {"fails": []},
            "taps": {"targets": 10, "fails": []},
            "axe": {"375": {"violations": [], "contrast_incomplete": {}}},
            "clarity": {"chars": 900, "rest_chars": 900, "placeholders": [], "h1": 1},
        }
        for k, v in over.items():
            d[k] = {**d[k], **v} if isinstance(d.get(k), dict) and isinstance(v, dict) else v
        return d

    def faults(self, d: dict[str, Any], status: dict[str, int] | None = None, ids: dict | None = None) -> dict:
        return ux_measure.faults("/p/", d, {"status": status or {}, "ids": ids or {}}, RUBRIC)

    def test_the_sign_in_probe_401_is_exempt_under_ux4_only_for_its_own_origin_and_paths(self) -> None:
        site = "https://h.example/"
        probe, home = site + "oauth2/userinfo", site + "_home"
        ux4, ux3 = ux_measure.rubric_for("ux-4"), ux_measure.rubric_for("ux-3")
        self.assertEqual("ux-4", ux4["version"])
        self.assertNotIn("exempt_requests", ux3)

        def links(bad: list[list[Any]], rubric: dict[str, Any]) -> list[str]:
            d = self.page_data(bad_requests=bad, origin=["https", "h.example"])
            return ux_measure.faults("/p/", d, {"status": {}, "ids": {}}, rubric)["links"]

        self.assertEqual([], links([[probe, 401], [home, 401]], ux4))
        self.assertEqual([f"403 {probe}"], links([[probe, 403]], ux4))
        self.assertEqual([f"404 {home}"], links([[home, 404]], ux4))
        self.assertEqual([f"401 {site}api"], links([[site + "api", 401]], ux4))
        other = "https://other.example/oauth2/userinfo"
        self.assertEqual([f"401 {other}"], links([[other, 401]], ux4))
        self.assertEqual([f"401 {probe}", f"401 {home}"], links([[probe, 401], [home, 401]], ux3))
        d = self.page_data(bad_requests=[[probe, 401]])
        self.assertEqual([f"401 {probe}"], ux_measure.faults("/p/", d, {"status": {}, "ids": {}}, ux4)["links"])

    def test_a_clean_page_has_no_fault(self) -> None:
        self.assertEqual({k: [] for k in ux_measure.AREAS}, self.faults(self.page_data()))

    def test_top_and_a_bare_hash_are_kept_and_a_missing_id_fails_navigation(self) -> None:
        url = "https://x/a/"
        links = [{"url": url, "fragment": f, "same": True} for f in ("top", "TOP", "Top", "", "here", "gone")]
        d = self.page_data(links={"links": links, "ids": []})
        got = self.faults(d, {url: 200}, {url: {"here"}})
        self.assertEqual(["no id for https://x/a/#gone"], got["navigation"])
        self.assertEqual([], got["links"])

    def test_a_broken_target_fails_navigation_and_links(self) -> None:
        d = self.page_data(links={"links": [{"url": "https://x/b/", "fragment": "", "same": False}], "ids": []})
        got = self.faults(d, {"https://x/b/": 404})
        self.assertEqual(["broken link https://x/b/"], got["navigation"])
        self.assertEqual(["broken link https://x/b/"], got["links"])

    def test_a_target_not_reached_is_neither_broken_nor_missing_an_id(self) -> None:
        links = [
            {"url": "https://x/b/", "fragment": "", "same": False},
            {"url": "https://x/c/", "fragment": "s", "same": False},
        ]
        d = self.page_data(links={"links": links, "ids": []})
        got = self.faults(d, {"https://x/b/": 0, "https://x/c/": 200}, {"https://x/c/": None})
        self.assertEqual([], got["navigation"])
        self.assertEqual([], got["links"])

    def test_a_broken_target_with_a_fragment_is_one_broken_link_not_a_missing_id(self) -> None:
        url = "https://x/gone.html"
        d = self.page_data(links={"links": [{"url": url, "fragment": "sec", "same": True}], "ids": []})
        got = self.faults(d, {url: 404}, {url: set()})
        self.assertEqual([f"broken link {url}"], got["navigation"])
        self.assertEqual([f"broken link {url}"], got["links"])

    def test_four_h2s_need_a_jump_list(self) -> None:
        self.assertEqual(["4 h2s and no jump list"], self.faults(self.page_data(nav={"h2": 4}))["navigation"])
        self.assertEqual([], self.faults(self.page_data(nav={"h2": 4, "jump": True}))["navigation"])

    def test_weight_counts_after_scroll_and_twice_past_the_heavy_line(self) -> None:
        self.assertEqual(
            [], self.faults(self.page_data(weight={"arrival": 900_000, "after_scroll": 499_000}))["weight"]
        )
        one = self.faults(self.page_data(weight={"arrival": 100_000, "after_scroll": 600_000}))["weight"]
        self.assertEqual(["600 KB after scroll (100 KB on arrival)"], one)
        self.assertEqual(2, len(self.faults(self.page_data(weight={"after_scroll": 2_500_000}))["weight"]))

    def test_a_placeholder_page_needs_more_text(self) -> None:
        loading = {"chars": 700, "rest_chars": 650, "placeholders": ["Loading…"], "h1": 1}
        self.assertEqual(
            ["650 characters with JS off beside 'Loading…'"], self.faults(self.page_data(clarity=loading))["clarity"]
        )
        self.assertEqual([], self.faults(self.page_data(clarity={"rest_chars": 650}))["clarity"])
        self.assertEqual(1, len(self.faults(self.page_data(clarity={"rest_chars": 399}))["clarity"]))

    def test_a_second_h1_without_script_fails_consistency(self) -> None:
        got = self.faults(self.page_data(clarity={"h1": 2}, consistency={"canonical": False}))["consistency"]
        self.assertEqual(["canonical", "1 h1 with JS, 2 without"], got)

    def test_a_page_not_measured_fails_every_area(self) -> None:
        got = self.faults({"error": "no load event"})
        self.assertTrue(all(v == ["not measured: no load event"] for v in got.values()))

    def test_mobile_scores_the_share_of_targets_and_weight_the_share_of_pages(self) -> None:
        bad = [{"target": "a", "w": 30, "h": 20, "small": True, "covered": False, "overlaps": False}]
        pages = {
            "/a/": self.page_data(taps={"targets": 100, "fails": bad * 4}),
            "/b/": self.page_data(taps={"targets": 100, "fails": []}, weight={"after_scroll": 2_500_000}),
        }
        got = {a["key"]: a for a in ux_measure.score(pages, {"status": {}, "ids": {}}, RUBRIC)["areas"]}
        self.assertEqual(2.0, got["mobile"]["share"])
        self.assertEqual(8.5, got["mobile"]["score"])
        self.assertEqual(100.0, got["weight"]["share"])
        self.assertEqual(0, got["layout"]["share"])
        self.assertIn("4 of 200 tap targets fail on 1 of 2 pages", got["mobile"]["measured"])


class Runs(unittest.TestCase):
    def args(self, fresh: bool = False) -> Any:
        return ux_measure.argparse.Namespace(
            commit="HEAD", base="http://site", pages=["/a/"], workers=1, fresh=fresh, rubric="ux-1"
        )

    def test_the_card_rubric_ux6_is_the_default_and_ux1_to_ux3_still_run(self) -> None:
        self.assertEqual("ux-6", ux_measure.DEFAULT)
        with (
            mock.patch.object(
                ux_measure,
                "run",
                return_value=(None, {"areas": [], "errors": {}, "mean_of_eight": 0, "contrast_incomplete": {}}),
            ) as run,
            mock.patch("sys.stdout"),
        ):
            ux_measure.main(["--pages", "/a/"])
            for old in ("ux-1", "ux-2", "ux-3"):
                ux_measure.main(["--pages", "/a/", "--rubric", old])
        self.assertEqual(["ux-6", "ux-1", "ux-2", "ux-3"], [c.args[0].rubric for c in run.call_args_list])
        for old in ("ux-1", "ux-2", "ux-3", "ux-4", "ux-5", "ux-6"):
            self.assertEqual(old, ux_measure.rubric_for(old)["version"])

    def run_with(
        self, pages: dict, status: dict[str, int], site: str | None = "s1", external: dict | None = None
    ) -> tuple[Any, dict, list[Path]]:
        linked = {"status": status, "ids": {}} | ({"external": external} if external is not None else {})
        with tempfile.TemporaryDirectory() as tmp:
            with (
                mock.patch.object(ux_measure, "CACHE", Path(tmp)),
                mock.patch.object(ux_measure.ux_page_cache, "html_digests", return_value={"/a/": site}),
                mock.patch.object(ux_measure, "measure", return_value=pages),
                mock.patch.object(ux_measure, "check_links", return_value=linked),
            ):
                path, result = ux_measure.run(self.args(), lambda m: None)
            return path, result, sorted(Path(tmp).glob("*.json"))

    def test_a_page_not_measured_is_not_cached(self) -> None:
        path, result, files = self.run_with({"/a/": {"error": "no load event"}}, {})
        self.assertIsNone(path)
        self.assertEqual({"/a/": "no load event"}, result["errors"])
        self.assertEqual([], files)

    def test_a_link_not_reached_is_not_cached(self) -> None:
        path, result, files = self.run_with({"/a/": Rules().page_data()}, {"http://site/b/": 0})
        self.assertIsNone(path)
        self.assertEqual(["http://site/b/"], result["unreached"])
        self.assertEqual([], files)

    def test_a_target_whose_ids_were_not_read_is_unreached(self) -> None:
        linked = {"status": {"http://site/b/": 200}, "ids": {"http://site/b/": None, "http://site/a/": set()}}
        self.assertEqual(["http://site/b/"], ux_measure.unreached(linked))

    def test_a_full_run_is_cached(self) -> None:
        path, result, files = self.run_with({"/a/": Rules().page_data()}, {"http://site/b/": 200})
        self.assertIsNotNone(path)
        self.assertEqual([path], files)
        self.assertEqual({}, result["errors"])

    def test_a_silent_public_external_link_is_not_cached(self) -> None:
        external = {"https://www.opsig.org/": [0, 0]}
        path, _, files = self.run_with({"/a/": Rules().page_data()}, {"http://site/b/": 200}, external=external)
        self.assertIsNone(path)
        self.assertEqual([], files)

    def test_a_silent_dot_local_external_link_is_cached(self) -> None:
        external = {"http://rpi-jmri.local:12080/web/speedmatch/": [0, 0], "https://www.opsig.org/": [200, 0]}
        path, _, files = self.run_with({"/a/": Rules().page_data()}, {"http://site/b/": 200}, external=external)
        self.assertIsNotNone(path)
        self.assertEqual([path], files)

    def test_a_site_whose_pages_were_not_read_is_not_cached(self) -> None:
        path, _, files = self.run_with({"/a/": Rules().page_data()}, {"http://site/b/": 200}, site=None)
        self.assertIsNone(path)
        self.assertEqual([], files)

    def test_a_deploy_measures_again_and_a_cache_hit_checks_links_again(self) -> None:
        good = Rules().page_data(links={"links": [{"url": "http://site/b/", "fragment": "", "same": True}], "ids": []})
        with tempfile.TemporaryDirectory() as tmp:
            calls: list[tuple[str, int]] = []

            def go(site: str, status: int) -> dict[str, Any]:
                with (
                    mock.patch.object(ux_measure, "CACHE", Path(tmp)),
                    mock.patch.object(ux_measure.ux_page_cache, "html_digests", return_value={"/a/": site}),
                    mock.patch.object(ux_measure, "measure", return_value={"/a/": good}) as m,
                    mock.patch.object(
                        ux_measure, "check_links", return_value={"status": {"http://site/b/": status}, "ids": {}}
                    ) as c,
                ):
                    _, result = ux_measure.run(self.args(), lambda m: None)
                calls.append((site, m.call_count + 10 * c.call_count))
                return result

            go("before", 200)
            hit = go("before", 404)
            go("after", 200)
            self.assertEqual([("before", 11), ("before", 10), ("after", 11)], calls)
            self.assertEqual(["broken link http://site/b/"], hit["pages"]["/a/"]["faults"]["links"])

    def test_a_404_link_with_a_fragment_scores_as_broken_is_reached_and_not_loaded(self) -> None:
        links = [{"url": "http://site/gone.html", "fragment": "sec", "same": True}]
        pages = {"/a/": Rules().page_data(links={"links": links, "ids": []})}
        with (
            mock.patch.object(ux_measure, "head", return_value=404),
            mock.patch.object(ux_measure, "render", return_value={}) as r,
        ):
            linked = ux_measure.check_links(pages, "http://site", 2, RUBRIC["run"])
        self.assertEqual([[], []], [c.args[0] for c in r.call_args_list])
        self.assertEqual([], ux_measure.unreached(linked))
        got = ux_measure.faults("/a/", pages["/a/"], linked, RUBRIC)
        self.assertEqual(["broken link http://site/gone.html"], got["links"])
        self.assertEqual(["broken link http://site/gone.html"], got["navigation"])

    def test_a_page_not_measured_exits_2(self) -> None:
        for errors, code in (({"/a/": "no load event"}, 2), ({}, 0)):
            result = {
                "areas": [],
                "mean_of_eight": 0,
                "contrast_incomplete": {},
                "errors": errors,
                "unreached": [],
            }
            with self.subTest(errors=errors), mock.patch.object(ux_measure, "run", return_value=(None, result)):
                with mock.patch("sys.stdout"), mock.patch("sys.stderr"):
                    self.assertEqual(code, ux_measure.main(["--pages", "/a/"]))

    def test_a_link_not_reached_exits_2(self) -> None:
        for gone, code in ((["http://site/b/"], 2), ([], 0)):
            result = {"areas": [], "mean_of_eight": 0, "contrast_incomplete": {}, "errors": {}, "unreached": gone}
            with self.subTest(gone=gone), mock.patch.object(ux_measure, "run", return_value=(None, result)):
                with mock.patch("sys.stdout"), mock.patch("sys.stderr"):
                    self.assertEqual(code, ux_measure.main(["--pages", "/a/"]))

    def check(self, heads: list[int], made_up: Any) -> dict[str, Any]:
        links = [{"url": "http://site/b/", "fragment": "s", "same": False}]
        pages = {"/a/": {"links": {"links": links, "ids": []}}}
        loaded: list[list[tuple[str, str]]] = []

        def render(pairs: list[tuple[str, str]], run_cfg: Any, workers: int) -> dict[tuple[str, str], Any]:
            loaded.append(pairs)
            return dict.fromkeys(pairs, made_up)

        with (
            mock.patch.object(ux_measure, "head", side_effect=heads) as h,
            mock.patch.object(ux_measure, "render", side_effect=render),
        ):
            got = ux_measure.check_links(pages, "http://site", 2, RUBRIC["run"])
        got["calls"] = (h.call_count, [len(p) for p in loaded])
        return got

    def test_a_target_that_fails_is_retried_once_and_recovers(self) -> None:
        got = self.check([0, 200], {"ids": ["s"]})
        self.assertEqual((2, [1, 0]), got["calls"])
        self.assertEqual({"http://site/b/": 200}, got["status"])
        self.assertEqual([], ux_measure.unreached(got))
        self.assertEqual(
            {k: [] for k in ux_measure.AREAS},
            Rules().faults(
                Rules().page_data(
                    links={"links": [{"url": "http://site/b/", "fragment": "s", "same": False}], "ids": []}
                ),
                got["status"],
                got["ids"],
            ),
        )

    def test_a_target_that_fails_twice_is_unreached_and_not_loaded(self) -> None:
        got = self.check([0, 0], {"ids": ["s"]})
        self.assertEqual((2, [0, 0]), got["calls"])
        self.assertEqual(["http://site/b/"], ux_measure.unreached(got))

    def test_a_target_reached_first_time_is_not_retried(self) -> None:
        self.assertEqual((1, [1, 0]), self.check([200], {"ids": ["s"]})["calls"])

    def test_a_target_chrome_could_not_load_is_unreached(self) -> None:
        got = self.check([200], None)
        self.assertIsNone(got["ids"]["http://site/b/"])
        self.assertEqual(["http://site/b/"], ux_measure.unreached(got))

    def test_a_render_load_that_fails_is_tried_once_more(self) -> None:
        tab = mock.MagicMock()
        tab.goto.side_effect = [ux_cdp.CdpError("no load event"), None, ux_cdp.CdpError("x"), ux_cdp.CdpError("y")]
        tab.eval.side_effect = lambda expr, **_: {"ids": []} if expr.startswith("__ux.reaction") else True
        with mock.patch.object(ux_measure.ux_cdp, "Browser") as browser:
            browser.return_value.__enter__.return_value.tab.return_value = tab
            fast = {**RUBRIC["run"], "settle_s": 0}
            self.assertEqual({("u", "f"): {"ids": []}}, ux_measure.render([("u", "f")], fast, 1))
            self.assertEqual({("u", "g"): None}, ux_measure.render([("u", "g")], fast, 1))
        self.assertEqual(4, tab.goto.call_count)
        self.assertEqual(4, tab.close.call_count)

    def test_a_link_is_tried_twice_before_it_counts_as_not_reached(self) -> None:
        with mock.patch.object(ux_measure, "head_once", side_effect=[0, 200]) as once:
            self.assertEqual(200, ux_measure.head("http://site/b/"))
        self.assertEqual(2, once.call_count)
        with mock.patch.object(ux_measure, "head_once", return_value=0) as once:
            self.assertEqual(0, ux_measure.head("http://site/b/"))
        self.assertEqual(2, once.call_count)

    def test_a_chrome_that_dies_leaves_that_page_not_measured(self) -> None:
        browser = mock.MagicMock()
        browser.__enter__.return_value = browser
        with (
            mock.patch.object(ux_measure.ux_cdp, "Browser", return_value=browser),
            mock.patch.object(ux_measure, "axe_source", return_value=""),
            mock.patch.object(ux_measure, "measure_page", side_effect=BrokenPipeError(32, "Broken pipe")),
        ):
            got = ux_measure.measure(["/a/", "/b/"], "http://site", RUBRIC, 2, lambda m: None)
        self.assertEqual({"/a/", "/b/"}, set(got))
        self.assertTrue(all("Broken pipe" in d["error"] for d in got.values()))


class CdpMemory(unittest.TestCase):
    def browser(self, ws: Any) -> Any:
        b = object.__new__(ux_cdp.Browser)
        b.ws, b.next_id, b.replies, b.events, b.abandoned = ws, 0, {}, {}, set()
        b.cond, b.dead = threading.Condition(), None
        return b

    def test_a_closed_tab_drops_its_events_even_when_chrome_is_gone(self) -> None:
        ws = mock.MagicMock()
        ws.send.side_effect = BrokenPipeError(32, "Broken pipe")
        b = self.browser(ws)
        b.events = {"s1": [{"method": "Network.dataReceived"}], "s2": [{"method": "Page.loadEventFired"}]}
        tab = object.__new__(ux_cdp.Tab)
        tab.b, tab.target, tab.session = b, "t1", "s1"
        tab.close()
        self.assertEqual({"s2"}, set(b.events))

    def test_a_reply_after_the_timeout_is_not_kept(self) -> None:
        ws = mock.MagicMock()
        b = self.browser(ws)
        with self.assertRaises(ux_cdp.CdpError):
            b.send("Page.navigate", timeout=0.01)
        ws.recv.side_effect = ['{"id": 1, "result": {}}', ux_cdp.CdpError("closed")]
        b._read()
        self.assertEqual({}, b.replies)
        self.assertEqual(set(), b.abandoned)


class Pages(unittest.TestCase):
    WIKI_SLICE = {
        "n": 3,
        "pages": "every page under /crew/ (the hub, ck1, maps/ and its barn, maps/archive/ and the same five under it), "
        "/guides/ (the hub, cats-ctc)",
        "also": [
            "the ten /ai/ pages (clinic, mmr), /exam/ (hub, run, answers) and /play/ (hub, answers), the four "
            "build/files cut sheets, `/`, about and /docs/ with the publication standards"
        ],
    }
    PATHS = [
        "/",
        "/about/",
        "/ai/clinic.html",
        "/ai/mmr.html",
        "/build/files/a.html",
        "/build/files/b.html",
        "/crew/",
        "/crew/ck1/",
        "/crew/maps/",
        "/crew/maps/barn/",
        "/crew/maps/archive/barn/",
        "/docs/",
        "/docs/html/Std.html",
        "/exam/",
        "/exam/answers.html",
        "/exam/run.html",
        "/guides/",
        "/guides/cats-ctc.html",
        "/play/",
        "/play/answers.html",
        "/railroads/",
    ]

    def test_the_slice_prose_names_each_page_once(self) -> None:
        got = ux_pages.resolve([self.WIKI_SLICE], self.PATHS, {"the publication standards": ["/docs/html/Std.html"]})
        self.assertEqual({}, got.unresolved)
        self.assertEqual({}, got.ambiguous)
        self.assertEqual(sorted(p for p in self.PATHS if p != "/railroads/"), got.pages[3])

    def test_a_name_on_no_page_or_on_two_is_reported(self) -> None:
        got = ux_pages.resolve([{"n": 1, "pages": "about, nowhere, answers"}], self.PATHS, {})
        self.assertEqual({1: ["nowhere"]}, got.unresolved)
        self.assertEqual(1, len(got.ambiguous[1]))

    def test_sitemap_paths_keep_only_the_site(self) -> None:
        xml = "<urlset><url><loc>https://s.example/</loc></url><url><loc>https://s.example/a/</loc></url>"
        xml += "<url><loc>https://other.example/b/</loc></url></urlset>"
        self.assertEqual(["/", "/a/"], ux_pages.sitemap_paths(xml, "https://s.example"))


class Axe(unittest.TestCase):
    def test_a_cached_axe_with_the_wrong_hash_is_fetched_again_and_a_bad_tarball_refused(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            cache = Path(tmp)
            (cache / f"axe-core-{RUBRIC['axe']['version']}.min.js").write_text("tampered")
            reply = mock.MagicMock()
            reply.__enter__.return_value.read.return_value = b"not the tarball"
            with mock.patch.object(ux_measure.urllib.request, "urlopen", return_value=reply) as got:
                with self.assertRaisesRegex(ux_measure.UxError, "sha512"):
                    ux_measure.axe_source(RUBRIC, cache)
            self.assertEqual(1, got.call_count)


@unittest.skipUnless(chrome_found(), "no Chrome")
class Chrome(unittest.TestCase):
    browser: ux_cdp.Browser
    server: http.server.ThreadingHTTPServer
    tmp: tempfile.TemporaryDirectory
    base: str

    @classmethod
    def setUpClass(cls) -> None:
        cls.tmp = tempfile.TemporaryDirectory()
        for name, html in FIXTURES.items():
            (Path(cls.tmp.name) / name).write_text(html, encoding="utf-8")
        # why: Chrome asks for /favicon.ico on its own; on a slow run (under coverage) its 404 landed in bad_requests
        (Path(cls.tmp.name) / "favicon.ico").write_bytes(b"")
        handler = functools.partial(Quiet, directory=cls.tmp.name)
        cls.server = http.server.ThreadingHTTPServer(("127.0.0.1", 0), handler)
        threading.Thread(target=cls.server.serve_forever, daemon=True).start()
        cls.base = f"http://127.0.0.1:{cls.server.server_address[1]}/"
        cls.browser = chrome()

    @classmethod
    def tearDownClass(cls) -> None:
        cls.server.shutdown()
        cls.tmp.cleanup()

    def probe(self, name: str, rule: str, mobile: bool = True, scripts: bool = True, wait: float = 0) -> Any:
        tab = self.browser.tab(375 if mobile else 1280, mobile, scripts)
        try:
            tab.goto(self.base + name)
            if wait:
                tab.eval(f"new Promise((ok) => setTimeout(ok, {int(wait * 1000)}))", wait=True)
            tab.eval(ux_measure.PROBE.read_text(encoding="utf-8"))
            return tab.eval(f"__ux.{rule}()")
        finally:
            tab.close()

    def test_a_jump_list_is_read_from_its_markup_not_a_class_name(self) -> None:
        self.assertEqual({"h2": 4, "jump": False}, self.probe("nav-none.html", "nav"))
        self.assertEqual({"h2": 4, "jump": True}, self.probe("nav-jump.html", "nav"))
        self.assertFalse(self.probe("nav-classname.html", "nav")["jump"])
        self.assertFalse(self.probe("nav-hidden.html", "nav")["jump"])

    def test_overflow_is_the_document_scroll_width_at_375(self) -> None:
        self.assertGreater(self.probe("wide.html", "layout")["scroll_width"], 375)
        self.assertEqual(375, self.probe("narrow.html", "layout")["scroll_width"])

    def test_a_dense_list_of_40_px_targets_that_overlap_fails(self) -> None:
        got = self.probe("dense.html", "taps")
        self.assertEqual(6, got["targets"])
        self.assertEqual(6, len(got["fails"]))
        self.assertTrue(all(f["overlaps"] and not f["small"] for f in got["fails"]))
        spaced = self.probe("spaced.html", "taps")
        self.assertEqual((6, []), (spaced["targets"], spaced["fails"]))

    def test_a_covered_target_fails_and_a_wrapped_link_is_hit_on_its_line(self) -> None:
        got = self.probe("covered.html", "taps")["fails"]
        self.assertEqual([True], [f["covered"] for f in got])
        self.assertEqual([], self.probe("wrapped.html", "taps")["fails"])

    def test_running_text_hidden_and_skip_links_are_not_targets(self) -> None:
        got = self.probe("running.html", "taps")
        self.assertEqual(1, got["targets"])
        self.assertEqual([], got["fails"])

    def test_only_the_summary_of_a_closed_details_is_a_target(self) -> None:
        got = self.probe("details.html", "taps")
        self.assertEqual(3, got["targets"])
        self.assertEqual([], got["fails"])

    def test_a_target_is_measured_clear_of_a_sticky_header(self) -> None:
        got = self.probe("sticky.html", "taps")
        self.assertEqual((31, []), (got["targets"], got["fails"]))

    def test_a_fixed_header_covers_only_what_no_scroll_brings_out_from_under_it(self) -> None:
        got = self.probe("fixed.html", "taps")
        self.assertEqual(2, got["targets"])
        self.assertEqual(
            [('a "Under"', True, False)], [(f["target"], f["covered"], f["overlaps"]) for f in got["fails"]]
        )

    def test_the_plants_like_page_counts_the_same_each_time(self) -> None:
        runs = [self.probe("plants.html", "taps", wait=1) for _ in range(2)]
        self.assertEqual(runs[0], runs[1])
        self.assertEqual(14, runs[0]["targets"])
        self.assertEqual(12, len(runs[0]["fails"]))

    def test_scrollers_and_tablists_need_a_keyboard_stop(self) -> None:
        got = self.probe("keyboard.html", "keyboard")
        self.assertEqual(2, got["scrollers"])
        self.assertEqual(1, got["tablists"])
        self.assertEqual(2, len(got["fails"]))
        self.assertTrue(got["fails"][0].startswith("scroller div#bare"))
        self.assertTrue(got["fails"][1].startswith("tablist div#tl"))

    def test_clarity_renders_with_script_off(self) -> None:
        loading = self.probe("clarity-loading.html", "clarity", scripts=False)
        self.assertEqual(["This page needs JavaScript.", "Loading…"], loading["placeholders"])
        self.assertLess(loading["rest_chars"], 1000)
        self.assertGreater(self.probe("clarity-loading.html", "clarity")["chars"], 2000)
        self.assertGreater(self.probe("clarity-noscript.html", "clarity", scripts=False)["rest_chars"], 1000)
        self.assertLess(self.probe("clarity-thin.html", "clarity", scripts=False)["rest_chars"], 400)

    def test_a_noscript_h1_counts_only_without_script(self) -> None:
        self.assertEqual(1, self.probe("h1-noscript.html", "consistency")["h1"])
        self.assertEqual(2, self.probe("h1-noscript.html", "clarity", scripts=False)["h1"])
        got = self.probe("consistent.html", "consistency")
        self.assertEqual({"description": True, "viewport": True, "lang": True, "canonical": True, "h1": 1}, got)

    def test_a_logo_in_a_sticky_header_is_sampled_where_it_is_drawn_after_the_rules(self) -> None:
        tab = self.browser.tab(375, True, True)
        try:
            tab.goto(self.base + "smooth.html")
            tab.eval(ux_measure.PROBE.read_text(encoding="utf-8"))
            tab.eval("__ux.scrollThrough()", wait=True)
            for rule in ("layout", "nav", "links", "consistency", "keyboard", "taps"):
                tab.eval(f"__ux.{rule}()")
            at = tab.eval(
                "new Promise((ok) => { const a = scrollY; setTimeout(() => ok([a, scrollY]), 800) })", wait=True
            )
            self.assertEqual([0, 0], at)
            got = ux_contrast.sample(tab, [[".brand"]])
        finally:
            tab.close()
        self.assertEqual({}, got["undecided"])
        self.assertGreater(got["judged"][0]["ratio"], 9)

    def test_a_whole_page_run_scores_axe_weight_and_a_failed_request(self) -> None:
        try:
            axe = ux_measure.axe_source(RUBRIC)
        except ux_measure.UxError as err:
            self.skipTest(f"axe-core not available: {err}")
        fast = copy.deepcopy(RUBRIC)
        fast["run"].update(settle_s=0, after_scroll_settle_s=0, desktop_settle_s=0)
        probe = ux_measure.PROBE.read_text(encoding="utf-8")
        d = ux_measure.measure_page(self.browser, self.base + "a11y.html", probe, axe, fast)
        self.assertEqual(200, d["status"])
        self.assertGreater(d["weight"]["after_scroll"], 0)
        self.assertEqual([[self.base + "none.png", 404]], d["bad_requests"])
        got = ux_measure.faults("/a11y.html", d, {"status": {}, "ids": {}}, fast)
        self.assertTrue(any("image-alt" in f and "375 px" in f for f in got["accessibility"]), got["accessibility"])
        self.assertTrue(any("image-alt" in f and "1280 px" in f for f in got["accessibility"]), got["accessibility"])
        self.assertIn(f"404 {self.base}none.png", got["links"])


FACTS = {
    "content_answered_share": 0.5,
    "audience_answered_share": 1.0,
    "facts": 2,
    "facts_passed": 1,
    "questions": 2,
    "questions_passed": 2,
    "errors": {"/b/": "facts: GET answered 500"},
}


class FactsPass(unittest.TestCase):
    def run_facts(self, pages: list[str] | None) -> dict[str, Any]:
        result: dict[str, Any] = {"areas": [], "errors": {}}
        args = argparse.Namespace(pages=pages, base="https://x.test")
        with mock.patch.object(ux_facts, "measure", return_value=FACTS) as measure:
            ux_measure.add_facts(result, args, ux_measure.rubric_for("ux-5"), "c" * 40)
            ux_measure.add_facts({"areas": [], "errors": {}}, args, ux_measure.rubric_for("ux-4"), "c" * 40)
        self.assertLessEqual(measure.call_count, 1)
        return result

    def test_a_ux_5_run_adds_both_areas_and_a_page_not_read_is_a_run_error(self) -> None:
        got = self.run_facts(None)
        self.assertEqual(["facts", "value"], [a["key"] for a in got["areas"]])
        self.assertEqual({"/b/": "facts: GET answered 500"}, got["errors"])

    def test_a_run_of_named_pages_reads_no_register(self) -> None:
        self.assertEqual({"areas": [], "errors": {}}, self.run_facts(["/a/"]))


class CacheNames(unittest.TestCase):
    def test_each_rubric_prefix_is_a_cache_name(self) -> None:
        for prefix in ux_measure.PREFIX.values():
            self.assertRegex(f"{prefix}-0123456789ab-0123456789.json", ux_remote.NAME)


class LanOnly(unittest.TestCase):
    def test_a_dot_local_host_is_lan_only_and_a_public_one_is_not(self) -> None:
        self.assertTrue(ux_measure.lan_only("http://rpi-jmri.local:12080/web/speedmatch/"))
        self.assertFalse(ux_measure.lan_only("https://www.opsig.org/"))
        self.assertFalse(ux_measure.lan_only("https://local.example.com/"))


if __name__ == "__main__":
    unittest.main()
