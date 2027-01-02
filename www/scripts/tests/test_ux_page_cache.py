"""Per-page cache of ux_measure.py: archive/history/wiki/projects/ux-eight.md."""

from __future__ import annotations

import copy
import functools
import http.server
import json
import os
import shutil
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
hartlib.root.use("www/scripts/tests")
import test_ux_measure as base  # noqa: E402
import ux_measure  # noqa: E402
import ux_page  # noqa: E402
import ux_page_cache  # noqa: E402
import ux_timing  # noqa: E402


class Site(unittest.TestCase):
    # why: a served folder where /a/ loads /site.css and /logo.png and /b/ loads nothing; Chrome is a stub
    def setUp(self) -> None:
        self.dir = tempfile.TemporaryDirectory()
        self.root = Path(self.dir.name)
        for path, body in {"a/index.html": "a1", "b/index.html": "b1", "site.css": "c1", "logo.png": "p1"}.items():
            self.write(path, body)
        handler = functools.partial(base.Quiet, directory=str(self.root / "www"))
        self.server = http.server.ThreadingHTTPServer(("127.0.0.1", 0), handler)
        threading.Thread(target=self.server.serve_forever, daemon=True).start()
        self.base = f"http://127.0.0.1:{self.server.server_address[1]}"
        self.measured: list[str] = []

    def tearDown(self) -> None:
        self.server.shutdown()
        self.server.server_close()
        self.dir.cleanup()

    def write(self, path: str, body: str) -> None:
        out = self.root / "www" / path
        out.parent.mkdir(parents=True, exist_ok=True)
        out.write_text(body, encoding="utf-8")

    def page(self, browser: Any, url: str, probe: str, axe: str, rubric: Any) -> dict[str, Any]:
        path = url.removeprefix(self.base)
        self.measured.append(path)
        got = base.Rules().page_data()
        if path == "/a/":
            got["requests"] = {self.base + "/site.css": "Stylesheet", self.base + "/logo.png": "Image"}
        return got

    def go(self, fresh: bool = False) -> tuple[list[str], dict[str, Any], Path | None]:
        self.measured = []
        args = ux_measure.argparse.Namespace(
            commit="HEAD", base=self.base, pages=["/a/", "/b/"], workers=1, fresh=fresh
        )
        with (
            mock.patch.object(ux_measure, "CACHE", self.root / "cache"),
            mock.patch.object(ux_measure.ux_cdp, "Browser"),
            mock.patch.object(ux_measure, "axe_source", return_value=""),
            mock.patch.object(ux_measure, "measure_page", side_effect=self.page),
            mock.patch.object(ux_measure, "check_links", return_value={"status": {}, "ids": {}}),
            mock.patch.object(ux_measure.ux_strict, "check_outbound", return_value={"external": {}, "hops": {}}),
            base.NO_DARK_PASS,
        ):
            path, result = ux_measure.run(args, lambda m: None)
        return sorted(self.measured), result, path

    def test_only_the_page_whose_html_or_loaded_file_changed_is_measured_again(self) -> None:
        self.assertEqual(["/a/", "/b/"], self.go()[0])
        self.assertEqual([], self.go()[0])
        self.write("b/index.html", "b2")
        self.assertEqual(["/b/"], self.go()[0])
        self.write("site.css", "c2")
        self.assertEqual(["/a/"], self.go()[0])
        self.write("logo.png", "a larger picture")
        self.assertEqual(["/a/"], self.go()[0])

    def test_a_run_from_the_cache_writes_what_a_full_run_writes(self) -> None:
        self.go()
        self.write("b/index.html", "b2")
        measured, mixed, path = self.go()
        self.assertEqual(["/b/"], measured)
        self.assertIsNotNone(path)
        _, full, full_path = self.go(fresh=True)
        self.assertEqual(path, full_path)
        self.assertEqual(json.dumps(full, sort_keys=True), json.dumps(mixed, sort_keys=True))
        self.assertFalse(any("requests" in d for d in full["pages"].values()))

    def test_a_scoring_change_scores_the_kept_pages_and_a_measuring_change_measures_them(self) -> None:
        _, first, first_path = self.go()
        with mock.patch.object(ux_measure, "score_version", return_value="other scoring"):
            measured, again, path = self.go()
        self.assertEqual([], measured)
        self.assertNotEqual(first_path, path)
        self.assertEqual(first["areas"], again["areas"])
        with mock.patch.object(ux_page_cache, "measure_version", return_value="other measuring"):
            self.assertEqual(["/a/", "/b/"], self.go()[0])

    def test_a_page_not_read_is_measured_and_the_run_not_cached(self) -> None:
        self.go()
        shutil.rmtree(self.root / "www" / "b")
        measured, result, path = self.go()
        self.assertEqual(["/b/"], measured)
        self.assertIsNone(path)
        self.assertIsNone(result["site"])


