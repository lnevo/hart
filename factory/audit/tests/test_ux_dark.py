"""Dark contrast run of make ux-measure: wiki/projects/ux-aa.md (UA-4)."""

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
from unittest import mock

sys.path[:0] = [
    str(p / "tools/hartlib/src") for p in Path(__file__).resolve().parents if (p / "tools/hartlib/src").is_dir()
][:1] or sys.exit(f"no tools/hartlib/src above {__file__}")
import hartlib.root  # noqa: E402

hartlib.root.use("factory/agent")
import report_cards_v2_measures  # noqa: E402
import ux_cdp  # noqa: E402
import ux_dark  # noqa: E402
import ux_measure  # noqa: E402
import ux_remote  # noqa: E402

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


def chrome_found() -> bool:
    try:
        ux_cdp.find_chrome()
    except (ux_cdp.CdpError, OSError):
        return False
    return True


class Untouched(unittest.TestCase):
    def test_the_card_reads_only_its_own_prefix_and_the_default_names_stay(self) -> None:
        self.assertEqual({"ux-1": "ux", "ux-2": "ux2", "ux-3": "ux3"}, ux_measure.PREFIX)
        self.assertEqual("ux-3", ux_measure.DEFAULT)
        with tempfile.TemporaryDirectory() as tmp:
            cache = Path(tmp)
            name = ux_dark.out_name("0123456789abcdef", "0123456789")
            self.assertEqual("uxdark-0123456789ab-0123456789.json", name)
            (cache / name).write_text("{}", encoding="utf-8")
            for prefix in ux_measure.PREFIX.values():
                self.assertEqual([], list(cache.glob(f"{prefix}-*.json")))
            self.assertEqual({}, report_cards_v2_measures.ux(cache, "ux3", "ux-3"))

    def test_a_dark_result_name_is_copied_back_from_the_box(self) -> None:
        for name in (
            "uxdark-0123456789ab-0123456789.json",
            "ux3-0123456789ab-0123456789.json",
            "ux-0123456789ab-0123456789.json",
        ):
            self.assertTrue(ux_remote.NAME.fullmatch(name), name)

    def test_the_init_script_stores_the_choice_theme_js_reads(self) -> None:
        theme_js = (hartlib.root.REPO_ROOT / "www/js/theme.js").read_text(encoding="utf-8")
        key = re.search(r'var KEY = "([^"]+)"', theme_js)
        self.assertIsNotNone(key)
        self.assertIn(f"setItem('{key.group(1)}', 'dark')" if key else "", ux_dark.INIT)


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

    def test_the_default_run_writes_the_cards_file_name(self) -> None:
        args = argparse.Namespace(rubric="ux-3")
        self.assertEqual("ux3", ux_measure.PREFIX[getattr(args, "rubric", ux_measure.DEFAULT)])


@unittest.skipUnless(chrome_found(), "no Chrome")
class Chrome(unittest.TestCase):
    def test_a_page_loads_dark_and_its_dim_text_is_judged(self) -> None:
        try:
            axe = ux_measure.axe_source(ux_measure.load_rubric())
        except ux_measure.UxError as err:
            self.skipTest(f"axe-core not available: {err}")
        with tempfile.TemporaryDirectory() as tmp:
            (Path(tmp) / "p.html").write_text(PAGE, encoding="utf-8")
            server = http.server.ThreadingHTTPServer(("127.0.0.1", 0), functools.partial(Quiet, directory=tmp))
            threading.Thread(target=server.serve_forever, daemon=True).start()
            rubric = copy.deepcopy(ux_measure.rubric_for(ux_measure.DEFAULT))
            rubric["run"].update(settle_s=0, desktop_settle_s=0)
            ctx = {"rubric": rubric, "probe": ux_measure.PROBE.read_text(encoding="utf-8"), "axe": axe}
            try:
                with ux_cdp.Browser() as browser:
                    got = ux_dark.measure_page(browser, f"http://127.0.0.1:{server.server_address[1]}/p.html", ctx)
            finally:
                server.shutdown()
        self.assertEqual({"375": "dark", "1280": "dark"}, got["theme"])
        bad = ux_dark.failing({"/p.html": got}, rubric)
        self.assertEqual({"375", "1280"}, set(bad.get("/p.html", {})), got["contrast"])


if __name__ == "__main__":
    unittest.main()
