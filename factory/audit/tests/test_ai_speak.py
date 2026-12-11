"""check_ai_speak flags filler phrasing in study text and passes plain rule text."""

from __future__ import annotations

import contextlib
import importlib.util
import io
import sys
import tempfile
import unittest
from pathlib import Path

sys.path[:0] = [
    str(p / "tools/hartlib/src") for p in Path(__file__).resolve().parents if (p / "tools/hartlib/src").is_dir()
][:1] or sys.exit(f"no tools/hartlib/src above {__file__}")
import hartlib.root  # noqa: E402

ROOT = hartlib.root.REPO_ROOT
spec = importlib.util.spec_from_file_location("check_ai_speak", ROOT / "factory/audit/check_ai_speak.py")
cas = importlib.util.module_from_spec(spec)
sys.modules["check_ai_speak"] = cas
spec.loader.exec_module(cas)


class AiSpeakTest(unittest.TestCase):
    def test_flags_the_known_phrasings(self):
        for line in (
            "A schedule is one train's line in it. People mix the two up; the exam won't.",
            "The terms are often confused.",
            "Most TT&TO questions turn on a definition, so learn these exactly.",
            "<p>Picture eastbound No 7 due to leave Cedar at 9:40.</p>",
            "Think of the motion: a swing across the track stops you.",
            "the log is only as good as my notes.",
            "A good place to start reading is the wiki home page.",
            "The rule also works the other way.",
            "a clear next step, so a spare evening can go to it.",
            "That stops crews waiting forever on a train.",
            "This guide explains the ideas; the cards and tests check them.",
        ):
            with self.subTest(line=line):
                self.assertTrue(cas.find(line), line)

    def test_passes_rule_text(self):
        for line in (
            "Extra trains are inferior to regular trains.",
            "The time-table is the whole book: the authority for regular trains plus special instructions.",
            "Until the OK time is on the form, the warrant is just paper.",
            "Some signals differ between the two codes:",
            "Example: eastbound No 7 (first class) due to leave Cedar at 9:40.",
        ):
            with self.subTest(line=line):
                self.assertEqual(cas.find(line), [])

    def test_ignores_css_and_keeps_line_numbers(self):
        text = "<style>\n.robust{}\n</style>\nThe terms are often confused.\n"
        self.assertEqual([n for n, _, _ in cas.find(text)], [4])

    def test_sees_through_tags_entities_curly_quotes_and_wraps(self):
        for text in (
            "The terms are often <i>confused</i>.",
            "People <b>mix</b> the two up.",
            "the exam won\u2019t",
            "the exam won&rsquo;t",
            "the terms are often\n        confused.",
            'C("def","Meet","Picture a westbound extra at Dale.");',
            "        Picture a westbound extra.",
        ):
            with self.subTest(text=text):
                self.assertTrue(cas.find(text), text)

    def test_railroad_words_pass(self):
        for line in (
            "Most branch lines ran mixed trains.",
            "The test does not apply to extras.",
        ):
            with self.subTest(line=line):
                self.assertEqual(cas.find(line), [])

    def test_default_covers_article_pages(self):
        for g in cas.DEFAULT_GLOBS:
            with self.subTest(glob=g):
                self.assertTrue(any(ROOT.glob(g)), g)

    def test_skips_script_and_comments(self):
        self.assertEqual(cas.find("<script>// essentially robust</script><!-- the key is -->ok"), [])

    def test_missing_default_glob_fails(self):
        old = cas.DEFAULT_GLOBS
        cas.DEFAULT_GLOBS = old + ("www/no-such-dir/*.html",)
        try:
            self.assertEqual(cas.main([]), 2)
        finally:
            cas.DEFAULT_GLOBS = old

    def test_wrapped_hit_reports_its_first_line(self):
        self.assertEqual([n for n, _, _ in cas.find("a\nThe terms are often\nconfused.")], [2])


def shapes(text: str) -> list[str]:
    return [s.name for s in cas.structure(text)]


