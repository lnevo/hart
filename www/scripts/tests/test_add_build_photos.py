import json
import sys
import tempfile
import unittest
from pathlib import Path

from PIL import Image

sys.path[:0] = [
    str(p / "tools/hartlib/src") for p in Path(__file__).resolve().parents if (p / "tools/hartlib/src").is_dir()
][:1] or sys.exit(f"no tools/hartlib/src above {__file__}")
import hartlib.root  # noqa: E402

hartlib.root.use("www/scripts")
import add_build_photos as tool  # noqa: E402


def _photo(path: Path, stamp: str, colour: str = "red") -> None:
    exif = Image.Exif()
    exif[tool.MODEL] = "iPhone 12 Pro Max"
    exif.get_ifd(tool.EXIF_IFD)[tool.DATE_ORIGINAL] = stamp
    Image.new("RGB", (40, 30), colour).save(path, exif=exif)


def _item(src: str, day: str) -> dict:
    return {"id": f"progress-{day}", "album": "progress", "src": src, "title": "t", "caption": "c", "date": day}


class AddBuildPhotos(unittest.TestCase):
    def setUp(self):
        self._tmp = tempfile.TemporaryDirectory()
        root = Path(self._tmp.name)
        self.incoming, self.photos = root / "incoming", root / "photos-layout"
        self.incoming.mkdir()
        self.photos.mkdir()
        (self.photos / "SOURCES.txt").write_text("old line\n", encoding="utf-8")
        self.gallery = root / "gallery.json"
        items = [
            {"id": "layout-x", "album": "layout", "src": "a.jpg", "title": "t", "caption": "c"},
            _item("../media/photos-layout/early.jpg", "2026-11-01"),
            _item("../media/photos-layout/late.jpg", "2026-12-10"),
        ]
        albums = [{"id": "layout", "count": 1}, {"id": "progress", "count": 2}]
        self.gallery.write_text(json.dumps({"albums": albums, "items": items}), encoding="utf-8")
        _photo(self.incoming / "IMG_2.jpeg", "2026:12:05 18:47:25")
        _photo(self.incoming / "IMG_1.jpeg", "2026:11:30 21:31:29", "blue")
        self.draft = root / "draft.json"

    def tearDown(self):
        self._tmp.cleanup()

    def _fill(self, **over):
        rows = tool.draft(self.incoming)
        for r in rows:
            r |= {"title": f"Main level: {r['file']}", "caption": "Framing."} | over
        self.draft.write_text(json.dumps(rows), encoding="utf-8")
        return rows

    def test_list_dates_each_photo_from_exif_in_camera_time(self):
        rows = tool.draft(self.incoming)
        self.assertEqual(
            [(r["file"], r["date"]) for r in rows], [("IMG_1.jpeg", "2026-11-30"), ("IMG_2.jpeg", "2026-12-05")]
        )

    def test_add_inserts_in_date_order_recounts_logs_and_moves_originals(self):
        self._fill()
        tool.add(self.draft, self.incoming, self.photos, self.gallery)
        g = json.loads(self.gallery.read_text(encoding="utf-8"))
        srcs = [i["src"].split("/")[-1] for i in g["items"]]
        self.assertEqual(srcs, ["a.jpg", "early.jpg", "IMG_1.jpg", "IMG_2.jpg", "late.jpg"])
        self.assertEqual({a["id"]: a["count"] for a in g["albums"]}, {"layout": 1, "progress": 4})
        self.assertEqual(g["items"][2]["id"], "progress-main-level-img-1-jpeg")
        self.assertTrue((self.photos / "IMG_1.jpg").is_file())
        log = (self.photos / "SOURCES.txt").read_text(encoding="utf-8").splitlines()
        self.assertEqual(log[0], "old line")
        self.assertIn("IMG_1.jpg <- media/incoming IMG_1.jpeg (iPhone 12 Pro Max) | captured 2026-11-30", log[1])
        self.assertEqual(sorted(p.name for p in (self.incoming / "added").iterdir()), ["IMG_1.jpeg", "IMG_2.jpeg"])

    def test_add_refuses_a_missing_caption_and_changes_nothing(self):
        self._fill(caption="")
        before = self.gallery.read_text(encoding="utf-8")
        with self.assertRaises(ValueError):
            tool.add(self.draft, self.incoming, self.photos, self.gallery)
        self.assertEqual(self.gallery.read_text(encoding="utf-8"), before)
        self.assertFalse((self.incoming / "added").exists())

    def test_add_refuses_a_null_title(self):
        self._fill(title=None)
        with self.assertRaises(ValueError):
            tool.add(self.draft, self.incoming, self.photos, self.gallery)

    def test_add_refuses_a_name_already_in_added_and_keeps_that_original(self):
        self._fill()
        (self.incoming / "added").mkdir()
        (self.incoming / "added" / "IMG_1.jpeg").write_bytes(b"earlier original")
        with self.assertRaises(ValueError):
            tool.add(self.draft, self.incoming, self.photos, self.gallery)
        self.assertEqual((self.incoming / "added" / "IMG_1.jpeg").read_bytes(), b"earlier original")
        self.assertFalse((self.photos / "IMG_1.jpg").exists())

    def test_add_refuses_to_overwrite_a_different_photo(self):
        self._fill()
        _photo(self.photos / "IMG_1.jpg", "2025:01:01 00:00:00", "green")
        with self.assertRaises(ValueError):
            tool.add(self.draft, self.incoming, self.photos, self.gallery)
        self.assertEqual(len(json.loads(self.gallery.read_text(encoding="utf-8"))["items"]), 3)


if __name__ == "__main__":
    unittest.main()
