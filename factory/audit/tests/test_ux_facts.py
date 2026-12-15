from __future__ import annotations

import argparse
import csv
import io
import sys
import unittest
from pathlib import Path
from typing import Any
from unittest import mock

sys.path[:0] = [
    str(p / "tools/hartlib/src") for p in Path(__file__).resolve().parents if (p / "tools/hartlib/src").is_dir()
][:1] or sys.exit(f"no tools/hartlib/src above {__file__}")
import hartlib.root  # noqa: E402

hartlib.root.use("factory/agent", "www/scripts")
import report_cards_v2 as v2  # noqa: E402
import report_cards_v2_measures as m2  # noqa: E402
import ux_changed  # noqa: E402
import ux_facts  # noqa: E402
import ux_measure  # noqa: E402

ROOT = hartlib.root.REPO_ROOT

FACTS = """id,text,pages,question,source,note
built,Neville Island &amp; the P&amp;LE in 1996–2000,/a/;/b/,q1,fr,
size,18 by 21 feet,/a/,q2,book;self,
"""
SOURCES = """id,title,kind,url
fr,Federal Register 1996,Federal Register,https://www.govinfo.gov/fr-1996.htm
book,"Radium City, U.S.A.",published,
self,The page itself,layout,https://www.hartrailroad.com/a/
"""
CHECKLIST = '[[question]]\nid = "q1"\n[[question]]\nid = "q2"\n[[question]]\nid = "q3"\n'
NAV = '<nav><a href="https://www.govinfo.gov/fr-1996.htm">FR</a></nav>'
SOURCES_LIST = (
    '<h2 id="sources">Sources</h2><ul><li><a href="https://www.govinfo.gov/fr-1996.htm#p2">FR</a></li>'
    "<li>Radium City, U.S.A., a book</li></ul><h2>Next</h2>"
)
PAGE_A = (
    "<html><head><title>18 by 21 feet</title></head><body><main><p>Neville Island &amp; the  P&amp;LE in"
    f" 1996-2000.</p><p>A room <b>18 by\n21</b> feet.</p>{SOURCES_LIST}</main></body></html>"
)
PAGE_B = (
    "<html><body><main><p>Neville Island &amp; the P&amp;LE in 1996&ndash;2000</p>"
    '<p>See <a href="http://www.govinfo.gov/fr-1996.htm">the notice</a>.</p></main></body></html>'
)


def register(facts: str = FACTS, sources: str = SOURCES, checklist: str = CHECKLIST) -> ux_facts.Register:
    files = {ux_facts.FACTS: facts, ux_facts.SOURCES: sources, ux_facts.CHECKLIST: checklist}
    return ux_facts.load(None, lambda _commit, rel: files[rel])


def judged(pages: dict[str, str], reg: ux_facts.Register | None = None) -> dict[str, Any]:
    return ux_facts.judge(reg or register(), {p: ux_facts.read_page(h, p) for p, h in pages.items()})


def whys(got: dict[str, Any]) -> list[tuple[str, str, str]]:
    return [(f["id"], f["page"], f["why"]) for f in got["failing_facts"]]


