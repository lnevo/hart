from __future__ import annotations

import sys
import unittest
from pathlib import Path
from unittest import mock

sys.path[:0] = [
    str(p / "tools/hartlib/src") for p in Path(__file__).resolve().parents if (p / "tools/hartlib/src").is_dir()
][:1] or sys.exit(f"no tools/hartlib/src above {__file__}")
from hartlib.core.errors import FactsError  # noqa: E402
from hartlib.layout import level_panels, levels  # noqa: E402


class PanelOf(unittest.TestCase):
    def test_the_lower_levels_panel(self) -> None:
        self.assertEqual(level_panels.panel_of(levels.LOWER), "Lower Level")

    def test_a_level_with_no_band_is_an_error(self) -> None:
        with (
            mock.patch.object(level_panels.bands, "band_places", return_value={}),
            self.assertRaisesRegex(FactsError, "level 1 has 0 band panels"),
        ):
            level_panels.panel_of(levels.LOWER)


if __name__ == "__main__":
    unittest.main()
