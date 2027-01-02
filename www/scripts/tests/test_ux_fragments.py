"""Link fragments read from the rendered page in Chrome, ux_measure.FRAGMENT_RULE (archive/history/wiki/projects/ux-eight.md, U-L0b)."""

from __future__ import annotations

import functools
import http.server
import sys
import tempfile
import threading
import unittest
from pathlib import Path
from typing import Any

sys.path[:0] = [
    str(p / "tools/hartlib/src") for p in Path(__file__).resolve().parents if (p / "tools/hartlib/src").is_dir()
][:1] or sys.exit(f"no tools/hartlib/src above {__file__}")
import hartlib.root  # noqa: E402

hartlib.root.use("www/scripts", "factory/agent")
hartlib.root.use("www/scripts/tests")
import ux_measure  # noqa: E402
import test_ux_measure as base  # noqa: E402

TABS = (
    '<main><div role="tablist">'
    '<button role="tab" data-cat="one">One</button><button role="tab" data-cat="two">Two</button></div>'
    "<script>const cat = ['one', 'two'].includes(location.hash.slice(1)) ? location.hash.slice(1) : 'one';"
    " document.querySelectorAll('[role=tab]').forEach((t) => t.setAttribute('aria-selected',"
    " String(t.dataset.cat === cat)))</script></main>"
)
FIXTURES = {
    "plain.html": base.page('<main><h2 id="here">Here</h2></main>'),
    "script-id.html": base.page(
        "<main><h2>Late</h2><script>setTimeout(() => { document.querySelector('h2').id = 'late' }, 100)</script></main>"
    ),
    # why: like /photos/: the tab is chosen from location.hash, and an unknown hash opens the first tab
    "tabs.html": base.page(TABS),
    # why: the state values on chosen elements that are not tabs, and the class and aria-* values of a chosen tab
    "states.html": base.page(
        '<nav><a href="/" aria-current="page" class="page">Home</a></nav><main><div role="tablist">'
        '<button role="tab" aria-selected="true" class="step" aria-controls="panel" data-cat="one">One</button></div>'
        '<div role="listbox"><span role="option" aria-selected="true" data-cat="location">Here</span></div>'
        '<div id="panel" role="tabpanel">Panel</div></main>'
    ),
    # why: like a crew sheet's #print: the page reads the hash, acts and takes it out of the address
    "consume.html": base.page(
        "<main><p>Sheet</p><script>if (location.hash === '#print') history.replaceState(null, '', location.pathname)"
        "</script></main>"
    ),
}


@unittest.skipUnless(base.chrome_found(), "no Chrome")
class Fragments(unittest.TestCase):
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
        cls.base = f"http://127.0.0.1:{cls.server.server_address[1]}"

    @classmethod
    def tearDownClass(cls) -> None:
        cls.server.shutdown()
        cls.tmp.cleanup()

    def navigation(
        self, targets: list[str], measured: dict[str, list[str]] | None = None, settle_s: float = 0
    ) -> tuple[list[str], Any]:
        links = [{"url": f"{self.base}/{t.split('#')[0]}", "fragment": t.split("#")[1], "same": False} for t in targets]
        pages = {"/src.html": base.Rules().page_data(links={"links": links, "ids": []})}
        for path, ids in (measured or {}).items():
            pages[path] = base.Rules().page_data(links={"links": [], "ids": ids})
        run_cfg = {**base.RUBRIC["run"], "settle_s": settle_s}
        with base.shared_chrome():
            linked = ux_measure.check_links(pages, self.base, 2, run_cfg)
        return ux_measure.faults("/src.html", pages["/src.html"], linked, base.RUBRIC)["navigation"], linked

    def test_an_id_a_script_adds_after_load_counts(self) -> None:
        got, linked = self.navigation(["script-id.html#late", "plain.html#here", "plain.html#gone"], settle_s=0.5)
        self.assertEqual([f"no id for {self.base}/plain.html#gone"], got)
        self.assertEqual([], ux_measure.unreached(linked))

    def test_a_hash_routed_tab_counts_and_an_unknown_tab_does_not(self) -> None:
        got, _ = self.navigation(["tabs.html#two", "tabs.html#one", "tabs.html#three"])
        self.assertEqual([f"no id for {self.base}/tabs.html#three"], got)

    def test_a_measured_target_keeps_its_rendered_ids_and_is_loaded_for_a_tab(self) -> None:
        got, linked = self.navigation(["tabs.html#two", "tabs.html#kept", "tabs.html#three"], {"/tabs.html": ["kept"]})
        self.assertEqual([f"no id for {self.base}/tabs.html#three"], got)
        self.assertEqual({"two": True, "three": False}, linked["handled"][f"{self.base}/tabs.html"])

    def test_a_state_value_on_a_chosen_element_is_not_a_tab_name(self) -> None:
        got, _ = self.navigation(
            ["states.html#" + f for f in ("page", "true", "step", "location", "tab", "one", "panel")]
        )
        dead = sorted(("page", "true", "step", "location", "tab"))
        self.assertEqual([f"no id for {self.base}/states.html#{f}" for f in dead], got)

    def test_a_hash_the_page_consumes_counts_and_one_it_leaves_does_not(self) -> None:
        got, _ = self.navigation(["consume.html#print", "consume.html#other"])
        self.assertEqual([f"no id for {self.base}/consume.html#other"], got)


if __name__ == "__main__":
    unittest.main()