class Judge(unittest.TestCase):
    def test_a_fact_on_every_page_with_its_sources_listed_counts(self) -> None:
        got = judged({"/a/": PAGE_A, "/b/": PAGE_B})
        self.assertEqual([], whys(got))
        self.assertEqual((1.0, 2, 2), (got["content_answered_share"], got["facts_passed"], got["facts"]))

    def test_a_fact_missing_from_one_page_fails(self) -> None:
        got = judged({"/a/": PAGE_A, "/b/": PAGE_B.replace("1996&ndash;2000", "1996 to 2000")})
        self.assertEqual([("built", "/b/", "text not on the page")], whys(got))
        self.assertEqual(0.5, got["content_answered_share"])

    def test_a_source_not_cited_on_a_page_passes_and_is_reported_as_uncited(self) -> None:
        got = judged({"/a/": PAGE_A, "/b/": PAGE_B.replace("govinfo.gov/fr-1996", "govinfo.gov/fr-1997")})
        self.assertEqual([], whys(got))
        self.assertEqual(1.0, got["content_answered_share"])
        self.assertEqual([{"id": "built", "page": "/b/", "source": "fr"}], got["uncited"])
        self.assertIn("Uncited on a page (not scored): 1 facts, 1 citations", ux_facts.report(got))

    def test_with_a_sources_section_a_link_elsewhere_on_the_page_is_no_citation(self) -> None:
        page = PAGE_A.replace(SOURCES_LIST, "<h2>Sources</h2><ul><li>Radium City, U.S.A.</li></ul>" + NAV)
        page = page.replace("<main>", '<main><a href="https://www.govinfo.gov/fr-1996.htm">FR</a>')
        self.assertEqual(
            [{"id": "built", "page": "/a/", "source": "fr"}], judged({"/a/": page, "/b/": PAGE_B})["uncited"]
        )

    def test_a_link_in_the_nav_of_a_page_with_no_sources_section_is_no_citation(self) -> None:
        page = PAGE_B.replace('<p>See <a href="http://www.govinfo.gov/fr-1996.htm">the notice</a>.</p>', NAV)
        self.assertEqual(
            [{"id": "built", "page": "/b/", "source": "fr"}], judged({"/a/": PAGE_A, "/b/": page})["uncited"]
        )

    def test_a_source_with_no_url_is_found_by_its_title_and_a_page_cites_itself(self) -> None:
        self.assertEqual([], judged({"/a/": PAGE_A, "/b/": PAGE_B})["uncited"])
        got = judged({"/a/": PAGE_A.replace("Radium City, U.S.A., a book", "Radium City"), "/b/": PAGE_B})
        self.assertEqual([{"id": "size", "page": "/a/", "source": "book"}], got["uncited"])

    def test_a_source_with_neither_url_nor_title_fails(self) -> None:
        reg = register(sources=SOURCES.replace('"Radium City, U.S.A."', ""))
        got = judged({"/a/": PAGE_A, "/b/": PAGE_B}, reg)
        self.assertEqual([("size", "", f"source book not in {ux_facts.SOURCES} with a url or title")], whys(got))
        self.assertEqual(0.5, got["content_answered_share"])

    def test_a_fact_with_no_source_fails(self) -> None:
        got = judged({"/a/": PAGE_A, "/b/": PAGE_B}, register(FACTS.replace("q2,book;self", "q2,")))
        self.assertEqual([("size", "", "no source")], whys(got))

    def test_an_unknown_source_id_fails(self) -> None:
        reg = register(FACTS.replace("book;self", "book;nobody"))
        got = judged({"/a/": PAGE_A, "/b/": PAGE_B}, reg)
        self.assertEqual([("size", "", f"source nobody not in {ux_facts.SOURCES} with a url or title")], whys(got))
        self.assertEqual(0.5, got["content_answered_share"])

    def test_text_in_the_head_or_a_script_is_not_on_the_page(self) -> None:
        page = PAGE_A.replace("A room <b>18 by\n21</b> feet.", "<script>var s = '18 by 21 feet'</script>")
        got = judged({"/a/": page, "/b/": PAGE_B})
        self.assertEqual([("size", "/a/", "text not on the page")], whys(got))

    def test_text_in_a_noscript_block_is_not_on_the_page(self) -> None:
        page = PAGE_A.replace("A room <b>18 by\n21</b> feet.", "<noscript><p>A room 18 by 21 feet.</p></noscript>")
        got = judged({"/a/": page, "/b/": PAGE_B})
        self.assertEqual([("size", "/a/", "text not on the page")], whys(got))

    def test_a_question_is_answered_only_when_every_fact_is_present_and_one_with_none_counts_0(self) -> None:
        got = judged({"/a/": PAGE_A, "/b/": PAGE_B})
        self.assertEqual([{"id": "q3", "why": "no fact in the register"}], got["failing_questions"])
        self.assertEqual(2 / 3, got["audience_answered_share"])
        got = judged({"/a/": PAGE_A, "/b/": PAGE_B.replace("P&amp;LE", "PLE")})
        self.assertIn({"id": "q1", "why": "facts not present: built"}, got["failing_questions"])
        self.assertEqual(1 / 3, got["audience_answered_share"])

    def test_a_page_not_read_fails_its_facts(self) -> None:
        got = ux_facts.judge(register(), {"/a/": ux_facts.read_page(PAGE_A, "/a/"), "/b/": None})
        self.assertEqual([("built", "/b/", "page not read")], whys(got))

    def test_a_link_on_a_local_base_counts_as_the_public_site(self) -> None:
        page = ux_facts.read_page('<h2>Sources</h2><a href="/a/index.html">a</a>', "/b/", "http://127.0.0.1:8000")
        self.assertIn(ux_facts.canon("https://www.hartrailroad.com/a/"), page.cited)

    def test_dashes_quotes_entities_and_spaces_fold_alike(self) -> None:
        self.assertEqual(ux_facts.norm('It\'s 1996-2000 "here"'), ux_facts.norm("It’s 1996&mdash;2000  “here”"))


