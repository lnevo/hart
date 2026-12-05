from __future__ import annotations

import sys
import unittest
from pathlib import Path

sys.path[:0] = [
    str(p / "tools/hartlib/src") for p in Path(__file__).resolve().parents if (p / "tools/hartlib/src").is_dir()
][:1] or sys.exit(f"no tools/hartlib/src above {__file__}")
import hartlib.root  # noqa: E402

hartlib.root.use("tools/audit")
import check_token_contrast as CTC  # noqa: E402

TINY = """
:root { --surface: #ffffff; --surface-2: #ffffff; --surface-raised: #ffffff; --text: #000000; --alias: var(--text); }
@media screen { :root[data-theme="dark"] { --surface: #000000; --text: #ffffff; } }
@media screen and (prefers-color-scheme: dark) { :root[data-theme-live]:not([data-theme="light"]) { --surface: #000000; --text: #ffffff; } }
"""


class Maths(unittest.TestCase):
    def test_black_on_white_is_21(self) -> None:
        self.assertAlmostEqual(CTC.ratio("#000000", "#ffffff"), 21.0, places=3)

    def test_same_colour_is_1(self) -> None:
        self.assertAlmostEqual(CTC.ratio("#336699", "#336699"), 1.0, places=3)


class Reading(unittest.TestCase):
    def test_dark_set_lays_over_light(self) -> None:
        t = CTC.themes(TINY)
        self.assertEqual(t["light"]["text"], "#000000")
        self.assertEqual(t["dark"]["text"], "#ffffff")
        self.assertEqual(t["dark"]["surface-2"], "#ffffff")

    def test_alias_resolves_in_the_theme_it_is_read_in(self) -> None:
        t = CTC.themes(TINY)
        self.assertEqual(CTC.resolve(t["dark"], "alias"), "#ffffff")

    def test_copy_that_differs_is_an_error(self) -> None:
        bad = TINY.replace(
            ':root[data-theme-live]:not([data-theme="light"]) { --surface: #000000; --text: #ffffff; }',
            ':root[data-theme-live]:not([data-theme="light"]) { --surface: #000000; --text: #eeeeee; }',
        )
        with self.assertRaises(CTC.ContrastError):
            CTC.themes(bad)

    def test_undefined_token_is_an_error(self) -> None:
        with self.assertRaises(CTC.ContrastError):
            CTC.resolve({}, "text")

    def test_failing_pair_is_reported(self) -> None:
        css = TINY.replace("--text: #ffffff; } }", "--text: #111111; } }").replace(
            "--surface: #000000;", "--surface: #101010;"
        )
        rows = [
            (t, CTC.Pair("text", "surface", CTC.TEXT), CTC.ratio(CTC.resolve(v, "text"), CTC.resolve(v, "surface")))
            for t, v in CTC.themes(css).items()
        ]
        self.assertEqual([line.split(":")[0] for line in CTC.failures(rows)], ["dark"])


class RealFile(unittest.TestCase):
    def test_ops_css_meets_its_contrast(self) -> None:
        rows = CTC.measure((hartlib.root.REPO_ROOT / CTC.CSS).read_text(encoding="utf-8"))
        self.assertEqual(CTC.failures(rows), [])
        self.assertEqual(len(rows), 2 * len(CTC.PAIRS))

    def test_no_pair_is_waived(self) -> None:
        rows = CTC.measure((hartlib.root.REPO_ROOT / CTC.CSS).read_text(encoding="utf-8"))
        self.assertEqual(CTC.KNOWN, {})
        self.assertEqual([r for r in rows if r[2] < r[1].need], [])


if __name__ == "__main__":
    unittest.main()
