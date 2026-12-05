"""check_token_contrast.py: the WCAG maths, the token reading, and that www/css/ops.css passes."""
from __future__ import annotations

import sys
import unittest
from pathlib import Path

sys.path[:0] = [str(p / "tools/hartlib/src") for p in Path(__file__).resolve().parents
                if (p / "tools/hartlib/src").is_dir()][:1] or sys.exit(f"no tools/hartlib/src above {__file__}")
import hartlib.root  # noqa: E402

hartlib.root.use("tools/audit")
import check_token_contrast as CTC  # noqa: E402

TINY = """
:root { --surface: #ffffff; --surface-2: #ffffff; --surface-raised: #ffffff; --text: #000000; --alias: var(--text); }
@media screen { :root[data-theme="dark"] { --surface: #000000; --text: #ffffff; } }
@media screen and (prefers-color-scheme: dark) { :root:not([data-theme="light"]) { --surface: #000000; --text: #ffffff; } }
@media screen { :root[data-theme="dark"][data-palette="b"] { --text: #111111; } }
@media screen and (prefers-color-scheme: dark) { :root:not([data-theme="light"])[data-palette="b"] { --text: #111111; } }
"""


class Maths(unittest.TestCase):

    def test_black_on_white_is_21(self) -> None:
        self.assertAlmostEqual(CTC.ratio("#000000", "#ffffff"), 21.0, places=3)

    def test_same_colour_is_1(self) -> None:
        self.assertAlmostEqual(CTC.ratio("#336699", "#336699"), 1.0, places=3)


class Reading(unittest.TestCase):

    def test_dark_sets_lay_over_light_and_b_over_a(self) -> None:
        t = CTC.themes(TINY)
        self.assertEqual(t["light"]["text"], "#000000")
        self.assertEqual(t["dark A"]["text"], "#ffffff")
        self.assertEqual(t["dark B"]["text"], "#111111")
        self.assertEqual(t["dark B"]["surface"], "#000000")

    def test_alias_resolves_in_the_theme_it_is_read_in(self) -> None:
        t = CTC.themes(TINY)
        self.assertEqual(CTC.resolve(t["dark A"], "alias"), "#ffffff")

    def test_copy_that_differs_is_an_error(self) -> None:
        bad = TINY.replace(':root:not([data-theme="light"]) { --surface: #000000; --text: #ffffff; }',
                           ':root:not([data-theme="light"]) { --surface: #000000; --text: #eeeeee; }')
        with self.assertRaises(CTC.ContrastError):
            CTC.themes(bad)

    def test_undefined_token_is_an_error(self) -> None:
        with self.assertRaises(CTC.ContrastError):
            CTC.resolve({}, "text")

    def test_failing_pair_is_reported(self) -> None:
        css = TINY.replace("--text: #111111;", "--text: #000001;").replace("--surface: #ffffff;", "--surface: #777777;", 1)
        rows = [(t, CTC.Pair("text", "surface", CTC.TEXT), CTC.ratio(CTC.resolve(v, "text"), CTC.resolve(v, "surface")))
                for t, v in CTC.themes(css).items()]
        self.assertEqual([line.split(":")[0] for line in CTC.failures(rows)], ["dark B"])


class RealFile(unittest.TestCase):

    def test_ops_css_meets_its_contrast(self) -> None:
        rows = CTC.measure((hartlib.root.REPO_ROOT / CTC.CSS).read_text(encoding="utf-8"))
        self.assertEqual(CTC.failures(rows), [])
        self.assertEqual(len(rows), 3 * len(CTC.PAIRS))


if __name__ == "__main__":
    unittest.main()