class Register(unittest.TestCase):
    def test_a_fact_pinned_to_the_primer_is_on_its_page_outside_the_noscript_copy(self) -> None:
        # why: the build adds the primer's text only in a <noscript> block (portal_nojs.add_primer_text)
        seen = ux_facts.read_page((ROOT / "www/briefing/index.html").read_text(encoding="utf-8"), "/briefing/").text
        pinned = [f for f in ux_facts.load().facts if "/briefing/" in f.pages]
        self.assertEqual([], [f.id for f in pinned if f.text not in seen])


class Fetch(unittest.TestCase):
    def test_a_page_that_does_not_answer_200_is_an_error_after_a_retry(self) -> None:
        with mock.patch.object(
            ux_facts.ux_page_cache, "served", side_effect=[None, (404, b""), (200, PAGE_A.encode())]
        ) as got:
            pages, errors = ux_facts.fetch("https://x.test", ["/a/", "/b/"], workers=1)
        self.assertEqual({"/a/": "facts: GET answered 404"}, errors)
        self.assertIsNone(pages["/a/"])
        self.assertIsNotNone(pages["/b/"])
        self.assertEqual(3, got.call_count)


class Card(unittest.TestCase):
    def test_the_card_rubric_is_ux_6_and_it_has_the_tiered_facts_pass(self) -> None:
        rubric, _ = v2.load()
        self.assertEqual("ux-6", rubric["options"]["ux_rubric"])
        self.assertIn("tiers", ux_measure.rubric_for("ux-6")["facts"])
        self.assertIn("facts", ux_measure.rubric_for("ux-5"))
        self.assertNotIn("facts", ux_measure.rubric_for("ux-4"))
        self.assertEqual(["Facts sourced", "Value to readers"], rubric["options"]["ux_scripted"])
        for name, key in ux_facts.AREAS.values():
            self.assertEqual([key], list(rubric["ux"][name]))

    def test_the_shares_come_from_the_run_and_the_answers_file_is_not_read(self) -> None:
        got = judged({"/a/": PAGE_A, "/b/": PAGE_B.replace("P&amp;LE", "PLE")})
        run = {
            "areas": [{"key": "links", "score": 10.0}, *ux_facts.card_areas(got)],
            "pages": {"/a/": {}},
            "facts": got,
        }
        measures = m2.ux_areas(run)
        self.assertEqual(
            {
                "ux_links",
                "ux_pages",
                "content_answered_share",
                "audience_answered_share",
                "content_items",
                "audience_items",
            },
            set(measures),
        )
        self.assertEqual((0.5, 1 / 3), (measures["content_answered_share"], measures["audience_answered_share"]))
        args = argparse.Namespace(skip_window=True, skip_machine=True, content=None)
        # why: the answers reader was deleted (D1214-af7a); it must not come back
        self.assertFalse(hasattr(m2, "content"))
        with (
            mock.patch.object(v2, "tree_measures", return_value={}),
        ):
            out = v2.measure(args, v2.load()[0])
        self.assertEqual({}, out["measures"]["machine"])

    def test_each_area_scores_as_the_card_table_scores_its_share(self) -> None:
        got = judged({"/a/": PAGE_A, "/b/": PAGE_B.replace("P&amp;LE", "PLE")})
        areas = {a["key"]: a for a in ux_facts.card_areas(got)}
        table = v2.load()[0]["ux"]
        self.assertEqual(
            round(v2.table_score(0.5, table["Facts sourced"]["content_answered_share"]), 2), areas["facts"]["score"]
        )
        self.assertEqual(
            "1 of 2 facts sourced and on every page (factory/data/site_facts.csv)", areas["facts"]["measured"]
        )


