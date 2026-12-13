"""Rubric ux-2's rules (factory/agent/ux_rubric_2.toml) on fixture data and fixture pages: wiki/projects/kpi-v2.md."""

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

STRICT = ux_measure.rubric_for("ux-2")
OLD = ux_measure.rubric_for("ux-1")
WCAG = ux_measure.rubric_for("ux-3")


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


class Rubric(unittest.TestCase):
    def test_ux_2_keeps_the_run_and_axe_and_replaces_ladders_and_areas(self) -> None:
        self.assertEqual("ux-2", STRICT["version"])
        self.assertEqual("ux-1", OLD["version"])
        self.assertEqual(OLD["run"], STRICT["run"])
        self.assertEqual(OLD["axe"], STRICT["axe"])
        self.assertEqual((4, 3), (OLD["areas"]["navigation"]["jump_h2"], STRICT["areas"]["navigation"]["jump_h2"]))
        for key in ux_measure.AREAS:
            spec = STRICT["areas"][key]
            self.assertIn(spec["ladder"], STRICT["ladders"])
            self.assertTrue(spec["why"].strip(), key)
        for steps in STRICT["ladders"].values():
            if isinstance(steps, list):
                self.assertEqual(sorted(steps), steps)
                self.assertEqual(sorted((s for _, s in steps), reverse=True), [s for _, s in steps])

    def test_an_unknown_rubric_is_refused(self) -> None:
        with self.assertRaises(ux_measure.UxError):
            ux_measure.rubric_for("ux-9")

    def test_ux_3_is_ux_2_with_mobile_by_wcag_2_5_8_and_three_rules_relaxed(self) -> None:
        changed = ("mobile", "navigation", "clarity", "weight")
        self.assertEqual("ux-3", WCAG["version"])
        self.assertEqual(
            {k: v for k, v in STRICT.items() if k not in ("version", "areas")},
            {k: v for k, v in WCAG.items() if k not in ("version", "areas")},
        )
        self.assertEqual(
            {k: v for k, v in STRICT["areas"].items() if k not in changed},
            {k: v for k, v in WCAG["areas"].items() if k not in changed},
        )
        mobile = WCAG["areas"]["mobile"]
        self.assertEqual(("targets", 24), (mobile["ladder"], mobile["target_px"]))
        self.assertNotIn("min_px", mobile)
        self.assertNotIn("gap_px", mobile)
        self.assertIn("2.5.8", mobile["why"])
        self.assertEqual((4, 40), (WCAG["areas"]["navigation"]["jump_h2"], WCAG["areas"]["clarity"]["opening_chars"]))
        old_w, new_w = STRICT["areas"]["weight"], WCAG["areas"]["weight"]
        self.assertEqual(
            {k: v for k, v in old_w.items() if k not in ("arrival_kb", "why")},
            {k: v for k, v in new_w.items() if k != "why"},
        )
        old_c, new_c = STRICT["areas"]["clarity"], WCAG["areas"]["clarity"]
        self.assertEqual(
            {k: v for k, v in old_c.items() if k not in ("opening_chars", "why")},
            {k: v for k, v in new_c.items() if k not in ("opening_chars", "why")},
        )
        for key in changed:
            self.assertIn("2026-12-11", WCAG["areas"][key]["why"], key)

    def test_ux_3_needs_a_jump_list_at_4_h2s_an_opener_of_40_and_no_arrival_budget(self) -> None:
        def got(**over: Any) -> dict[str, list[str]]:
            return ux_measure.faults("/p/", Faults().page(**over), {"status": {}, "ids": {}}, WCAG)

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
        d = Faults().page(taps={"targets": len(taps), "fails": [], "all": list(taps)})
        return ux_measure.faults("/p/", d, {"status": {}, "ids": {}}, WCAG)["mobile"]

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

    def test_ux_3_ignores_the_44_px_and_8_px_rules(self) -> None:
        self.assertEqual([], self.mobile(tap("a", 0, 0, 40, 40, gap=2), tap("b", 42, 0, 40, 40, gap=2)))


