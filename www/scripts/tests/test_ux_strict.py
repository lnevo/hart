"""ux_strict.py's rules (factory/agent/ux_rubric.toml) on fixture data and fixture pages: archive/history/wiki/projects/kpi-v2.md."""

from __future__ import annotations

import functools
import http.server
import struct
import sys
import tempfile
import threading
import unittest
import zlib
from pathlib import Path
from collections.abc import Sequence
from typing import Any
from unittest import mock

sys.path[:0] = [
    str(p / "tools/hartlib/src") for p in Path(__file__).resolve().parents if (p / "tools/hartlib/src").is_dir()
][:1] or sys.exit(f"no tools/hartlib/src above {__file__}")
import hartlib.root  # noqa: E402

hartlib.root.use("www/scripts", "factory/agent")
hartlib.root.use("www/scripts/tests")
import test_ux_measure as base  # noqa: E402
import ux_cdp  # noqa: E402
import ux_contrast  # noqa: E402
import ux_measure  # noqa: E402
import ux_strict  # noqa: E402

RUBRIC = base.RUBRIC


def png(rows: Sequence[Sequence[tuple[int, ...]]], filt: int, alpha: bool = False) -> bytes:
    bpp = 4 if alpha else 3
    raw, prev = b"", bytes(len(rows[0]) * bpp)
    for row in rows:
        line = bytes(v for px in row for v in px)
        out = bytearray()
        for i, x in enumerate(line):
            a = line[i - bpp] if i >= bpp else 0
            b = prev[i]
            c = prev[i - bpp] if i >= bpp else 0
            pred = (0, a, b, (a + b) // 2, ux_contrast._paeth(a, b, c))[filt]
            out.append((x - pred) & 255)
        raw += bytes([filt]) + bytes(out)
        prev = line

    def chunk(kind: bytes, body: bytes) -> bytes:
        return struct.pack(">I", len(body)) + kind + body + struct.pack(">I", zlib.crc32(kind + body))

    head = struct.pack(">IIBBBBB", len(rows[0]), len(rows), 8, 6 if alpha else 2, 0, 0, 0)
    return b"\x89PNG\r\n\x1a\n" + chunk(b"IHDR", head) + chunk(b"IDAT", zlib.compress(raw)) + chunk(b"IEND", b"")


class Thresholds(unittest.TestCase):
    def test_a_page_needs_a_jump_list_at_4_h2s_an_opener_of_40_and_no_arrival_budget(self) -> None:
        def got(**over: Any) -> dict[str, list[str]]:
            return ux_measure.faults("/p/", base.Rules().page_data(**over), {"status": {}, "ids": {}}, RUBRIC)

        self.assertEqual([], got(nav={"h2": 3})["navigation"])
        self.assertEqual(["4 h2s and no jump list"], got(nav={"h2": 4})["navigation"])
        self.assertEqual(
            ["39 characters of prose before the first h2"], got(opening={"chars": 39, "text": ""})["clarity"]
        )
        self.assertEqual([], got(opening={"chars": 40, "text": ""})["clarity"])
        heavy = got(weight={"arrival": 450_000, "after_scroll": 450_000}, vitals={"lcp_ms": 2600, "cls": 0.2})
        self.assertEqual(["LCP 2600 ms", "CLS 0.2"], heavy["weight"])
        self.assertEqual(
            ["600 KB after scroll (450 KB on arrival)"],
            got(weight={"arrival": 450_000, "after_scroll": 600_000})["weight"],
        )


def tap(name: str, x: float, y: float, w: float = 20, h: float = 20, **over: Any) -> dict[str, Any]:
    got = {"target": name, "x": x, "y": y, "w": w, "h": h, "covered": False, "overlaps": False, "gap": None}
    return {**got, "pin": None, "up": None, **over}


class TargetSize(unittest.TestCase):
    def mobile(self, *taps: dict[str, Any]) -> list[str]:
        d = base.Rules().page_data(taps={"targets": len(taps), "fails": [], "all": list(taps)})
        return ux_measure.faults("/p/", d, {"status": {}, "ids": {}}, RUBRIC)["mobile"]

    def test_24_by_24_targets_that_touch_pass(self) -> None:
        self.assertEqual([], self.mobile(tap("a", 0, 0, 24, 24), tap("b", 24, 0, 24, 24)))

    def test_a_20_by_20_target_alone_passes(self) -> None:
        self.assertEqual([], self.mobile(tap("a", 0, 0)))

    def test_two_20_by_20_targets_with_centres_20_px_apart_fail(self) -> None:
        self.assertEqual(
            ["a 20x20 under 24 px and its circle meets b", "b 20x20 under 24 px and its circle meets a"],
            self.mobile(tap("a", 0, 0), tap("b", 20, 0)),
        )

    def test_two_20_by_20_targets_with_centres_24_px_apart_pass(self) -> None:
        # why: the circles touch and do not cross; each circle stays 2 px off the other box
        self.assertEqual([], self.mobile(tap("a", 0, 0), tap("b", 24, 0)))

    def test_a_small_target_30_px_from_a_large_one_fails_when_its_circle_meets_the_box(self) -> None:
        # why: a at centre (10, 10); a 48 px box centred 30 px away starts 6 px from that centre, inside the 12 px radius
        self.assertEqual(
            ["a 20x20 under 24 px and its circle meets big"], self.mobile(tap("a", 0, 0), tap("big", 16, -14, 48, 48))
        )
        # why: a 24 px box centred 30 px away starts 18 px from the centre, outside the radius
        self.assertEqual([], self.mobile(tap("a", 0, 0), tap("box", 28, -2, 24, 24)))

    def test_a_thin_target_fails_on_the_box_even_when_the_centres_are_far(self) -> None:
        # why: c's centre is 55 px from a's, but its 100 px wide box comes within 5 px of a's centre
        self.assertEqual(
            ["a 20x20 under 24 px and its circle meets c"], self.mobile(tap("a", 0, 0), tap("c", 15, 15, 100, 10))
        )

    def test_a_holder_or_a_target_in_another_bar_does_not_count(self) -> None:
        self.assertEqual([], self.mobile(tap("card", 0, 0, 300, 100), tap("a", 10, 10, up=0)))
        self.assertEqual([], self.mobile(tap("a", 0, 0), tap("bar", 20, 0, pin=0)))
        self.assertEqual(
            ["a 20x20 under 24 px and its circle meets bar"],
            self.mobile(tap("a", 0, 0, pin=0), tap("bar", 20, 0, 40, 40, pin=0)),
        )

    def test_covered_and_overlapping_targets_still_fail(self) -> None:
        self.assertEqual(
            ["a 48x48 covered", "b 48x48 overlaps"],
            self.mobile(tap("a", 0, 0, 48, 48, covered=True), tap("b", 0, 100, 48, 48, overlaps=True)),
        )


class Faults(unittest.TestCase):
    def page(self, **over: Any) -> dict[str, Any]:
        return base.Rules().page_data(**over)

    def faults(self, d: dict[str, Any], linked: dict[str, Any] | None = None) -> dict[str, list[str]]:
        return ux_measure.faults("/p/", d, {"status": {}, "ids": {}, **(linked or {})}, RUBRIC)

    def test_contrast_from_pixels_fails_under_4_5_or_3_for_large_text(self) -> None:
        judged = [
            {"target": "p.a", "ratio": 4.4, "large": False, "color": "rgb(0, 0, 0)"},
            {"target": "h2.b", "ratio": 3.2, "large": True, "color": "rgb(0, 0, 0)"},
            {"target": "p.c", "ratio": 4.5, "large": False, "color": "rgb(0, 0, 0)"},
        ]
        new = self.faults(self.page(contrast={"375": {"judged": judged, "undecided": {"no box": 1}}}))
        self.assertEqual(["contrast 4.4:1 under 4.5:1 at 375 px: p.a"], new["accessibility"])

    def test_external_links_redirect_chains_and_alt_text(self) -> None:
        links = {"links": [{"url": "https://x/in", "fragment": "", "same": False}], "ids": []}
        bad_alt = [{"src": "a.jpg", "alt": "a.jpg", "why": "file name"}]
        d = self.page(links=links, outbound=["https://e/1", "https://e/2", "https://e/3", "https://e/4"])
        d["images"] = {"images": 2, "bad": bad_alt}
        ext = {"https://e/1": [404, 0], "https://e/2": [403, 0], "https://e/3": [0, 0], "https://e/4": [200, 2]}
        linked = {"status": {"https://x/in": 200}, "external": ext, "hops": {"https://x/in": 1, "https://e/4": 2}}
        new = self.faults(d, linked)
        self.assertEqual(
            [
                "external 404 https://e/1",
                "external no answer https://e/3",
                "2 redirects https://e/4",
                "alt file name 'a.jpg' on a.jpg",
            ],
            new["links"],
        )

    def test_the_run_summary_counts_contrast_and_refused_links(self) -> None:
        judged = [{"target": "p", "ratio": 2.0, "large": False, "color": "rgb(0, 0, 0)"}]
        pages = {"/p/": self.page(contrast={"375": {"judged": judged, "undecided": {"no box": 2}}})}
        pages["/p/"]["opening"]["text"] = "The cat sat on the mat. " * 5
        got = ux_strict.summary(pages, {"external": {"https://e/": [403, 0]}}, RUBRIC)
        self.assertEqual({"decided": 1, "failed": 1, "undecided": {"no box": 2}}, got["contrast_sampled"])
        self.assertEqual({"https://e/": 403}, got["external_refused"])
        self.assertGreater(got["reading_ease"]["median"], 100)


class Reading(unittest.TestCase):
    def test_syllables(self) -> None:
        self.assertEqual(
            [1, 1, 2, 2, 4], [ux_strict.syllables(w) for w in ("cat", "make", "table", "railroad", "locomotive")]
        )

    def test_flesch_ranks_plain_text_above_dense_text(self) -> None:
        plain = ux_strict.flesch("The train runs on the line. It stops at the yard. The crew goes home. " * 2)
        dense = ux_strict.flesch(
            "Interoperability considerations necessitate comprehensive documentation of signalling "
            "infrastructure configuration, particularly regarding automatically generated interlocking."
        )
        self.assertIsNotNone(plain)
        self.assertIsNotNone(dense)
        self.assertGreater(plain, 90)
        self.assertLess(dense, 0)
        self.assertIsNone(ux_strict.flesch("Too short."))


class Pixels(unittest.TestCase):
    def test_png_filters_decode_to_the_pixels_written(self) -> None:
        rows = [[(i * 30 % 256, j * 50 % 256, (i + j) * 7 % 256) for i in range(5)] for j in range(4)]
        for filt in range(5):
            w, h, px = ux_contrast.decode_png(png(rows, filt))
            self.assertEqual((5, 4), (w, h))
            self.assertEqual([p for row in rows for p in row], px, filt)
        _, _, px = ux_contrast.decode_png(png([[(0, 0, 0, 0)]], 0, alpha=True))
        self.assertEqual([(255, 255, 255)], px)

    def test_ratio_is_the_one_95_percent_of_pixels_meet(self) -> None:
        black = ux_contrast.parse_color("rgb(0, 0, 0)")
        assert black is not None
        self.assertAlmostEqual(21.0, ux_contrast.judge(black, [(255, 255, 255)] * 10), places=2)
        mixed = [(255, 255, 255)] * 90 + [(0, 0, 0)] * 10
        self.assertLess(ux_contrast.judge(black, mixed), 1.5)
        self.assertGreater(ux_contrast.judge(black, [(255, 255, 255)] * 97 + [(0, 0, 0)] * 3), 20)
        half = ux_contrast.parse_color("rgba(0, 0, 0, 0.5)")
        assert half is not None
        self.assertLess(ux_contrast.judge(half, [(255, 255, 255)]), 4.5)

    def test_colours_and_large_text(self) -> None:
        self.assertEqual((1.0, 2.0, 3.0, 0.5), ux_contrast.parse_color("rgba(1, 2, 3, 0.5)"))
        self.assertEqual((1.0, 2.0, 3.0, 1.0), ux_contrast.parse_color("rgb(1 2 3)"))
        self.assertIsNone(ux_contrast.parse_color("oklch(0.5 0.1 200)"))
        self.assertTrue(ux_contrast.large(24, 400))
        self.assertTrue(ux_contrast.large(19, 700))
        self.assertFalse(ux_contrast.large(19, 400))


class Redirects(http.server.BaseHTTPRequestHandler):
    def log_message(self, *args: Any) -> None:
        pass

    def answer(self) -> None:
        moves = {"/a": "/b", "/b": "/c", "/one": "/c"}
        if self.path in moves:
            self.send_response(301)
            self.send_header("Location", moves[self.path])
        elif self.path == "/get-only" and self.command == "HEAD":
            self.send_response(405)
        else:
            self.send_response(200 if self.path in ("/c", "/get-only") else 404)
        self.send_header("Content-Length", "0")
        self.end_headers()

    do_HEAD = answer
    do_GET = answer


class Links(unittest.TestCase):
    server: http.server.ThreadingHTTPServer
    base: str

    @classmethod
    def setUpClass(cls) -> None:
        cls.server = http.server.ThreadingHTTPServer(("127.0.0.1", 0), Redirects)
        threading.Thread(target=cls.server.serve_forever, daemon=True).start()
        cls.base = f"http://127.0.0.1:{cls.server.server_address[1]}"

    @classmethod
    def tearDownClass(cls) -> None:
        cls.server.shutdown()

    def test_redirects_are_counted_and_head_falls_back_to_get(self) -> None:
        self.assertEqual((200, 2), ux_strict.trace(self.base + "/a", 5))
        self.assertEqual((200, 1), ux_strict.trace(self.base + "/one", 5))
        self.assertEqual((200, 0), ux_strict.trace(self.base + "/get-only", 5))
        self.assertEqual((404, 0), ux_strict.trace(self.base + "/gone", 5))

    def test_no_answer_is_tried_twice_and_is_status_0(self) -> None:
        with mock.patch.object(ux_strict, "step", return_value=(0, None)) as step:
            self.assertEqual((0, 0), ux_strict.trace("http://nowhere.invalid/", 1, 2))
        self.assertEqual(2, step.call_count)

    def test_a_5xx_is_tried_once_more_and_a_4xx_is_not(self) -> None:
        with mock.patch.object(ux_strict, "step", side_effect=[(503, None), (200, None)]) as step:
            self.assertEqual((200, 0), ux_strict.trace("http://x/", 1, 2))
        self.assertEqual(2, step.call_count)
        with mock.patch.object(ux_strict, "step", return_value=(404, None)) as step:
            self.assertEqual((404, 0), ux_strict.trace("http://x/", 1, 2))
        self.assertEqual(1, step.call_count)

    def test_check_outbound_traces_internal_and_external_links(self) -> None:
        pages = {"/p/": {"outbound": [self.base + "/a"]}}
        got = ux_strict.check_outbound(pages, [self.base + "/one"], {**RUBRIC["areas"]["links"], "outbound": True}, 2)
        self.assertEqual({self.base + "/a": [200, 2]}, got["external"])
        self.assertEqual({self.base + "/a": 2, self.base + "/one": 1}, got["hops"])

    def test_check_outbound_under_the_rubric_traces_only_own_links(self) -> None:
        pages = {"/p/": {"outbound": ["https://e/"]}}
        spec = RUBRIC["areas"]["links"]
        with mock.patch.object(ux_strict, "trace", return_value=(200, 0)) as trace:
            got = ux_strict.check_outbound(pages, [self.base + "/one"], spec, 2)
        self.assertEqual([mock.call(self.base + "/one", 10, 2)], trace.call_args_list)
        self.assertEqual(({}, {self.base + "/one": 0}), (got["external"], got["hops"]))


class Runs(unittest.TestCase):
    def run_page(self, page: dict[str, Any], status: dict[str, int], tmp: str) -> tuple[Any, dict, mock.MagicMock]:
        args = ux_measure.argparse.Namespace(commit="HEAD", base="http://site", pages=["/a/"], workers=1, fresh=False)
        with (
            mock.patch.object(ux_measure, "CACHE", Path(tmp)),
            mock.patch.object(ux_measure.ux_page_cache, "html_digests", return_value={"/a/": "s1"}),
            mock.patch.object(ux_measure, "measure", return_value={"/a/": page}),
            mock.patch.object(ux_measure, "check_links", return_value={"status": status, "ids": {}}),
            mock.patch.object(ux_strict, "trace", return_value=(0, 0)) as trace,
            base.NO_DARK_PASS,
        ):
            path, result = ux_measure.run(args, lambda m: None)
        return path, result, trace

    def test_an_outside_link_is_not_fetched_and_neither_blocks_nor_scores(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            path, result, trace = self.run_page(Faults().page(outbound=["https://e/"]), {}, tmp)
            self.assertIsNotNone(path)
            _, clean, _ = self.run_page(Faults().page(), {}, tmp)
        self.assertEqual([], [c.args[0] for c in trace.call_args_list if c.args[0].startswith("https://e")])
        self.assertEqual({}, result["external"])
        self.assertEqual([], result["pages"]["/a/"]["faults"]["links"])
        self.assertEqual(clean["areas"], result["areas"])

    def test_a_broken_own_link_fails_its_page(self) -> None:
        links = {"links": [{"url": "http://site/b/", "fragment": ""}], "ids": []}
        with tempfile.TemporaryDirectory() as tmp:
            _, result, _ = self.run_page(Faults().page(links=links), {"http://site/b/": 404}, tmp)
            path, _, _ = self.run_page(Faults().page(links=links), {"http://site/b/": 0}, tmp)
        self.assertNotEqual([], result["pages"]["/a/"]["faults"]["links"])
        self.assertIsNone(path)


GRADIENT = "background:linear-gradient(#ffffff, #f4f4f4)"
FIXTURES = {
    "spacing.html": base.page(
        "<style>button{position:absolute;width:48px;height:48px;padding:0}</style>"
        '<main><button style="left:0;top:0">A</button><button style="left:52px;top:0">B</button>'
        '<button style="left:0;top:100px">C</button></main>'
    ),
    # why: B sits in a fixed bar; I sits inside the card target K
    "held.html": base.page(
        "<style>a{display:block;width:20px;height:20px}</style>"
        '<div style="position:fixed;top:0;left:0;width:100%;height:30px"><a href="/bar">B</a></div>'
        '<main style="position:absolute;left:10px;top:50px">'
        '<div role="button" style="width:200px;height:60px"><a href="/in">I</a>K</div></main>'
    ),
    "opening.html": base.page(
        "<main><h1>T</h1><nav><p>" + "nav " * 50 + "</p></nav><p>" + "Words about the page. " * 4 + "</p>"
        "<h2>One</h2><p>" + "Later text. " * 20 + "</p></main>"
    ),
    "images.html": base.page(
        '<main><img src="x/car_one.jpg" alt="car_one"><img src="digicon-ctc.jpg" alt="Digicon CTC"><img src="b.png" alt=""><img src="c.png" alt="" role="presentation">'
        '<img src="d.png" alt="Photo"><img src="e.png" alt="e.png"><img src="f.png" alt="A tank car at the yard">'
        '<a href="https://example.org/x#y">out</a><a href="/in">in</a>'
        '<a href="/card"><img src="card.jpg" alt=""><span>Build index</span></a>'
        '<a href="/bare"><img src="bare.jpg" alt=""></a></main>'
    ),
    # why: dark code inside a dark link with a thick underline, on white; a wordmark in pale grey
    "underline.html": base.page(
        '<main style="background:#fff;padding:20px"><p><a href="/x" style="color:#111;text-decoration-thickness:4px">'
        'see <code id="code" style="color:#111;font-size:16px">a_code_name</code></a></p>'
        '<p class="wordmark" style="color:#eee">Logo<span id="logo">type</span></p></main>'
    ),
    "contrast.html": base.page(
        f'<main style="{GRADIENT};padding:20px"><p id="pale" style="color:#c8c8c8">Pale grey words on the page.</p>'
        '<p id="dark" style="color:#111">Dark words on the page.</p>'
        '<p id="big" style="color:#767676;font-size:28px">Large grey words.</p></main>'
    ),
    "svg.html": base.page(
        '<main><svg width="300" height="80"><rect width="300" height="80" fill="#202020"/>'
        '<text id="light" x="10" y="30" fill="#ffffff" font-size="16">Light label</text>'
        '<text id="dim" x="10" y="60" fill="#505050" font-size="16">Dim label</text></svg></main>'
    ),
    "under-bar.html": base.page(
        '<div style="position:fixed;inset:0;background:#000"></div><main><p id="under">Words under a bar.</p></main>'
    ),
    # why: f1-f3 share a colour on one flat card; g1, g2 sit on a gradient; c1 has a code box; o1 is under a scrim
    "flat.html": base.page(
        "<style>p{color:#777;font-size:15px}</style><main>"
        '<div style="background:#fff;padding:8px"><p id="f1">One line.</p><p id="f2">Another line.</p>'
        '<p id="f3" style="font-weight:700">A third.</p><p id="c1">Some <code style="background:#eee">code</code></p></div>'
        '<div style="background:linear-gradient(#fff,#555);padding:8px"><p id="g1">Top.</p><p id="g2">Bottom.</p></div>'
        '<div style="background:#fff;position:relative"><p id="o1">Under a scrim.</p>'
        '<div style="position:absolute;inset:0;pointer-events:none;background:#0008"></div></div>'
        "</main>"
    ),
}


@unittest.skipUnless(base.chrome_found(), "no Chrome")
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
        handler = functools.partial(base.Quiet, directory=cls.tmp.name)
        cls.server = http.server.ThreadingHTTPServer(("127.0.0.1", 0), handler)
        threading.Thread(target=cls.server.serve_forever, daemon=True).start()
        cls.base = f"http://127.0.0.1:{cls.server.server_address[1]}/"
        cls.browser = base.chrome()

    @classmethod
    def tearDownClass(cls) -> None:
        cls.server.shutdown()
        cls.tmp.cleanup()

    def tab(self, name: str) -> ux_cdp.Tab:
        tab = self.browser.tab(375, True)
        tab.goto(self.base + name)
        tab.eval(ux_measure.PROBE.read_text(encoding="utf-8"))
        return tab

    def probe(self, name: str, rule: str) -> Any:
        tab = self.tab(name)
        try:
            return tab.eval(f"__ux.{rule}()", wait=True)
        finally:
            tab.close()

    def test_the_gap_is_the_edge_distance_to_the_nearest_target(self) -> None:
        got = {t["target"]: t["gap"] for t in self.probe("spacing.html", "taps")["all"]}
        self.assertEqual({'button "A"': 4, 'button "B"': 4, 'button "C"': 52}, got)

    def test_each_target_gives_its_box_its_bar_and_its_holder(self) -> None:
        got = [
            (t["target"], t["x"], t["y"], t["w"], t["h"], t["pin"], t["up"])
            for t in self.probe("held.html", "taps")["all"]
        ]
        self.assertEqual(
            [
                ('a "B"', 0, 0, 20, 20, 0, None),
                ('div "I K"', 10, 50, 200, 60, None, None),
                ('a "I"', 10, 50, 20, 20, None, 1),
            ],
            got,
        )

    def test_the_opening_is_the_prose_before_the_first_h2_outside_nav(self) -> None:
        got = self.probe("opening.html", "opening")
        self.assertEqual(len(("Words about the page. " * 4).strip()), got["chars"])

    def test_alt_text_and_outbound_links(self) -> None:
        got = self.probe("images.html", "images")
        self.assertEqual(9, got["images"])
        # why: card.jpg sits in a link with text of its own (WCAG H67); bare.jpg is the link's only content
        self.assertEqual(
            [
                ("car_one.jpg", "file name"),
                ("b.png", "empty"),
                ("d.png", "generic"),
                ("e.png", "file name"),
                ("bare.jpg", "empty"),
            ],
            [(b["src"], b["why"]) for b in got["bad"]],
        )
        self.assertEqual(["https://example.org/x"], self.probe("images.html", "outbound"))

    def test_vitals_come_from_chrome(self) -> None:
        tab = self.tab("opening.html")
        try:
            tab.eval("new Promise((ok) => setTimeout(ok, 500))", wait=True)
            got = tab.eval("__ux.vitals()", wait=True)
        finally:
            tab.close()
        self.assertIsNotNone(got["lcp_ms"])
        self.assertIsNotNone(got["fcp_ms"])
        self.assertEqual(0, got["cls"])

    def test_contrast_is_read_from_the_pixels_behind_the_text(self) -> None:
        tab = self.tab("contrast.html")
        try:
            got = ux_contrast.sample(tab, [["#pale"], ["#dark"], ["#big"], ["#none"], [["iframe", "p"]]])
            shown = tab.eval("[...document.querySelectorAll('main *')].map((e) => getComputedStyle(e).color)")
        finally:
            tab.close()
        ratios = {j["target"]: j["ratio"] for j in got["judged"]}
        self.assertLess(ratios["#pale"], 2)
        self.assertGreater(ratios["#dark"], 15)
        self.assertTrue(3 < ratios["#big"] < 4.5)
        self.assertEqual({"not found": 1, "in a frame or shadow root": 1}, got["undecided"])
        self.assertEqual(["#pale"], [f["target"] for f in ux_contrast.fails(got, 4.5, 3.0)])
        self.assertEqual(["rgb(200, 200, 200)", "rgb(17, 17, 17)", "rgb(118, 118, 118)"], shown)

    def test_svg_text_is_judged_by_its_fill_against_the_drawing(self) -> None:
        tab = self.tab("svg.html")
        try:
            got = ux_contrast.sample(tab, [["#light"], ["#dim"]])
        finally:
            tab.close()
        ratios = {j["target"]: j["ratio"] for j in got["judged"]}
        self.assertGreater(ratios["#light"], 15)
        self.assertLess(ratios["#dim"], 2.5)

    def test_a_link_underline_is_hidden_and_a_logotype_is_skipped(self) -> None:
        tab = self.tab("underline.html")
        try:
            got = ux_contrast.sample(tab, [["#code"], ["#logo"]])
            after = tab.eval("getComputedStyle(document.querySelector('a')).textDecorationColor")
        finally:
            tab.close()
        self.assertEqual({"logotype": 1}, got["undecided"])
        self.assertGreater({j["target"]: j["ratio"] for j in got["judged"]}["#code"], 15)
        self.assertEqual("rgb(17, 17, 17)", after)

    def test_text_under_a_fixed_bar_stays_undecided(self) -> None:
        tab = self.tab("under-bar.html")
        try:
            got = ux_contrast.sample(tab, [["#under"]])
        finally:
            tab.close()
        self.assertEqual(({"covered": 1}, []), (got["undecided"], got["judged"]))

    def test_one_screenshot_serves_a_colour_over_one_flat_background_with_the_same_verdicts(self) -> None:
        targets = [[f"#{t}"] for t in ("f1", "f2", "f3", "c1", "g1", "g2", "o1")]
        runs = {}
        for reuse in (False, True):
            tab = self.tab("flat.html")
            shots: list[str] = []
            send = tab.send

            def counted(method: str, params: Any = None, timeout: float = 60, send: Any = send) -> Any:
                shots.extend([method] if method == "Page.captureScreenshot" else [])
                return send(method, params, timeout)

            try:
                with mock.patch.object(tab, "send", side_effect=counted):
                    runs[reuse] = (ux_contrast.sample(tab, targets, reuse=reuse), len(shots))
            finally:
                tab.close()
        (old, old_shots), (new, new_shots) = runs[False], runs[True]
        self.assertEqual((7, 5), (old_shots, new_shots))
        self.assertEqual(old, new)
        self.assertEqual(
            [f["target"] for f in ux_contrast.fails(old, 4.5, 3.0)],
            [f["target"] for f in ux_contrast.fails(new, 4.5, 3.0)],
        )


if __name__ == "__main__":
    unittest.main()
