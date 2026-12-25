"""Smoke tests: the publication scripts run their main path and write their files.

Each test runs a script's main() in this process with its output paths pointed at a temp
directory, so nothing is written into the checkout.
"""

import contextlib
import dataclasses
import io
import sys
import tempfile
import unittest
import unittest.mock as mock
from pathlib import Path

sys.path[:0] = [
    str(p / "tools/hartlib/src") for p in Path(__file__).resolve().parents if (p / "tools/hartlib/src").is_dir()
][:1] or sys.exit(f"no tools/hartlib/src above {__file__}")
from hartlib.root import REPO_ROOT, use  # noqa: E402

HERE = REPO_ROOT / "ops/hart-ops"
use("ops/hart-ops/card_pipeline")
use("ops/hart-ops/publications")


import rebuild_local_station_maps as rlsm  # noqa: E402


def run_quietly(fn):
    with contextlib.redirect_stdout(io.StringIO()) as out:
        fn()
    return out.getvalue()


class StationMapsSmoke(unittest.TestCase):
    def test_main_writes_a_png_and_docx_per_map(self):
        with tempfile.TemporaryDirectory() as tmp:
            tmp = Path(tmp)
            maps = [
                dataclasses.replace(m, png=tmp / "assets" / m.png.name, docx=tmp / "docs" / m.docx.name)
                for m in rlsm.MAPS
            ]
            with (
                mock.patch.object(rlsm, "MAPS", maps),
                mock.patch.object(rlsm, "ASSETS", tmp / "assets"),
                mock.patch.object(rlsm, "DOCS", tmp / "docs"),
            ):
                run_quietly(rlsm.main)
            drawn = [m for m in maps if not m.drawn_elsewhere]
            self.assertTrue(drawn)
            for m in drawn:
                self.assertTrue(m.png.is_file(), m.png)
                self.assertGreater(m.png.stat().st_size, 1000, m.png)
                self.assertTrue(m.docx.is_file(), m.docx)


if __name__ == "__main__":
    unittest.main()
