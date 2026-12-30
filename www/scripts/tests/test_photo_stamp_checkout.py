"""portal_photos._early_stamp: one stamp for the same sources in two checkouts, another when a source changes."""

import shutil
import subprocess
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
        (root / "jmri/build/site").mkdir(parents=True)
        (root / "jmri/build/site/published-files.json").write_text("{}\n", encoding="utf-8")
        (root / "www/data/gallery.json").write_text('{"photos": []}\n', encoding="utf-8")
        (root / "ops/logos").mkdir(parents=True)
        (root / "ops/logos/a.png").write_bytes(b"tracked logo")
        (root / "media").symlink_to(self.shared)
        subprocess.run(["git", "init", "-q", str(root)], check=True)
        subprocess.run(["git", "-C", str(root), "add", "ops/logos/a.png"], check=True)
        return root

    def stamp(self, root: Path) -> str:
        with mock.patch.object(portal_common, "PORTAL", root / "www"):
            return portal_photos._early_stamp(root / "www")

    def key(self, root: Path, rel: str) -> str:
        with mock.patch.object(portal_common, "PORTAL", root / "www"):
            return portal_photos._source_key(rel, root.resolve())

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

    def test_a_mirror_inside_the_checkout_is_keyed_by_stat_and_not_read(self):
        # The main checkout holds media/ as a real gitignored folder inside root, not a link out of it.
        (self.a / "media").unlink()
        (self.a / "media").mkdir()
        photo = self.a / "media/p1.png"
        photo.write_bytes(b"mirror photo")
        real_read = Path.read_bytes

        def read_bytes(path):
            if path.resolve() == photo.resolve():
                raise AssertionError("a mirror original was read")
            return real_read(path)

        with mock.patch.object(Path, "read_bytes", read_bytes):
            self.stamp(self.a)
            key = self.key(self.a, "../media/p1.png")
        self.assertIn(str(photo.stat().st_ino), key)

    def test_a_tracked_source_is_keyed_by_bytes(self):
        key = self.key(self.a, "../ops/logos/a.png")
        self.assertIn(":ops/logos/a.png:", key)
        self.assertNotIn(str(self.a.resolve()), key)


if __name__ == "__main__":
    unittest.main()