class Faults(unittest.TestCase):
    def page(self, **over: Any) -> dict[str, Any]:
        d = base.Rules().page_data(**over)
        d.setdefault("opening", {"chars": 300, "text": "A page."})
        return d

    def both(self, d: dict[str, Any], linked: dict[str, Any] | None = None) -> tuple[dict, dict]:
        linked = {"status": {}, "ids": {}, **(linked or {})}
        return (ux_measure.faults("/p/", d, linked, OLD), ux_measure.faults("/p/", d, linked, STRICT))

    def test_a_clean_page_passes_both(self) -> None:
        self.assertEqual(({k: [] for k in ux_measure.AREAS},) * 2, self.both(self.page()))

    def test_three_h2s_need_a_jump_list_under_ux_2_only(self) -> None:
        old, new = self.both(self.page(nav={"h2": 3}))
        self.assertEqual([], old["navigation"])
        self.assertEqual(["3 h2s and no jump list"], new["navigation"])

    def test_arrival_weight_lcp_and_cls_count_under_ux_2(self) -> None:
        d = self.page(weight={"arrival": 320_000, "after_scroll": 400_000}, vitals={"lcp_ms": 2600, "cls": 0.2})
        old, new = self.both(d)
        self.assertEqual([], old["weight"])
        self.assertEqual(["320 KB on arrival", "LCP 2600 ms", "CLS 0.2"], new["weight"])
        self.assertEqual([], self.both(self.page(vitals={"lcp_ms": None, "cls": 0.1}))[1]["weight"])

    def test_a_target_under_44_px_or_8_px_from_another_fails(self) -> None:
        all_ = [
            {"target": "a", "w": 42, "h": 48, "covered": False, "overlaps": False, "gap": 20},
            {"target": "b", "w": 48, "h": 48, "covered": False, "overlaps": False, "gap": 5},
            {"target": "c", "w": 48, "h": 48, "covered": False, "overlaps": False, "gap": None},
            {"target": "d", "w": 44, "h": 44, "covered": False, "overlaps": False, "gap": 8},
        ]
        old, new = self.both(self.page(taps={"targets": 4, "fails": [], "all": all_}))
        self.assertEqual([], old["mobile"])
        self.assertEqual(["a 42x48 small", "b 48x48 5 px from the next"], new["mobile"])

    def test_contrast_from_pixels_fails_under_4_5_or_3_for_large_text(self) -> None:
        judged = [
            {"target": "p.a", "ratio": 4.4, "large": False, "color": "rgb(0, 0, 0)"},
            {"target": "h2.b", "ratio": 3.2, "large": True, "color": "rgb(0, 0, 0)"},
            {"target": "p.c", "ratio": 4.5, "large": False, "color": "rgb(0, 0, 0)"},
        ]
        _, new = self.both(self.page(contrast={"375": {"judged": judged, "undecided": {"no box": 1}}}))
        self.assertEqual(["contrast 4.4:1 under 4.5:1 at 375 px: p.a"], new["accessibility"])

    def test_less_than_120_characters_before_the_first_h2_fails_clarity(self) -> None:
        _, new = self.both(self.page(opening={"chars": 119, "text": ""}))
        self.assertEqual(["119 characters of prose before the first h2"], new["clarity"])

    def test_external_links_redirect_chains_and_alt_text(self) -> None:
        links = {"links": [{"url": "https://x/in", "fragment": "", "same": False}], "ids": []}
        bad_alt = [{"src": "a.jpg", "alt": "a.jpg", "why": "file name"}]
        d = self.page(links=links, outbound=["https://e/1", "https://e/2", "https://e/3", "https://e/4"])
        d["images"] = {"images": 2, "bad": bad_alt}
        ext = {"https://e/1": [404, 0], "https://e/2": [403, 0], "https://e/3": [0, 0], "https://e/4": [200, 2]}
        linked = {"status": {"https://x/in": 200}, "external": ext, "hops": {"https://x/in": 1, "https://e/4": 2}}
        old, new = self.both(d, linked)
        self.assertEqual([], old["links"])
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
        got = ux_strict.summary(pages, {"external": {"https://e/": [403, 0]}}, STRICT)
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
        got = ux_strict.check_outbound(pages, [self.base + "/one"], STRICT["areas"]["links"], 2)
        self.assertEqual({self.base + "/a": [200, 2]}, got["external"])
        self.assertEqual({self.base + "/a": 2, self.base + "/one": 1}, got["hops"])

    def test_check_outbound_under_ux_5_traces_only_own_links(self) -> None:
        pages = {"/p/": {"outbound": ["https://e/"]}}
        spec = ux_measure.rubric_for("ux-5")["areas"]["links"]
        with mock.patch.object(ux_strict, "trace", return_value=(200, 0)) as trace:
            got = ux_strict.check_outbound(pages, [self.base + "/one"], spec, 2)
        self.assertEqual([mock.call(self.base + "/one", 10, 2)], trace.call_args_list)
        self.assertEqual(({}, {self.base + "/one": 0}), (got["external"], got["hops"]))
        self.assertTrue(STRICT["areas"]["links"].get("outbound", True))


