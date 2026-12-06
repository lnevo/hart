import sys
import tempfile
import unittest
from pathlib import Path

sys.path[:0] = [
    str(p / "tools/hartlib/src") for p in Path(__file__).resolve().parents if (p / "tools/hartlib/src").is_dir()
][:1] or sys.exit(f"no tools/hartlib/src above {__file__}")
from hartlib.root import use  # noqa: E402

use("ops/hart-ops/card_pipeline")

from card_errors import CardPipelineError  # noqa: E402
from photo_intake import take_in  # noqa: E402

SUFFIXES = {".jpg", ".png"}


class TakeIn(unittest.TestCase):
    def setUp(self):
        self._tmp = tempfile.TemporaryDirectory()
        root = Path(self._tmp.name)
        self.incoming, self.images = root / "incoming", root / "Images"
        self.incoming.mkdir()

    def tearDown(self):
        self._tmp.cleanup()

    def test_copies_into_images_then_moves_the_original_to_added(self):
        (self.incoming / "a.jpg").write_bytes(b"a")
        (self.incoming / "notes.txt").write_text("not a photo")
        taken = take_in(self.incoming, self.images, SUFFIXES)
        self.assertEqual(taken, [self.images / "a.jpg"])
        self.assertEqual((self.images / "a.jpg").read_bytes(), b"a")
        self.assertEqual((self.incoming / "added" / "a.jpg").read_bytes(), b"a")
        self.assertEqual(sorted(p.name for p in self.incoming.iterdir()), ["added", "notes.txt"])

    def test_nothing_reads_added_so_an_emptied_one_is_fine_and_a_clash_there_gets_a_new_name(self):
        (self.incoming / "added").mkdir()
        (self.incoming / "added" / "a.jpg").write_bytes(b"older")
        (self.incoming / "a.jpg").write_bytes(b"a")
        take_in(self.incoming, self.images, SUFFIXES)
        self.assertEqual((self.incoming / "added" / "a.jpg").read_bytes(), b"older")
        self.assertEqual((self.incoming / "added" / "a_2.jpg").read_bytes(), b"a")

    def test_a_same_copy_already_in_images_is_kept(self):
        self.images.mkdir()
        (self.images / "a.jpg").write_bytes(b"a")
        (self.incoming / "a.jpg").write_bytes(b"a")
        take_in(self.incoming, self.images, SUFFIXES)
        self.assertEqual((self.images / "a.jpg").read_bytes(), b"a")
        self.assertTrue((self.incoming / "added" / "a.jpg").is_file())

    def test_a_different_photo_of_that_name_in_images_comes_in_under_a_new_name(self):
        self.images.mkdir()
        (self.images / "b.jpg").write_bytes(b"other")
        (self.incoming / "a.jpg").write_bytes(b"a")
        (self.incoming / "b.jpg").write_bytes(b"b")
        taken = take_in(self.incoming, self.images, SUFFIXES)
        self.assertEqual([p.name for p in taken], ["a.jpg", "b_2.jpg"])
        self.assertEqual((self.images / "b.jpg").read_bytes(), b"other")
        self.assertEqual((self.images / "b_2.jpg").read_bytes(), b"b")
        self.assertEqual(sorted(p.name for p in (self.incoming / "added").iterdir()), ["a.jpg", "b.jpg"])

    def test_images_still_linked_to_incoming_is_refused(self):
        self.images.symlink_to(self.incoming)
        (self.incoming / "a.jpg").write_bytes(b"a")
        with self.assertRaises(CardPipelineError):
            take_in(self.incoming, self.images, SUFFIXES)
        self.assertTrue((self.incoming / "a.jpg").is_file())

    def test_no_incoming_folder_takes_nothing(self):
        self.assertEqual(take_in(self.incoming / "missing", self.images, SUFFIXES), [])


if __name__ == "__main__":
    unittest.main()