class StructureTest(unittest.TestCase):
    def test_claim_heading_with_a_verb_or_a_semicolon_or_many_words(self):
        for heading in (
            "<h2>GitHub decides the merge order</h2>",
            "<h3>Riskier code gets a deeper review</h3>",
            "<h2>The wiki holds decisions and work; chat is not kept</h2>",
            "<h2>Each rule is kept in one place at the lowest level</h2>",
        ):
            with self.subTest(heading=heading):
                self.assertEqual(shapes(heading), ["claim heading"])

    def test_label_headings_pass(self):
        for heading in (
            "<h2>Hooks</h2>",
            "<h2>Your decisions</h2>",
            "<h2>Every recorded run</h2>",
            "<h2>Fort Pitt Bridge Works</h2>",
            "<h2>02 Code that runs</h2>",
            "<h2>3. Register the train (once per session, or after you move it by hand)</h2>",
            "<h2>How the pair got there, and when it left</h2>",
            '<h3>Elmer Edward Picard <span class="role">Conductor, the legend of the yard office</span></h3>',
        ):
            with self.subTest(heading=heading):
                self.assertEqual(shapes(heading), [])

    def test_stacked_absolutes_needs_three_different_words(self):
        self.assertEqual(
            shapes(
                "<p>Only the owner decides. Agents never edit it, and they always ask before they change anything in it.</p>"
            ),
            ["stacked absolutes"],
        )
        self.assertEqual(shapes("<p>Each mast has each head, and each lamp has a port.</p>"), [])
        self.assertEqual(shapes("<p>All trains stop. All crews wait for all orders.</p>"), [])

    def test_contrast_tail(self):
        self.assertEqual(shapes("<p>A correction fixes the work, not the rules.</p>"), ["contrast tail"])
        self.assertEqual(shapes("<p>Not every train stops at Plane.</p>"), [])
        self.assertEqual(
            shapes("<p>The extra may run, not having orders to wait at Barn for the local freight.</p>"), []
        )

    def test_colon_reveal_needs_a_short_clause_with_a_verb(self):
        self.assertEqual(
            shapes("<p>Staging, main and upper are all CTC: CATS holds their signals.</p>"), ["colon reveal"]
        )
        for text in (
            "<p>The code is open source on GitHub: LCOS_ESP32_MQTT_Client.</p>",
            "<p>Tool: STL Studio.</p>",
            "<td>The panel builders read their facts: it holds the rules.</td>",
            "<p>JMRI runs the signals from the same sensors: how the signals work.</p>",
            "<p>The plugin is public and free, under the MIT licence: <code>model-railroad-skills</code>.</p>",
        ):
            with self.subTest(text=text):
                self.assertEqual(shapes(text), [])

    def test_semicolon_pair_of_two_short_clauses(self):
        self.assertEqual(shapes("<p>Chat is a scratchpad; decisions live in the wiki.</p>"), ["semicolon pair"])
        for text in (
            "<p>Pig iron ended in December 1990; coke ran through 6 January 2016.</p>",
            "<li>Locomotive fuel spot; PC&amp;C gas holder visible behind it</li>",
            "<p>The time-table lists regular trains with their class, direction and times; extras run only on orders.</p>",
        ):
            with self.subTest(text=text):
                self.assertEqual(shapes(text), [])

    def test_tidy_closing_line_ends_a_paragraph_of_two_or_more_sentences(self):
        self.assertEqual(
            shapes("<p>The check holds the count to the base. A file may shrink but never grow.</p>"),
            ["tidy closing line"],
        )
        self.assertEqual(shapes("<li>Only on the Pi.</li>"), [])
        self.assertEqual(shapes("<p>The check holds the count. A file may shrink.</p>"), [])

    def test_skips_style_script_comments_and_reports_the_block_line(self):
        text = "<style>h2{}</style>\n<script>x='<h2>GitHub decides</h2>'</script>\n<!-- <h2>GitHub decides</h2> -->\n<h2>GitHub decides the order</h2>"
        self.assertEqual([(s.line, s.name) for s in cas.structure(text)], [(4, "claim heading")])

    def test_markdown_headings_and_paragraphs(self):
        text = "# Title\n\n## GitHub decides the merge order\n\n```\nChat is a scratchpad; decisions live in the wiki.\n```\n\nChat is a scratchpad; decisions live in the wiki.\n"
        self.assertEqual(
            [(s.line, s.name) for s in cas.structure(text, markdown=True)],
            [(3, "claim heading"), (9, "semicolon pair")],
        )

    def test_markdown_or_html_is_chosen_by_suffix_not_by_tags_in_the_text(self):
        md = "## GitHub decides the merge order\n\nUse <li> for list items.\n"
        self.assertEqual([s.name for s in cas.structure(md, markdown=True)], ["claim heading"])
        self.assertEqual(cas.structure(md), [])
        with tempfile.TemporaryDirectory() as tmp:
            page = Path(tmp, "notes.md")
            page.write_text(md)
            out = io.StringIO()
            with contextlib.redirect_stdout(out):
                cas.main([str(page)])
            self.assertIn("warning: claim heading", out.getvalue())

    def test_contrast_tail_seen_through_a_closing_tag(self):
        for text in (
            "<p>The file is kept on the Pi, not <em>the Mac</em>.</p>",
            "<p>The script reads the device map, not <code>tables.xml</code>.</p>",
        ):
            with self.subTest(text=text):
                self.assertEqual(shapes(text), ["contrast tail"])
        self.assertEqual(shapes("<p>The file is kept on <em>the Pi</em>.</p>"), [])

    def test_noun_labels_with_verb_like_words_pass(self):
        for heading in ("<h2>Pre-flight check</h2>", "<h2>Heavy load</h2>", "<h2>Staging yard work</h2>"):
            with self.subTest(heading=heading):
                self.assertEqual(shapes(heading), [])
        self.assertEqual(shapes("<h2>Staging yard works without a dispatcher</h2>"), ["claim heading"])

    def test_name_and_subtitle_heading_is_not_held_to_the_word_limit(self):
        self.assertEqual(shapes("<h2>STL Studio: building Tower LCC+Q logic with blocks</h2>"), [])
        self.assertEqual(shapes("<h2>The tools from the long build of the main line yard</h2>"), ["claim heading"])

    def test_unclosed_block_ends_at_the_list_or_text_end(self):
        self.assertEqual(
            shapes("<ul><li>Chat is a scratchpad; decisions live in the wiki.</ul><p>Plain text here.</p>"),
            ["semicolon pair"],
        )
        self.assertEqual(shapes("<p>Chat is a scratchpad; decisions live in the wiki."), ["semicolon pair"])
        self.assertEqual(shapes("<ul><li>Chat is a scratchpad.</ul>"), [])

    def test_tidy_closing_line_needs_a_moral_shape(self):
        for last in ("A file may shrink but never grow.", "But nobody reads it.", "That is why it stays."):
            with self.subTest(last=last):
                self.assertEqual(shapes(f"<p>The check holds the count to the base. {last}</p>"), ["tidy closing line"])
        for last in ("The CATS desks only hold or release masts.", "They go only on a private copy."):
            with self.subTest(last=last):
                self.assertEqual(shapes(f"<p>JMRI decides every aspect. {last}</p>"), [])

    def test_sentences_do_not_split_after_abbreviations(self):
        self.assertEqual(
            cas._sentences("Engine No. 7 left Mr. Smith at St. Paul with J. B. Higbee of U.S. Steel. It ran."),
            ["Engine No. 7 left Mr. Smith at St. Paul with J. B. Higbee of U.S. Steel.", "It ran."],
        )
        self.assertEqual(
            shapes("<p>The plant went to U.S. Steel; the mill stayed with the city.</p>"), ["semicolon pair"]
        )

    def test_warnings_do_not_change_the_exit_code(self):
        with tempfile.TemporaryDirectory() as tmp:
            page = Path(tmp, "page.html")
            page.write_text(
                "<h2>GitHub decides the merge order</h2><p>Chat is a scratchpad; decisions live in the wiki.</p>"
            )
            out = io.StringIO()
            with contextlib.redirect_stdout(out):
                self.assertEqual(cas.main([str(page)]), 0)
            self.assertIn("warning: claim heading", out.getvalue())
            self.assertIn("warning: semicolon pair", out.getvalue())
            page.write_text("<p>The key is plain text; the check flags it.</p>")
            with contextlib.redirect_stdout(io.StringIO()):
                self.assertEqual(cas.main([str(page)]), 1)


if __name__ == "__main__":
    unittest.main()
