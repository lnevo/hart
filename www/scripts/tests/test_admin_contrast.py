# why: wiki/projects/headquarters.md lanes T6 and T9: AA in every palette, light and dark, and a lamp coloured by its state

import os
import sys
import time
import unittest
from pathlib import Path
from typing import Any
from unittest import mock

sys.path[:0] = [
    str(p / "tools/hartlib/src") for p in Path(__file__).resolve().parents if (p / "tools/hartlib/src").is_dir()
][:1] or sys.exit(f"no tools/hartlib/src above {__file__}")
import hartlib.root  # noqa: E402

hartlib.root.use("www/scripts")
import admin_contrast as sweep  # noqa: E402
import ux_cdp  # noqa: E402


def chrome_found() -> bool:
    try:
        ux_cdp.find_chrome()
    except ux_cdp.CdpError:
        return False
    return True


# why: the department palettes and the two light-on-dark extremes are the quick set; HART_CONTRAST_FULL=1 runs every palette on every page
QUICK = ["default", "blueprint", "dispatch", "night-slate", "vellum", "timetable", "pine"]
STATES = {"on", "off", "unknown"}


class Failures(unittest.TestCase):
    def test_failures_keeps_the_worst_first_and_each_pair_once(self) -> None:
        row = {"el": "a", "fg": "#111111", "bg": "#222222", "need": 4.5}
        got = sweep.failures(
            {"text": [{**row, "ratio": 3.0}, {**row, "ratio": 1.2}, {**row, "ratio": 4.6}], "ui": [], "focus": []}
        )
        self.assertEqual([r["ratio"] for r in got["text"]], [1.2])

    def test_a_ui_row_is_judged_by_its_own_need(self) -> None:
        got = sweep.failures(
            {"text": [], "ui": [{"el": "b", "parts": "p", "bg": "#000000", "ratio": 3.2, "need": 3}], "focus": []}
        )
        self.assertEqual(got["ui"], [])


@unittest.skipUnless(chrome_found(), "no Chrome")
class Rendered(unittest.TestCase):
    # why: one site server and one Chrome serve both tests; starting each takes seconds and neither test changes them
    site: Any
    port: int
    browser: Any

    @classmethod
    def setUpClass(cls) -> None:
        cls.site, cls.port = sweep.serve(sweep.WWW)
        cls.addClassCleanup(cls.site.shutdown)
        cls.browser = ux_cdp.Browser()
        cls.addClassCleanup(cls.browser.__exit__, None, None, None)
        cls.browser.__enter__()

    def test_no_admin_page_falls_below_aa_in_any_palette(self) -> None:
        palettes = [] if os.environ.get("HART_CONTRAST_FULL") else QUICK
        shared_site = mock.Mock(shutdown=lambda: None, server_close=lambda: None)
        shared_browser = mock.MagicMock()
        shared_browser.__enter__.return_value = self.browser
        with (
            mock.patch.object(sweep, "serve", return_value=(shared_site, self.port)),
            mock.patch.object(sweep.ux_cdp, "Browser", return_value=shared_browser),
        ):
            report = sweep.run(list(sweep.PAGES), list(sweep.THEMES), palettes, None)
        bad = {
            f"{page}/{pid}/{theme}": [f"{kind} {r['ratio']:.2f} {r['el']}" for kind in sweep.KINDS for r in b[kind]]
            for page, themes in report.items()
            for theme, pals in themes.items()
            for pid, b in pals.items()
            if sweep.count(b)
        }
        self.assertEqual(bad, {})

    def test_a_status_lamp_takes_its_colour_from_its_state_not_the_palette(self) -> None:
        port, browser = self.port, self.browser
        seen: dict[tuple[str, str], dict[str, set[str]]] = {}
        for path in sweep.PAINT_LAMPS:
            for theme in sweep.THEMES:
                tab = browser.tab(sweep.WIDTH, False)
                try:
                    tab.goto(f"http://127.0.0.1:{port}{path}?theme={theme}")
                    time.sleep(0.6)
                    palettes = tab.eval(sweep.LIST_PALETTES)["all"] or [
                        ""
                    ]  # why: pages have no picker; paint the one palette
                    colours: dict[str, set[str]] = {s: set() for s in STATES}
                    for pid in palettes:
                        if pid:
                            tab.eval(sweep.SET_PALETTE % repr(pid).replace("'", '"'))
                        time.sleep(0.15)
                        tab.eval(f"(() => {{ {sweep.PAINT_LAMPS[path]}; }})()")
                        got = tab.eval(
                            "[...document.querySelectorAll('[data-lamp]')]"
                            ".map(e => [e.dataset.lamp, getComputedStyle(e).color])"
                        )
                        for state, colour in got:
                            colours[state].add(colour)
                    seen[(path, theme)] = colours
                finally:
                    tab.close()
        for (path, theme), colours in seen.items():
            where = f"{path} {theme}"
            for state, found in colours.items():
                self.assertEqual(len(found), 1, f"{where}: a {state} lamp shows {sorted(found)} across palettes")
            picked = [next(iter(c)) for c in colours.values()]
            self.assertEqual(len(set(picked)), len(picked), f"{where}: two states share a colour {picked}")


if __name__ == "__main__":
    unittest.main()
