"""Headquarters pages: wiki/projects/headquarters.md."""

import re
import sys
import unittest
from pathlib import Path

sys.path[:0] = [
    str(p / "tools/hartlib/src") for p in Path(__file__).resolve().parents if (p / "tools/hartlib/src").is_dir()
][:1] or sys.exit(f"no tools/hartlib/src above {__file__}")
import hartlib.root  # noqa: E402

hartlib.root.use("www/scripts")
import check_portal_build as links  # noqa: E402
from portal_common import LEAK_PATTERNS  # noqa: E402

ROOT = hartlib.root.REPO_ROOT
WWW = ROOT / "www"
PRIVATE_ADDRESS = re.compile(r"\b(?:10\.\d{1,3}|192\.168|172\.(?:1[6-9]|2\d|3[01]))\.\d{1,3}\.\d{1,3}\b")
PAGES = {
    "admin/index.html": "/admin/",
    "admin/super/index.html": "/admin/super/",
    "admin/eng/index.html": "/admin/eng/",
    "admin/signals/index.html": "/admin/signals/",
    "admin/rules/index.html": "/admin/rules/",
    "admin/ops/index.html": "/admin/ops/",
    "admin/orgchart.html": "/admin/orgchart.html",
}
ANCHORS = {
    "admin/index.html": ("decisions", "locos", "pools"),
    "admin/super/index.html": ("projects", "cards", "sessions", "lanes", "prs", "deploys", "news"),
    "admin/eng/index.html": ("builds",),
    "admin/signals/index.html": ("network", "status", "alerts", "latency"),
    "admin/rules/index.html": ("enforcement",),
    "admin/ops/index.html": ("remote",),
    "admin/orgchart.html": ("dr", "finance", "me", "pr", "so"),
}


def _ids(text: str) -> set[str]:
    parser = links._Ids()
    parser.feed(text)
    return parser.ids


class HeadquartersPages(unittest.TestCase):
    def test_decisions_page_reads_the_feed_and_the_answers_with_the_headers_the_api_wants(self) -> None:
        # why: lane T11b: the page is noindex and takes every colour from the tokens file
        page = (WWW / "admin/decisions/index.html").read_text(encoding="utf-8")
        script = (WWW / "admin/decisions.js").read_text(encoding="utf-8")
        self.assertIn('name="robots" content="noindex, nofollow"', page)
        self.assertIn('src="/admin/decisions.js"', page)
        self.assertIsNone(re.search(r"#[0-9a-fA-F]{3,8}\b", page))
        self.assertIn("/status/data/summary.json", script)
        self.assertIn('"X-Requested-With": "hart"', script)
        self.assertIn('type: "info"', script)
        self.assertIn("no-cache", script)
        self.assertIn("/admin/decisions/#", (WWW / "admin/index.html").read_text(encoding="utf-8"))

    def test_leak_check_allows_only_the_r26_phrase(self) -> None:
        self.assertIsNone(LEAK_PATTERNS.search("it counts like localhost."))
        self.assertIsNotNone(LEAK_PATTERNS.search("open http://localhost:8080/"))
        self.assertIn("it counts like localhost.", (WWW / "admin/rules/index.html").read_text(encoding="utf-8"))

    def test_pages_sit_on_the_department_paths(self) -> None:
        for rel in PAGES:
            self.assertTrue((WWW / rel).is_file(), rel)
        self.assertFalse((WWW / "admin/org").is_dir())
        self.assertFalse((WWW / "admin/hq").exists())

    def test_each_page_is_noindex_and_names_no_lan_address(self) -> None:
        for rel in PAGES:
            text = (WWW / rel).read_text(encoding="utf-8")
            self.assertIn('name="robots" content="noindex, nofollow"', text, rel)
            self.assertNotIn("/admin/hq", text, rel)
            self.assertIsNone(LEAK_PATTERNS.search(text), rel)
            self.assertEqual(PRIVATE_ADDRESS.findall(text), [], rel)
            self.assertNotRegex(text, r'netdata\.json"\s*:\s*\{')

    def test_superintendent_summary_shows_the_clean_merge_percent_beside_merges(self) -> None:
        text = (WWW / "admin/super/index.html").read_text(encoding="utf-8")
        self.assertRegex(
            text, r'id="ribbon-merges" href="#activity">[^<]*</a><a class="rtile" id="ribbon-clean" href="#activity">'
        )
        self.assertIn("flow.rate_today", text)

    def test_signals_tiles_keep_their_chart_when_live_figures_fill_them(self) -> None:
        text = (WWW / "admin/signals/index.html").read_text(encoding="utf-8")
        body = text[text.index("function hartFillStat(") : text.index("function hartWasLive(")]
        self.assertNotIn("svg.remove()", body, "a live fill must redraw the tile's chart, not delete it")
        self.assertIn("hartSpark(svg, series)", body)

    def test_live_figures_still_fetch_status_data(self) -> None:
        for rel in PAGES:
            if rel == "admin/eng/index.html":
                continue
            text = (WWW / rel).read_text(encoding="utf-8")
            self.assertIn("/status/data/", text, rel)

    def test_sign_out_sessions_and_pocket_id_stay(self) -> None:
        landing = (WWW / "admin/index.html").read_text(encoding="utf-8")
        self.assertIn("https://www.hartrailroad.com/oauth2/sign_out?rd=/admin/", landing)
        self.assertIn("https://www.hartrailroad.com/sessions/admin/", landing)
        signals = (WWW / "admin/signals/index.html").read_text(encoding="utf-8")
        self.assertIn("https://auth.hartrailroad.com/", signals)
        ops = (WWW / "admin/ops/index.html").read_text(encoding="utf-8")
        self.assertIn("https://www.hartrailroad.com/sessions/admin/", ops)
        self.assertIn('id="remote"', ops)

    def test_superintendent_lanes_keep_their_bars_when_the_live_table_replaces_the_sample(self) -> None:
        text = (WWW / "admin/super/index.html").read_text(encoding="utf-8")
        self.assertIn(
            'hqTable(["Project", "Lane", hqLaneScale(now)', text, "the live table keeps the time scale column"
        )
        self.assertIn('mount(hqLanesHost, "super-lanes"', text, "the lanes bar has its own saved choice")
        filters = (WWW / "admin/filters.js").read_text(encoding="utf-8")
        self.assertIn('key === "super-lanes" ? "project"', filters, "lanes default to grouped by project")
        self.assertIn("hqLaneBar(l, now)", text, "each live lane row gets a bar")
        self.assertIn('class: "trackway"', text)

    def test_anchors_the_addresses_name(self) -> None:
        for rel, ids in ANCHORS.items():
            found = _ids((WWW / rel).read_text(encoding="utf-8"))
            for anchor in ids:
                self.assertIn(anchor, found, f"{rel} #{anchor}")

    def test_internal_links_resolve_in_the_site_tree(self) -> None:
        missing = []
        for rel in PAGES:
            page = WWW / rel
            parser = links._Links()
            parser.feed(page.read_text(encoding="utf-8"))
            for ref in parser.found:
                if ref.startswith("/status/"):
                    continue
                target = links._target(ref, page.parent, WWW)
                if target is not None and not links._resolves(target, WWW):
                    missing.append(f"{rel}: {ref}")
        self.assertEqual(missing, [])

    def test_site_deploy_leaves_status_data_in_place(self) -> None:
        script = (WWW / "scripts/deploy_hartrailroad.sh").read_text(encoding="utf-8")
        self.assertIn("--filter='P /status/'", script)


if __name__ == "__main__":
    unittest.main()