class Runs(unittest.TestCase):
    def run_with(self, page: dict[str, Any], external: dict[str, list[int]], tmp: str) -> tuple[Any, dict]:
        args = ux_measure.argparse.Namespace(
            commit="HEAD", base="http://site", pages=["/a/"], workers=1, fresh=False, rubric="ux-2"
        )
        with (
            mock.patch.object(ux_measure, "CACHE", Path(tmp)),
            mock.patch.object(ux_measure.ux_page_cache, "html_digests", return_value={"/a/": "s1"}),
            mock.patch.object(ux_measure, "measure", return_value={"/a/": page}),
            mock.patch.object(ux_measure, "check_links", return_value={"status": {}, "ids": {}}),
            mock.patch.object(ux_strict, "check_outbound", return_value={"external": external, "hops": {}}),
        ):
            return ux_measure.run(args, lambda m: None)

    def test_an_external_link_with_no_answer_fails_its_page_and_is_not_cached(self) -> None:
        page = Faults().page(outbound=["https://e/"])
        with tempfile.TemporaryDirectory() as tmp:
            path, result = self.run_with(page, {"https://e/": [0, 0]}, tmp)
            self.assertIsNone(path)
            self.assertEqual([], sorted(Path(tmp).glob("*.json")))
        self.assertEqual(["external no answer https://e/"], result["pages"]["/a/"]["faults"]["links"])

    def run5(self, page: dict[str, Any], status: dict[str, int], tmp: str) -> tuple[Any, dict, mock.MagicMock]:
        args = ux_measure.argparse.Namespace(
            commit="HEAD", base="http://site", pages=["/a/"], workers=1, fresh=False, rubric="ux-5"
        )
        with (
            mock.patch.object(ux_measure, "CACHE", Path(tmp)),
            mock.patch.object(ux_measure.ux_page_cache, "html_digests", return_value={"/a/": "s1"}),
            mock.patch.object(ux_measure, "measure", return_value={"/a/": page}),
            mock.patch.object(ux_measure, "check_links", return_value={"status": status, "ids": {}}),
            mock.patch.object(ux_strict, "trace", return_value=(0, 0)) as trace,
            mock.patch.object(ux_measure, "dark_pass", side_effect=lambda pages, *_: (pages, None)),
        ):
            path, result = ux_measure.run(args, lambda m: None)
        return path, result, trace

    def test_under_ux_5_an_outside_link_is_not_fetched_and_neither_blocks_nor_scores(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            path, result, trace = self.run5(Faults().page(outbound=["https://e/"]), {}, tmp)
            self.assertIsNotNone(path)
            _, clean, _ = self.run5(Faults().page(), {}, tmp)
        self.assertEqual([], [c.args[0] for c in trace.call_args_list if c.args[0].startswith("https://e")])
        self.assertEqual({}, result["external"])
        self.assertEqual([], result["pages"]["/a/"]["faults"]["links"])
        self.assertEqual(clean["areas"], result["areas"])

    def test_under_ux_5_a_broken_own_link_still_fails_its_page(self) -> None:
        links = {"links": [{"url": "http://site/b/", "fragment": ""}], "ids": []}
        with tempfile.TemporaryDirectory() as tmp:
            _, result, _ = self.run5(Faults().page(links=links), {"http://site/b/": 404}, tmp)
            path, _, _ = self.run5(Faults().page(links=links), {"http://site/b/": 0}, tmp)
        self.assertNotEqual([], result["pages"]["/a/"]["faults"]["links"])
        self.assertIsNone(path)

    def test_a_ux_2_run_writes_its_own_file_and_scores_ux_1_beside_it(self) -> None:
        page = Faults().page(nav={"h2": 3})
        with tempfile.TemporaryDirectory() as tmp:
            path, result = self.run_with(page, {}, tmp)
            assert path is not None
            # why: report_cards_v2_measures.ux reads the newest ux-*.json, which must stay a ux-1 run
            self.assertTrue(path.name.startswith("ux2-"))
            self.assertEqual([], list(Path(tmp).glob("ux-*.json")))
        self.assertEqual("ux-2", result["rubric"])
        nav = {a["key"]: a["score"] for a in result["areas"]}["navigation"]
        old = {a["key"]: a["score"] for a in result["ux-1"]["areas"]}["navigation"]
        self.assertEqual((10.0, True), (old, nav < 10))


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
        cls.browser = ux_cdp.Browser()

    @classmethod
    def tearDownClass(cls) -> None:
        cls.browser.close()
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
