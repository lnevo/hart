"""portal_photos._early_stamp: one stamp for the same sources in two checkouts, another when a source changes."""

import shutil
import sys
import tempfile
import unittest
from pathlib import Path
from unittest import mock

sys.path[:0] = [
    str(p / "tools/hartlib/src") for p in Path(__file__).resolve().parents if (p / "tools/hartlib/src").is_dir()
][:1] or sys.exit(f"no tools/hartlib/src above {__file__}")
import hartlib.root  # noqa: E402

hartlib.root.use("www/scripts")
import portal_common  # noqa: E402
import portal_photos  # noqa: E402

NAMED = {"../ops/logos/a.png", "../media/p1.png"}


class StampAcrossCheckouts(unittest.TestCase):
    def setUp(self):
        self.tmp = Path(tempfile.mkdtemp())
        self.addCleanup(shutil.rmtree, self.tmp)
        self.shared = self.tmp / "main-media"
        self.shared.mkdir()
        (self.shared / "p1.png").write_bytes(b"mirror photo")
        self.a = self._checkout("clone-a")
        self.b = self._checkout("clone-b")
        patcher = mock.patch.object(portal_photos, "_named_sources", lambda _data: NAMED)
        patcher.start()
        self.addCleanup(patcher.stop)

    def _checkout(self, name: str) -> Path:
        root = self.tmp / name
        (root / "www/data").mkdir(parents=True)
        (root / "www/scripts").mkdir()
        (root / "www/scripts/published-files.json").write_text("{}\n", encoding="utf-8")
        (root / "www/data/gallery.json").write_text('{"photos": []}\n', encoding="utf-8")
        (root / "ops/logos").mkdir(parents=True)
        (root / "ops/logos/a.png").write_bytes(b"tracked logo")
        (root / "media").symlink_to(self.shared)
        return root

    def stamp(self, root: Path) -> str:
        with mock.patch.object(portal_common, "PORTAL", root / "www"):
            return portal_photos._early_stamp(root / "www")

    def test_two_checkouts_of_the_same_sources_give_one_stamp(self):
        self.assertEqual(self.stamp(self.a), self.stamp(self.b))

    def test_a_changed_tracked_source_misses(self):
        before = self.stamp(self.a)
        (self.b / "ops/logos/a.png").write_bytes(b"tracked logo, redrawn")
        self.assertNotEqual(before, self.stamp(self.b))

    def test_a_changed_mirror_misses(self):
        before = self.stamp(self.a)
        (self.shared / "p1.png").write_bytes(b"mirror photo, replaced with a new picture")
        self.assertNotEqual(before, self.stamp(self.a))

    def test_a_missing_tracked_source_misses(self):
        before = self.stamp(self.a)
        (self.b / "ops/logos/a.png").unlink()
        self.assertNotEqual(before, self.stamp(self.b))


if __name__ == "__main__":
    unittest.main()
