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
    def test_an_unmeasured_size_names_the_measured_ones(self) -> None:
        with self.assertRaisesRegex(pi_dialog.PiTextError, r"no Pi Dialog widths for size 99 bold \(measured: "):
            pi_dialog.width("x", 99, bold=True)

    def test_a_character_outside_printable_ascii_is_refused(self) -> None:
        with self.assertRaisesRegex(pi_dialog.PiTextError, "not printable ASCII"):
            pi_dialog.width("café", 12)


if __name__ == "__main__":
    unittest.main()
