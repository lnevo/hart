from __future__ import annotations

import sys
import unittest
from pathlib import Path

sys.path[:0] = [
    str(p / "tools/hartlib/src") for p in Path(__file__).resolve().parents if (p / "tools/hartlib/src").is_dir()
][:1] or sys.exit(f"no tools/hartlib/src above {__file__}")
import hartlib.root  # noqa: E402

hartlib.root.use("jmri/build/schematic")
import pi_dialog  # noqa: E402


class PiDialogTest(unittest.TestCase):
    def test_width_is_the_sum_of_the_advances(self) -> None:
        _height, adv = pi_dialog.DIALOG[(0, 12)]
        self.assertEqual(pi_dialog.width("AB", 12), adv[ord("A") - pi_dialog.FIRST] + adv[ord("B") - pi_dialog.FIRST])
        self.assertEqual(pi_dialog.width("", 12), 0)

    def test_height_is_the_line_height(self) -> None:
        self.assertEqual(pi_dialog.height(12), pi_dialog.DIALOG[(0, 12)][0])

    def test_every_table_holds_the_printable_ascii(self) -> None:
        for (style, size), (_h, adv) in pi_dialog.DIALOG.items():
            with self.subTest(style=style, size=size):
                self.assertEqual(len(adv), 126 - pi_dialog.FIRST + 1)

    def test_an_unmeasured_size_names_the_measured_ones(self) -> None:
        with self.assertRaisesRegex(pi_dialog.PiTextError, r"no Pi Dialog widths for size 99 bold \(measured: "):
            pi_dialog.width("x", 99, bold=True)

    def test_a_character_outside_printable_ascii_is_refused(self) -> None:
        with self.assertRaisesRegex(pi_dialog.PiTextError, "not printable ASCII"):
            pi_dialog.width("café", 12)


if __name__ == "__main__":
    unittest.main()
