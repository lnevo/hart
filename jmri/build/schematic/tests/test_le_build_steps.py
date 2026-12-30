"""build_layout_le.build(): the steps that stop it before it draws, so this file runs without the three-level build
(its record, LeBuild, is test_build_layout_le's)."""

from __future__ import annotations

import importlib.util
import sys
import unittest
from pathlib import Path

sys.path[:0] = [
    str(p / "tools/hartlib/src") for p in Path(__file__).resolve().parents if (p / "tools/hartlib/src").is_dir()
][:1] or sys.exit(f"no tools/hartlib/src above {__file__}")
import hartlib.root  # noqa: E402

ROOT = hartlib.root.REPO_ROOT


def _builder():
    """build_layout_le, loaded once per process (shared with test_build_layout_le when both run in one process).
    This file does not import test_build_layout_le, so it stays out of check.sh's LE_TESTS job."""
    if "build_layout_le" in sys.modules:
        return sys.modules["build_layout_le"]
    spec = importlib.util.spec_from_file_location("build_layout_le", ROOT / "jmri/build/schematic/build_layout_le.py")
    mod = importlib.util.module_from_spec(spec)
    sys.modules["build_layout_le"] = mod
    spec.loader.exec_module(mod)
    return mod


B = _builder()


class BuildSteps(unittest.TestCase):
    def test_a_page_with_no_le_labels_stops_before_drawing(self) -> None:
        page = {k: v for k, v in B.schematic()[1].items() if k != "le_labels"}
        with self.assertRaisesRegex(B.BuildError, "hold no le_labels"):
            B.build(as_live=True, page=page)

    def test_a_drawing_with_no_staging_band_first_stops(self) -> None:
        with self.assertRaisesRegex(B.BuildError, "must draw one band of level .* first; its bands are $"):
            B._lower_level_band([])

    def test_a_page_wide_band_align_stops_the_three_level_drawing(self) -> None:
        with self.assertRaisesRegex(B.BuildError, "le_band_align"):
            d = B._Drawing(B.plugin()[1], None, {"band_align": {"1": "left"}}, None, 1)
            B._draw_three_levels([], {}, "staging", d, B._Items(None, set()))

    def test_staging_is_drawn_only_with_the_other_levels(self) -> None:
        self.assertFalse(hasattr(B, "LEVELS"))
        with self.assertRaises(TypeError):
            B.build(levels="staging", as_live=True)  # type: ignore[call-arg]


if __name__ == "__main__":
    unittest.main()