class Measure(unittest.TestCase):
    def run_facts(self, pages: list[str] | None) -> dict[str, Any]:
        result: dict[str, Any] = {"areas": [], "errors": {}}
        fake = {**judged({"/a/": PAGE_A, "/b/": PAGE_B}), "errors": {"/b/": "facts: GET answered 500"}}
        args = argparse.Namespace(pages=pages, base="https://x.test")
        with mock.patch.object(ux_facts, "measure", return_value=fake) as measure:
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


UX6 = ux_facts.tier_weights(ux_measure.rubric_for("ux-6")["facts"]) or {}
TIERED = """id,text,pages,question,source,note
built,Neville Island &amp; the P&amp;LE in 1996–2000,/a/;/b/,q1,wiki,
size,18 by 21 feet,/a/,q2,book;wiki,
"""
WIKI = "wiki,Neville Island,wikipedia,https://en.wikipedia.org/wiki/Neville_Island\n"


class Tiers(unittest.TestCase):
    def tiered(self, pages: dict[str, str], facts: str = TIERED, sources: str = SOURCES + WIKI) -> dict[str, Any]:
        reg = register(facts, sources)
        return ux_facts.judge(reg, {p: ux_facts.read_page(h, p) for p, h in pages.items()}, UX6)

    def test_ux6_rates_each_tier_by_its_toml_weight(self) -> None:
        self.assertEqual((1.0, 1.0, 0.85, 0.5), (UX6["ICC"], UX6["layout"], UX6["press"], UX6["wikipedia"]))

    def test_every_kind_the_register_defines_has_a_tier(self) -> None:
        cols = (ROOT / ux_facts.SOURCES.replace(".csv", ".columns.csv")).read_text(encoding="utf-8")
        row = next(r for r in csv.DictReader(io.StringIO(cols)) if r["column"] == "kind")
        self.assertEqual(sorted(row["values"].split(";")), sorted(UX6))

    def test_a_fact_earns_its_source_tier_weight(self) -> None:
        got = self.tiered({"/a/": PAGE_A, "/b/": PAGE_B}, TIERED.replace("book;wiki", "wiki"))
        self.assertEqual((0.5, 1.0, 2), (got["content_answered_share"], got["facts_credit"], got["facts_passed"]))

    def test_a_fact_takes_its_best_source(self) -> None:
        got = self.tiered({"/a/": PAGE_A, "/b/": PAGE_B})
        self.assertEqual(0.5 + 0.85, got["facts_credit"])
        self.assertAlmostEqual(1.35 / 2, got["content_answered_share"])

    def test_a_fact_missing_from_a_named_page_earns_0(self) -> None:
        got = self.tiered({"/a/": PAGE_A, "/b/": PAGE_B.replace("1996&ndash;2000", "1996 to 2000")})
        self.assertEqual((0.85, 1), (got["facts_credit"], got["facts_passed"]))
        self.assertEqual([("built", "/b/", "text not on the page")], whys(got))

    def test_a_kind_no_tier_rates_stops_the_run(self) -> None:
        with self.assertRaisesRegex(ux_facts.UxError, r"no tier in the rubric for the kind of self \('web'\)"):
            self.tiered({"/a/": PAGE_A}, sources=SOURCES.replace(",layout,", ",web,"))

    def test_a_kind_in_two_tiers_or_a_weight_past_1_is_refused(self) -> None:
        two = {"tiers": {"a": {"weight": 1, "kinds": ["ICC"]}, "b": {"weight": 0.5, "kinds": ["ICC"]}}}
        with self.assertRaisesRegex(ux_facts.UxError, "in two tiers"):
            ux_facts.tier_weights(two)
        with self.assertRaisesRegex(ux_facts.UxError, "not a number from 0 to 1"):
            ux_facts.tier_weights({"tiers": {"a": {"weight": 1.5, "kinds": ["ICC"]}}})

    def test_ux5_counts_every_sourced_fact_as_1(self) -> None:
        self.assertIsNone(ux_facts.tier_weights(ux_measure.rubric_for("ux-5")["facts"]))
        got = ux_facts.judge(
            register(TIERED, SOURCES + WIKI),
            {p: ux_facts.read_page(h, p) for p, h in {"/a/": PAGE_A, "/b/": PAGE_B}.items()},
        )
        self.assertEqual((1.0, 2.0), (got["content_answered_share"], got["facts_credit"]))

    def test_a_rubric_with_no_facts_pass_is_refused_before_any_read(self) -> None:
        with mock.patch.object(ux_facts, "measure") as read, mock.patch("sys.stderr") as err:
            self.assertEqual(1, ux_facts.main(["--rubric", "ux-4"]))
        read.assert_not_called()
        self.assertIn("rubric ux-4 has no facts pass", "".join(c.args[0] for c in err.write.call_args_list))

    def test_the_card_line_shows_the_weighted_credit(self) -> None:
        got = self.tiered({"/a/": PAGE_A, "/b/": PAGE_B})
        self.assertEqual("Facts sourced: 2 of 2 (weighted by source tier: 1.35) (0.675)", ux_facts.report(got)[0])


