"""Dark contrast run of make ux-measure: archive/history/wiki/projects/ux-aa.md (UA-4)."""

from __future__ import annotations

import argparse
import copy
import functools
import http.server
import re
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
import ux_cdp  # noqa: E402
import ux_dark  # noqa: E402
import ux_measure  # noqa: E402

# why: the real theme.js reads this key before first paint; the fixture does the same with a gradient behind the text
PAGE = (
    '<!doctype html><html lang="en"><head><meta charset="utf-8"><title>t</title>'
    "<style>body{margin:0;background:#fff;color:#000}"
    'html[data-theme="dark"] body{background:linear-gradient(#000,#111);color:#444}</style>'
    "<script>document.documentElement.setAttribute('data-theme',"
    "localStorage.getItem('hart-theme') || 'light');</script></head>"
    "<body><main><h1>Dim in dark</h1><p>Some words here.</p></main></body></html>"
)


class Quiet(http.server.SimpleHTTPRequestHandler):
    def log_message(self, *args: object) -> None:
        pass


class Untouched(unittest.TestCase):
    def test_the_dark_name_is_no_card_prefix_and_the_card_name_stays(self) -> None:
        self.assertEqual(("ux-6", "ux6"), (base.RUBRIC["version"], ux_measure.PREFIX))
        name = ux_dark.out_name("0123456789abcdef", "0123456789")
        self.assertEqual("uxdark-0123456789ab-0123456789.json", name)
        self.assertFalse(name.startswith(f"{ux_measure.PREFIX}-"))

    def test_the_init_script_stores_the_choice_theme_js_reads(self) -> None:
        theme_js = (hartlib.root.REPO_ROOT / "www/js/theme.js").read_text(encoding="utf-8")
        key = re.search(r'var KEY = "([^"]+)"', theme_js)
        self.assertIsNotNone(key)
        self.assertIn(f"setItem('{key.group(1)}', 'dark')" if key else "", ux_dark.INIT)


class VisitorInit(unittest.TestCase):
    def _tab(self, scripts: bool = True) -> list[str]:
        calls: list[tuple[str, dict[str, Any]]] = []

        class Fake:
            def send(
                self, method: str, params: dict[str, Any] | None = None, session: str = "", timeout: float = 60
            ) -> Any:
                calls.append((method, params or {}))
                return {"targetId": "t", "sessionId": "s"}

        ux_cdp.Tab(Fake(), 375, True, scripts)  # type: ignore[arg-type]
        return [p["source"] for m, p in calls if m == "Page.addScriptToEvaluateOnNewDocument"]

    def test_a_measuring_tab_loads_as_a_visitor_beside_the_dark_init(self) -> None:
        sources = self._tab()
        self.assertEqual([ux_cdp.VISITOR_INIT], sources)
        self.assertIn("sessionStorage.setItem('hart-admin-link', '0:' + Date.now())", ux_cdp.VISITOR_INIT)
        nav_js = (hartlib.root.REPO_ROOT / "www/js/nav.js").read_text(encoding="utf-8")
        self.assertIn('var KEY = "hart-admin-link";', nav_js)

        class Fake:
            def __init__(self) -> None:
                self.calls: list[dict[str, Any]] = []

            def send(
                self, method: str, params: dict[str, Any] | None = None, session: str = "", timeout: float = 60
            ) -> Any:
                if method == "Page.addScriptToEvaluateOnNewDocument":
                    self.calls.append(params or {})
                return {"targetId": "t", "sessionId": "s"}

        fake = Fake()
        tab = ux_cdp.Tab(fake, 1280, False, True)  # type: ignore[arg-type]
        tab.send("Page.addScriptToEvaluateOnNewDocument", {"source": ux_dark.INIT})
        self.assertEqual([ux_cdp.VISITOR_INIT, ux_dark.INIT], [c["source"] for c in fake.calls])


class Switch(unittest.TestCase):
    def test_dark_runs_the_dark_module_and_the_default_does_not(self) -> None:
        with (
            mock.patch.object(ux_dark, "run", return_value=(None, {"errors": {}})) as dark,
            mock.patch.object(ux_dark, "print_report"),
            mock.patch.object(ux_measure, "run", side_effect=ux_measure.UxError("stop")) as plain,
        ):
            self.assertEqual(0, ux_measure.main(["--dark"]))
            self.assertEqual((1, 0), (dark.call_count, plain.call_count))
            self.assertEqual(1, ux_measure.main([]))
            self.assertEqual((1, 1), (dark.call_count, plain.call_count))


RUBRIC = base.RUBRIC
LINKED: dict[str, Any] = {"status": {}, "ids": {}}
CLEAN = {"375": {"judged": [{"target": "p", "ratio": 12.0, "large": False}], "undecided": {}}}
DIM = {"375": {"judged": [{"target": "p.dim", "ratio": 2.1, "large": False}], "undecided": {}}}


def page(**over: Any) -> dict[str, Any]:
    d = base.Rules().page_data(contrast=CLEAN, **over)
    if "dark" not in over:
        del d["dark"]
    return d


