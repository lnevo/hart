# why: wiki/projects/headquarters.md lanes T6 and T9: AA in every palette, light and dark, and a lamp coloured by its state

import os
import sys
import tempfile
import threading
import unittest
from concurrent.futures import ThreadPoolExecutor
from functools import partialmethod
from pathlib import Path
from typing import Any
from unittest import mock

sys.path[:0] = [
    str(p / "tools/hartlib/src") for p in Path(__file__).resolve().parents if (p / "tools/hartlib/src").is_dir()
][:1] or sys.exit(f"no tools/hartlib/src above {__file__}")
import hartlib.root  # noqa: E402

hartlib.root.use("www/scripts")
import admin_contrast as sweep  # noqa: E402
import test_ux_measure as base  # noqa: E402


# why: no page has a palette picker now, so the quick set is each page's own palette; HART_CONTRAST_FULL=1 leaves the list empty (same sweep)
QUICK = ["default"]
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


@unittest.skipUnless(base.chrome_found(), "no Chrome")
class Rendered(unittest.TestCase):
    # why: one Chrome sweeps every page once, four at a time, and both tests read it; the lamps are read as each view ends
    report: dict[str, Any]
    lamps: dict[str, list[list[str]]]

    @classmethod
    def setUpClass(cls) -> None:
        palettes = [] if os.environ.get("HART_CONTRAST_FULL") else QUICK
        cls.lamps = {}
        sweep_page = sweep.sweep_page

        def swept(tab: Any, page: tuple[str, str], theme: str, *rest: Any) -> Any:
            rows = sweep_page(tab, page, theme, *rest)
            if page[1] in sweep.PAINT_LAMPS:
                cls.lamps[f"{page[1]} {theme}"] = tab.eval(
                    "[...document.querySelectorAll('[data-lamp]')].map(e => [e.dataset.lamp, getComputedStyle(e).color])"
                )
            return rows

        with base.shared_chrome(), mock.patch.object(sweep, "sweep_page", swept), ThreadPoolExecutor(4) as pool:
            views = pool.map(lambda page: sweep.run([page], list(sweep.THEMES), palettes, None), sweep.PAGES)
            cls.report = {page: themes for view in views for page, themes in view.items()}

    def test_no_admin_page_falls_below_aa_in_any_palette(self) -> None:
        self.assertEqual(
            {(p, t) for p in sweep.PAGES for t in sweep.THEMES}, {(p, t) for p in self.report for t in self.report[p]}
        )
        bad = {
            f"{page}/{pid}/{theme}": [f"{kind} {r['ratio']:.2f} {r['el']}" for kind in sweep.KINDS for r in b[kind]]
            for page, themes in self.report.items()
            for theme, pals in themes.items()
            for pid, b in pals.items()
            if sweep.count(b)
        }
        self.assertEqual(bad, {})

    def test_a_page_that_never_becomes_ready_is_named(self) -> None:
        # why: the body of this Response never ends, so the page's read of it stays outstanding
        with tempfile.TemporaryDirectory() as site, mock.patch.object(sweep, "READY_S", 1):
            page = Path(site) / "admin/rules/index.html"
            page.parent.mkdir(parents=True)
            page.write_text("<!doctype html><p>x</p><script>new Response(new ReadableStream()).text()</script>")
            with self.assertRaisesRegex(
                sweep.ux_cdp.CdpError, r"/admin/rules/ never became ready in 1 s, waiting on 1 fetch"
            ):
                sweep.run(["rules"], ["light"], ["default"], None, Path(site))

    def test_a_page_that_holds_a_request_is_swept_without_its_load_event(self) -> None:
        # why: the image never answers, so goto holds it and the load event never comes
        release = threading.Event()

        class Hanging(sweep.Quiet):
            def do_GET(self) -> None:
                if self.path == "/never.png":
                    release.wait(30)
                else:
                    super().do_GET()

        goto = partialmethod(sweep.ux_cdp.Tab.goto, timeout=1)
        with tempfile.TemporaryDirectory() as site:
            page = Path(site) / "admin/rules/index.html"
            page.parent.mkdir(parents=True)
            page.write_text('<!doctype html><p>x</p><img src="/never.png" alt="">')
            with mock.patch.object(sweep, "Quiet", Hanging), mock.patch.object(sweep.ux_cdp.Tab, "goto", goto):
                with mock.patch.object(sweep, "READY_S", 3), mock.patch.object(sweep.ux_cdp, "QUIET_S", 0.5):
                    try:
                        report = sweep.run(["rules"], ["light"], ["default"], None, Path(site))
                    finally:
                        release.set()
        self.assertEqual(list(report), ["rules"])

    def test_text_shown_after_an_indexeddb_call_is_measured(self) -> None:
        # why: the transaction is kept alive for 1 s with the DOM still, then pale text appears, as vpn shows its button
        script = """const open = indexedDB.open("t", 1);
            open.onupgradeneeded = () => open.result.createObjectStore("k");
            open.onsuccess = () => {
              const tx = open.result.transaction("k"), end = Date.now() + 1000;
              const again = () => { if (Date.now() < end) tx.objectStore("k").get(1).onsuccess = again; };
              again();
              tx.oncomplete = () => { document.body.innerHTML = "<p id='late' style='color:#eee'>late</p>"; };
            };"""
        with tempfile.TemporaryDirectory() as site:
            page = Path(site) / "admin/rules/index.html"
            page.parent.mkdir(parents=True)
            page.write_text(f"<!doctype html><body style='background:#fff'><script>{script}</script>")
            report = sweep.run(["rules"], ["light"], ["default"], None, Path(site))
        rows = [r["el"] for pal in report["rules"]["light"].values() for r in pal["text"]]
        self.assertTrue(any("late" in el for el in rows), rows)

    def test_a_status_lamp_takes_its_colour_from_its_state(self) -> None:
        # why: the lamp colours come from data-lamp alone; each state needs one colour, and no two states may share one
        self.assertEqual({f"{p} {t}" for p in sweep.PAINT_LAMPS for t in sweep.THEMES}, set(self.lamps))
        for where, got in self.lamps.items():
            colours: dict[str, set[str]] = {s: set() for s in STATES}
            for state, colour in got:
                colours[state].add(colour)
            for state, found in colours.items():
                self.assertEqual(len(found), 1, f"{where}: a {state} lamp shows {sorted(found)}")
            picked = [next(iter(c)) for c in colours.values()]
            self.assertEqual(len(set(picked)), len(picked), f"{where}: two states share a colour {picked}")


if __name__ == "__main__":
    unittest.main()