class Changed(unittest.TestCase):
    def check(self, head: str, base: str) -> list[str]:
        files = {"HEAD": {"www/a/index.html": head}, "base": {"www/a/index.html": base}}
        sources = ux_changed.Sources(
            lambda commit, path: files[commit].get(path),
            list,
            disk=lambda f: None,
            facts=ux_changed.facts_check(register()),
        )
        got = ux_changed.check(["www/a/index.html"], "base", sources, ux_changed.card_areas())[0]
        return [f for f in got if "facts" in f]

    def test_a_change_that_drops_a_fact_fails_make_ready(self) -> None:
        got = self.check(PAGE_A.replace("18 by\n21", "eighteen by 21"), PAGE_A)
        self.assertEqual(["www/a/index.html: facts 0 -> 1 faults: fact size: text not on the page"], got)

    def test_a_fault_the_page_had_before_is_not_new(self) -> None:
        old = PAGE_A.replace("18 by\n21", "eighteen by 21")
        self.assertEqual([], self.check(old.replace("<main>", "<main><p>New words.</p>"), old))

    def test_a_new_page_without_its_fact_fails(self) -> None:
        old = PAGE_A.replace("18 by\n21", "eighteen by 21")
        self.assertEqual(["www/a/index.html: new page, facts: fact size: text not on the page"], self.new_page(old))

    def new_page(self, head: str) -> list[str]:
        sources = ux_changed.Sources(
            lambda commit, path: head if commit == "HEAD" else None,
            list,
            disk=lambda f: None,
            facts=ux_changed.facts_check(register()),
        )
        return [
            f
            for f in ux_changed.check(["www/a/index.html"], "base", sources, ux_changed.card_areas())[0]
            if "facts" in f
        ]


if __name__ == "__main__":
    unittest.main()