class DarkPass(unittest.TestCase):
    def test_a_page_that_passes_light_and_fails_dark_fails_accessibility(self) -> None:
        d = page(dark={"theme": {"375": "dark", "1280": "dark"}, "contrast": DIM})
        got = ux_measure.faults("/p/", d, LINKED, RUBRIC)["accessibility"]
        self.assertEqual(["dark theme contrast 2.1:1 under 4.5:1 at 375 px: p.dim"], got)
        areas = ux_measure.score({"/p/": d}, LINKED, RUBRIC)["areas"]
        acc = next(a for a in areas if a["key"] == "accessibility")
        self.assertEqual((100, 6), (acc["share"], acc["score"]))

    def test_a_page_that_passes_both_themes_passes_and_one_with_no_dark_pass_fails(self) -> None:
        clean = page(dark={"theme": {"375": "dark"}, "contrast": CLEAN})
        self.assertEqual([], ux_measure.faults("/p/", clean, LINKED, RUBRIC)["accessibility"])
        self.assertEqual(["dark theme not measured"], ux_measure.faults("/p/", page(), LINKED, RUBRIC)["accessibility"])

    def test_the_dark_pass_joins_each_measured_page_and_an_error_marks_the_page(self) -> None:
        pages = {"/a/": page(), "/b/": page(), "/c/": {"error": "no load event"}}
        got = {"/a/": {"theme": {"375": "dark"}, "contrast": DIM}, "/b/": {"error": "tab closed"}}
        with mock.patch.object(ux_dark, "measure", return_value=got) as measure:
            out = ux_dark.add_dark(pages, "http://site", RUBRIC, 1, lambda m: None)
        self.assertEqual(["/a/", "/b/"], measure.call_args.args[0])
        self.assertEqual(DIM, out["/a/"]["dark"]["contrast"])
        self.assertEqual("dark theme: tab closed", out["/b/"]["error"])
        self.assertEqual(pages["/c/"], out["/c/"])
        self.assertEqual({"decided": 1, "failed": 1, "not_dark": []}, ux_dark.tally(out, RUBRIC))


class Run(unittest.TestCase):
    def test_a_run_makes_the_dark_pass_and_writes_the_cards_file_name(self) -> None:
        args = argparse.Namespace(commit="HEAD", base="http://site", pages=["/a/"], workers=1, fresh=False)
        dark = {"/a/": {"theme": {"375": "dark"}, "contrast": DIM}}
        with tempfile.TemporaryDirectory() as tmp:
            with (
                mock.patch.object(ux_measure, "CACHE", Path(tmp)),
                mock.patch.object(ux_measure.ux_page_cache, "html_digests", return_value={"/a/": "s1"}),
                mock.patch.object(ux_measure, "measure", return_value={"/a/": page()}),
                mock.patch.object(ux_measure, "check_links", return_value={"status": {}, "ids": {}}),
                mock.patch.object(ux_measure.ux_strict, "check_outbound", return_value={"external": {}, "hops": {}}),
                mock.patch.object(ux_dark, "measure", return_value=dark) as measure,
            ):
                path, result = ux_measure.run(args, lambda m: None)
            self.assertEqual([path], list(Path(tmp).glob("ux6-*.json")))
        self.assertEqual(("ux-6", 1), (result["rubric"], measure.call_count))
        self.assertIn("dark", result)
        acc = next(a for a in result["areas"] if a["key"] == "accessibility")
        self.assertEqual(100, acc["share"])


@unittest.skipUnless(base.chrome_found(), "no Chrome")
class Chrome(unittest.TestCase):
    def test_a_page_loads_dark_and_its_dim_text_is_judged(self) -> None:
        try:
            axe = ux_measure.axe_source(RUBRIC)
        except ux_measure.UxError as err:
            self.skipTest(f"axe-core not available: {err}")
        with tempfile.TemporaryDirectory() as tmp:
            (Path(tmp) / "p.html").write_text(PAGE, encoding="utf-8")
            server = http.server.ThreadingHTTPServer(("127.0.0.1", 0), functools.partial(Quiet, directory=tmp))
            threading.Thread(target=server.serve_forever, daemon=True).start()
            rubric = copy.deepcopy(RUBRIC)
            rubric["run"].update(settle_s=0, desktop_settle_s=0)
            ctx = {"rubric": rubric, "probe": ux_measure.PROBE.read_text(encoding="utf-8"), "axe": axe}
            try:
                got = ux_dark.measure_page(base.chrome(), f"http://127.0.0.1:{server.server_address[1]}/p.html", ctx)
            finally:
                server.shutdown()
        self.assertEqual({"375": "dark", "1280": "dark"}, got["theme"])
        bad = ux_dark.failing({"/p.html": got}, rubric)
        self.assertEqual({"375", "1280"}, set(bad.get("/p.html", {})), got["contrast"])


if __name__ == "__main__":
    unittest.main()
