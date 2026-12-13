"""tools/ctc_history/film_common.py smoke test: the concat list gives each frame its duration."""

from __future__ import annotations

import sys
import tempfile
import unittest
from pathlib import Path

sys.path[:0] = [
    str(p / "tools/hartlib/src") for p in Path(__file__).resolve().parents if (p / "tools/hartlib/src").is_dir()
][:1] or sys.exit(f"no tools/hartlib/src above {__file__}")
import hartlib.root  # noqa: E402

hartlib.root.use("tools/ctc_history")
import film_common  # noqa: E402
from hartlib import film_pace  # noqa: E402


class ConcatList(unittest.TestCase):
    def test_each_frame_has_its_duration_and_the_last_repeats(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            frames = [Path(tmp) / f"f{i:02d}.png" for i in range(3)]
            lst = Path(tmp) / "concat.txt"
            film_common.write_concat_list(frames, lst)
            lines = lst.read_text().splitlines()
        durs = film_pace.durations(3)
        self.assertEqual(
            lines,
            [
                f"file '{frames[0]}'",
                f"duration {durs[0]:.3f}",
                f"file '{frames[1]}'",
                f"duration {durs[1]:.3f}",
                f"file '{frames[2]}'",
                f"duration {durs[2]:.3f}",
                f"file '{frames[2]}'",
            ],
        )


if __name__ == "__main__":
    unittest.main()
