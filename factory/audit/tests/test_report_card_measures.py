"""Rescore measures and UX slices, wiki/projects/scores-uplift.md (lane S-L6)."""

from __future__ import annotations

import io
import json
import sys
import tomllib
import unittest
from contextlib import redirect_stderr, redirect_stdout
from pathlib import Path
from typing import Any

sys.path[:0] = [
    str(p / "tools/hartlib/src") for p in Path(__file__).resolve().parents if (p / "tools/hartlib/src").is_dir()
][:1] or sys.exit(f"no tools/hartlib/src above {__file__}")
import hartlib.root  # noqa: E402

hartlib.root.use("factory/agent")
import report_card_measures as rcm  # noqa: E402

CARDS = [
    {"id": "data", "title": "Data", "wiki": "wiki/report-cards.md#data"},
    {"id": "ux", "title": "Website UX", "wiki": "wiki/report-cards.md#website-ux"},
    {"id": "ax", "title": "Agent experience", "wiki": "archive/history/wiki/projects/ax-cleanup.md"},
]
WIKI = """# Report cards

## Data

How to measure again:
- `python3 factory/repo/check_data.py`.
- Rows in `entities.csv`.

## Website UX

| Area | 11-28 | 12-07 | Measured |
|---|---|---|---|
| Navigation | 8 | 7.5 | x |
| Mobile | 7 | 6.5 | x |
| Content and value | 8 | 8 | x |

How to measure again:
- Brief three `site-reviewer` agents on the same slices:
  - Slice 1, navigation and hubs (3 pages): `/`, about, history.
  - Slice 2, crew (2 pages): every page under /crew/ (the hub, ck1).
  - Added later. Slice 1 also takes /docs/ (hub, standards). Slice 2 also takes the ten /ai/ pages.
- Facts sourced: one `site-reviewer`, site-wide.
- Value to readers: the same pass, per audience.
- With JS off: fetch the live HTML.

## Agent experience

How to measure again:
- Not read: its card links to the archive.
"""


AREAS = ["Navigation", "Mobile", "Facts sourced", "Value to readers"]
QUESTIONS = ["q1", "q2"]


def parse(wiki: str, cards: list[dict[str, str]]) -> dict[str, Any]:
    return rcm.parse(wiki, cards, AREAS, QUESTIONS)