class Holding(http.server.BaseHTTPRequestHandler):
    # why: /held.png answers only after the test, so the page's load event waits on it
    def do_GET(self) -> None:
        if self.path == "/held.png":
            self.server.done.wait(30)  # type: ignore[attr-defined]
        body = b'<!doctype html><title>t</title><p>Text.</p><img src="/held.png">' if self.path == "/" else b""
        self.send_response(200)
        self.send_header("Content-Type", "text/html")
        self.send_header("Content-Length", str(len(body)))
        self.end_headers()
        self.wfile.write(body)

    def log_message(self, *args: Any) -> None:
        pass


@unittest.skipUnless(base.chrome_found(), "no Chrome")
class NoLoadEvent(unittest.TestCase):
    def test_a_page_held_by_one_request_is_measured_with_that_request_named(self) -> None:
        server = http.server.ThreadingHTTPServer(("127.0.0.1", 0), Holding)
        server.done = threading.Event()  # type: ignore[attr-defined]
        threading.Thread(target=server.serve_forever, daemon=True).start()
        url = f"http://127.0.0.1:{server.server_address[1]}/"
        tab = base.chrome().tab(375, True)
        try:
            with mock.patch.object(ux_measure.ux_cdp, "QUIET_S", 0.5):
                tab.goto(url, timeout=2)
            self.assertEqual([url + "held.png"], tab.held)
            out: dict[str, Any] = {}
            ux_page.held(out, "375", tab)
            self.assertEqual({"375": [url + "held.png"]}, out["no_load_event"])
        finally:
            server.done.set()  # type: ignore[attr-defined]
            tab.close()
            server.shutdown()
            server.server_close()


class LoadFailure(unittest.TestCase):
    def test_the_error_says_whether_the_page_parsed_and_what_was_still_open(self) -> None:
        got = ux_measure.ux_cdp.load_failure("u", 45, False, [f"r{i}" for i in range(7)])
        self.assertEqual(
            "u: no load event in 45 s; DOMContentLoaded never fired; 7 open: r0, r1, r2, r3, r4 and 2 more", got
        )
        self.assertIn("DOMContentLoaded fired; 0 open: none", ux_measure.ux_cdp.load_failure("u", 45, True, []))

    def test_the_page_says_how_far_it_parsed_or_that_it_did_not_answer(self) -> None:
        cdp = ux_measure.ux_cdp
        tab = cdp.Tab.__new__(cdp.Tab)
        with mock.patch.object(cdp.Tab, "send", return_value={"result": {"value": "loading, 2 scripts, last x.js"}}):
            self.assertEqual("page says loading, 2 scripts, last x.js", tab.page_state())
        with mock.patch.object(cdp.Tab, "send", side_effect=cdp.CdpError("Runtime.evaluate: no answer in 5 s")):
            self.assertIn("did not answer in 5 s", tab.page_state())

    def test_only_wsl_chrome_runs_without_software_raster(self) -> None:
        wsl = ux_measure.ux_cdp.chrome_args("chrome", "/p", "linux", wsl=True)
        linux = ux_measure.ux_cdp.chrome_args("chrome", "/p", "linux")
        mac = ux_measure.ux_cdp.chrome_args("chrome", "/p", "darwin")
        self.assertIn("--disable-software-rasterizer", wsl)
        self.assertNotIn("--disable-software-rasterizer", linux)
        self.assertIn("--no-sandbox", linux)
        self.assertNotIn("--disable-software-rasterizer", mac)
        self.assertEqual("chrome", linux[0])
        self.assertEqual("about:blank", mac[-1])


class Timing(unittest.TestCase):
    def test_each_phase_is_summed_per_page_and_printed_with_its_count(self) -> None:
        with mock.patch.dict(ux_timing.TOTALS, clear=True):
            ux_timing.page("/a/")
            for _ in range(2):
                with ux_timing.phase("load"):
                    pass
            ux_timing.page("")
            with ux_timing.phase("links"):
                pass
            got = ux_timing.table().splitlines()
        self.assertEqual("phase\t(run)\t/a/\tall", got[0])
        self.assertTrue(got[1].startswith("links\t") and got[1].split("\t")[2] == "-")
        self.assertTrue(got[2].startswith("load\t-\t") and got[2].split("\t")[2].endswith("s/2"))


class Prune(unittest.TestCase):
    def test_only_another_version_folder_idle_past_the_limit_is_removed(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            pages = Path(tmp)
            for name in ("now", "idle", "busy"):
                (pages / name).mkdir()
            old = 1_000_000.0
            os.utime(pages / "idle", (old, old))
            os.utime(pages / "now", (old, old))
            got = ux_page_cache.Store(pages / "now", "http://site").prune()
            self.assertEqual([pages / "idle"], got)
            self.assertEqual(["busy", "now"], sorted(p.name for p in pages.iterdir()))


class Measures(unittest.TestCase):
    def test_the_measuring_version_follows_the_run_and_axe_settings_not_the_ladders(self) -> None:
        rubric = ux_measure.load_rubric()
        first = ux_page_cache.measure_version(rubric)
        self.assertEqual(first, ux_page_cache.measure_version({**rubric, "ladders": {}}))
        slower = copy.deepcopy(rubric)
        slower["run"]["settle_s"] += 1
        self.assertNotEqual(first, ux_page_cache.measure_version(slower))


if __name__ == "__main__":
    unittest.main()