class Parse(unittest.TestCase):
    def test_each_slice_keeps_its_pages_and_what_was_added_later(self) -> None:
        ux = parse(WIKI, CARDS)["ux"]
        self.assertEqual(
            [
                {
                    "n": 1,
                    "name": "navigation and hubs",
                    "count": 3,
                    "pages": "`/`, about, history",
                    "also": ["/docs/ (hub, standards)"],
                },
                {
                    "n": 2,
                    "name": "crew",
                    "count": 2,
                    "pages": "every page under /crew/ (the hub, ck1)",
                    "also": ["the ten /ai/ pages"],
                },
            ],
            ux["slices"],
        )
        self.assertEqual(AREAS, ux["areas"])
        self.assertEqual(
            {
                "Facts sourced": "Facts sourced: one `site-reviewer`, site-wide.",
                "Value to readers": "Value to readers: the same pass, per audience.",
            },
            ux["site_wide"],
        )
        self.assertEqual(["With JS off: fetch the live HTML."], ux["per_slice"])
        self.assertEqual(QUESTIONS, ux["questions"])

    def test_measure_lines_run_to_the_end_when_no_blank_line_follows(self) -> None:
        lines = ["intro", "How to measure again:", "make a", "make b"]
        self.assertEqual(rcm.measure_lines(lines), ["make a", "make b"])

    def test_the_areas_come_from_the_rubric_not_the_wiki_table(self) -> None:
        # why: the wiki table is the last scores, so an area the rubric split (Content and value, UC-L4) stays in it
        ux = parse(WIKI, CARDS)["ux"]
        self.assertEqual(AREAS, ux["areas"])
        self.assertNotIn("Content and value", ux["site_wide"])

    def test_measures_come_only_from_cards_in_the_wiki(self) -> None:
        measures = parse(WIKI, CARDS)["measures"]
        self.assertEqual(["data", "ux"], sorted(measures))
        self.assertEqual(["`python3 factory/repo/check_data.py`.", "Rows in `entities.csv`."], measures["data"])

    def test_a_ux_card_without_slices_or_areas_or_a_section_reads_the_others(self) -> None:
        for broken, areas, questions, said in (
            (WIKI.replace("Slice", "Part"), AREAS, QUESTIONS, "lists no"),
            (WIKI, [], QUESTIONS, "has no [ux] areas"),
            (WIKI, AREAS, [], "has no [[question]] ids"),
            (WIKI, AREAS, ["q1", "q1"], "or an id twice"),
            (WIKI.replace("## Website UX", "## Site"), AREAS, QUESTIONS, 'no "## Website UX" section'),
            (WIKI.replace("Slice 2 also", "Slice 4 also"), AREAS, QUESTIONS, "slice 4, which it does not list"),
        ):
            with self.subTest(said=said):
                out = rcm.parse(broken, CARDS, areas, questions)
                self.assertNotIn("ux", out)
                self.assertIn(said, out["ux_error"])
                self.assertEqual(["data"], sorted(out["measures"]))
                self.assertEqual(2, len(out["measures"]["data"]))
        out = parse(WIKI, [c for c in CARDS if c["id"] != "ux"])
        self.assertIn("has no ux card", out["ux_error"])
        self.assertEqual(["data"], sorted(out["measures"]))

    def test_main_prints_the_other_measures_when_the_ux_section_is_broken(self) -> None:
        files = {
            rcm.SCORES: json.dumps({"categories": CARDS}),
            rcm.WIKI: WIKI.replace("Slice", "Part"),
            rcm.RUBRIC: "".join(f'[ux."{a}"]\nm = [[0, 0]]\n' for a in AREAS),
            rcm.CHECKLIST: "".join(f'[[question]]\nid = "{q}"\n' for q in QUESTIONS),
        }
        real = rcm.read
        rcm.read = lambda _commit, path: files[path]
        out = io.StringIO()
        try:
            with redirect_stdout(out):
                self.assertEqual(0, rcm.main([]))
        finally:
            rcm.read = real
        got = json.loads(out.getvalue())
        self.assertIn("lists no", got["ux_error"])
        self.assertIn("data", got["measures"])

    def test_a_missing_section_for_another_card_still_fails(self) -> None:
        with self.assertRaises(rcm.CardError) as e:
            parse(WIKI.replace("## Data", "## Facts"), CARDS)
        self.assertIn('no "## Data" section', str(e.exception))

    def test_the_wiki_on_this_commit_parses_with_every_slice_listed(self) -> None:
        out = io.StringIO()
        with redirect_stdout(out):
            self.assertEqual(0, rcm.main([]))
        ux = json.loads(out.getvalue())["ux"]
        self.assertGreaterEqual(len(ux["slices"]), 3)
        self.assertTrue(all(s["pages"] for s in ux["slices"]))
        # why: the rescore's areas are the v2 card's, and its two judged areas each have a measure bullet (UC-L4)
        rubric = tomllib.loads(rcm.read(None, rcm.RUBRIC))
        checklist = tomllib.loads(rcm.read(None, rcm.CHECKLIST))
        self.assertEqual(list(rubric["ux"]), ux["areas"])
        # why: under ux-5 the run scores both content areas (options.ux_scripted), so no area is judged site-wide
        self.assertEqual({}, ux["site_wide"])
        self.assertEqual(["Facts sourced", "Value to readers"], ux["scripted"])
        self.assertEqual([q["id"] for q in checklist["question"]], ux["questions"])

    def test_every_card_on_this_commit_has_measures(self) -> None:
        # why: the rescore workflow refuses a card with no measure list (lane S-L8: ax linked to the archive, code had no list)
        out = io.StringIO()
        with redirect_stdout(out):
            self.assertEqual(0, rcm.main([]))
        measures = json.loads(out.getvalue())["measures"]
        ids = [c["id"] for c in json.loads(rcm.read(None, rcm.SCORES))["categories"]]
        self.assertEqual(sorted(ids), sorted(measures))
        for cid in ids:
            with self.subTest(card=cid):
                self.assertTrue(measures[cid])

    def test_an_unknown_commit_exits_1(self) -> None:
        err = io.StringIO()
        with redirect_stderr(err):
            self.assertEqual(1, rcm.main(["--commit", "no-such-ref-s-l6"]))
        self.assertIn("git show no-such-ref-s-l6", err.getvalue())


if __name__ == "__main__":
    unittest.main()
