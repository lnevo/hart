"""search-index.json: the fleet, archive and photo records, their thumbnails and the build check's photo tests."""

import contextlib
import io
import json
import os
import sys
import unittest
from pathlib import Path
from unittest import mock

sys.path[:0] = [
    str(p / "tools/hartlib/src") for p in Path(__file__).resolve().parents if (p / "tools/hartlib/src").is_dir()
][:1] or sys.exit(f"no tools/hartlib/src above {__file__}")
import hartlib.root  # noqa: E402

hartlib.root.use("www/scripts/tests")
from search_index_support import INTRO, SCRIPTS, _index, _page, _site, build  # noqa: E402
import check_portal_build as check  # noqa: E402

# The Photos page's own album-hash map, which the check reads for the chip names.
PHOTOS_CATS = '<script>var CATS = { "rolling-stock": { chips: "#album-bar", attr: "data-album", subs: { locomotives: "locos", freight: "freight", mow: "mow" } } };</script>'


def _fleet_site(items: list[dict]) -> Path:
    """A built tree holding data/fleet-gallery.json (as the build leaves it) and the Photos page."""
    root = _site(
        {"photos/index.html": _page(title="Photos — HART", body=f"<h1>Photos</h1><p>{INTRO}</p>" + PHOTOS_CATS)}
    )
    (root / "data").mkdir(exist_ok=True)
    (root / "data" / "fleet-gallery.json").write_text(json.dumps({"albums": [], "items": items}), encoding="utf-8")
    return root


def _car(fid, title, album="freight", type_="Boxcar", **extra):
    road, _, number = title.rpartition(" ")
    return {
        "id": fid,
        "album": album,
        "src": f"assets/fleet/{album}/{fid}.jpg",
        "thumb": "t.jpg",
        "title": title,
        "caption": f"{road} · {type_} · 40' steel",
        "credit": "Car roster",
        "road": road,
        "number": number,
        "type": type_,
        **extra,
    }


def _fleet(index):
    return [r for r in index["records"] if r["kind"] != "page"]


class FleetRecords(unittest.TestCase):
    def test_kinds_urls_and_text(self):
        root = _fleet_site(
            [
                _car("csx-2738", "CSX 2738", "locos", "Locomotive"),
                _car("c-o-w86", "C&O W86", "mow", "MOW"),
                _car("ttc-4678", "TTC 4678", "mow", "Streetcar"),
                _car("b-o-4674", "B&O 4674", "freight", "Hopper"),
            ]
        )
        recs = {r["title"]: r for r in _fleet(_index(root))}
        self.assertEqual(
            {t: r["kind"] for t, r in recs.items()},
            {"CSX 2738": "locomotive", "C&O W86": "mow", "TTC 4678": "mow", "B&O 4674": "car"},
        )
        self.assertEqual(recs["B&O 4674"]["url"], "photos/index.html#rolling-stock/b-o-4674")
        self.assertEqual(set(recs["B&O 4674"]), {"title", "url", "kind", "snippet", "text"})
        for word in ("B&O", "4674", "Hopper", "40' steel"):
            self.assertIn(word, recs["B&O 4674"]["text"])

    def test_only_public_display_fields_are_used(self):
        item = _car("csx-2738", "CSX 2738", rights="all rights reserved", internal="ops/car-cards/secret")
        item["src"] = "../ops/car-cards/car-images/IMG_1.png"
        (rec,) = _fleet(_index(_fleet_site([item])))
        blob = json.dumps(rec)
        for leak in ("ops/car-cards", "assets/fleet", "t.jpg", "rights", "secret", "Car roster", ".png", ".jpg"):
            self.assertNotIn(leak, blob)

    def test_long_captions_are_clipped(self):
        item = _car("a-1", "A 1")
        item["caption"] = "A · Boxcar · " + "long note " * 40
        (rec,) = _fleet(_index(_fleet_site([item])))
        self.assertLessEqual(len(rec["snippet"]), 160)

    def test_dropped_items_have_no_record(self):
        # The build's filter has already removed items whose photo is missing; the index reads what is left.
        root = _fleet_site([_car("a-1", "A 1")])
        self.assertEqual(len(_fleet(_index(root))), 1)
        (root / "data" / "fleet-gallery.json").write_text(json.dumps({"items": []}))
        self.assertEqual(_fleet(_index(root)), [])

    def test_item_without_id_is_skipped(self):
        items = [_car("", "A 1")]
        self.assertEqual(_fleet(_index(_fleet_site(items))), [])

    def test_no_data_file_no_records(self):
        self.assertEqual(_fleet(_index(_site({"photos/index.html": _page()}))), [])

    def test_check_accepts_known_ids_and_album_chips(self):
        root = _fleet_site([_car("a-1", "A 1")])
        index = _index(root)
        index["records"].append(dict(index["records"][-1], url="photos/index.html#rolling-stock/freight"))
        (root / "search-index.json").write_text(json.dumps(index), encoding="utf-8")
        self.assertEqual(check.index_problems(root), [])

    def test_check_rejects_an_id_not_in_the_data(self):
        root = _fleet_site([_car("a-1", "A 1")])
        index = _index(root)
        index["records"][-1]["url"] = "photos/index.html#rolling-stock/gone"
        (root / "search-index.json").write_text(json.dumps(index), encoding="utf-8")
        (problem,) = check.index_problems(root)
        self.assertIn("not an item id", problem)

    def test_check_flags_missing_and_duplicate_ids(self):
        root = _fleet_site([_car("a-1", "A 1"), _car("a-1", "A 2"), _car("", "A 3")])
        _index(root)
        joined = " ".join(check.index_problems(root))
        self.assertIn("used twice", joined)
        self.assertIn("has no id", joined)

    def test_source_data_has_unique_ids(self):
        items = json.loads((SCRIPTS.parent / "data" / "fleet-gallery.json").read_text())["items"]
        ids = [i.get("id") for i in items]
        self.assertTrue(all(ids))
        self.assertEqual(len(ids), len(set(ids)))


class FleetIdGuards(unittest.TestCase):
    def test_album_name_as_an_item_id_is_refused(self):
        root = _site({"index.html": _page(), "photos/index.html": _page(body=PHOTOS_CATS)})
        (root / "data").mkdir()
        items = [{"id": "freight", "title": "Freight"}, {"id": "csx-2738", "title": "CSX 2738"}]
        (root / "data" / "fleet-gallery.json").write_text(json.dumps({"items": items}), encoding="utf-8")
        self.assertEqual(len(check.fleet_id_problems(root)), 1)


class ReviewFixesStage2(unittest.TestCase):
    """Behaviour changed after the PR #392 review."""

    def test_album_slugs_come_from_the_photos_page(self):
        root = _site({"photos/index.html": _page(body=PHOTOS_CATS)})
        self.assertEqual(check.fleet_album_slugs(root), {"locomotives", "freight", "mow"})

    def test_offline_sheet_with_only_about_gets_a_record(self):
        root = _site({"crew/industries/index.html": _page()})
        (root / "data").mkdir()
        sheet = {"spotsheet": {"offline": [{"id": "demmler", "name": "Demmler Yard", "about": ["Where D749 goes."]}]}}
        (root / "data" / "crew.json").write_text(json.dumps(sheet), encoding="utf-8")
        (root / "data" / "industries.json").write_text('{"industries": []}', encoding="utf-8")
        self.assertEqual([r["title"] for r in build._industry_records(root)], ["Demmler Yard"])

    def test_crew_link_labels_are_indexed_but_not_their_paths(self):
        root = _site({"crew/ck1/index.html": _page()})
        (root / "data").mkdir()
        job = {
            "id": "ck1",
            "code": "CK1",
            "name": "Coke Transfer",
            "summary": "Coke.",
            "links": [{"label": "Scale Operating Instructions (EQ-01)", "href": "crew/scale/index.html"}],
        }
        (root / "data" / "crew.json").write_text(json.dumps({"jobs": [job]}), encoding="utf-8")
        (rec,) = build._crew_records(root)
        self.assertIn("EQ-01", rec["text"])
        self.assertNotIn("index.html", rec["text"])


# All three tabs' chip maps, as photos/index.html writes them.
ALL_CATS = (
    "<script>var CATS = {"
    ' historical: { chips: "#archive-kinds", attr: "data-kind", subs: { photos: "photo", ads: "ad", maps: "map" } },'
    ' layout: { chips: "#layout-albums", attr: "data-album", subs: { "session-night": "layout", panels: "panels", build: "progress" } },'
    ' "rolling-stock": { chips: "#album-bar", attr: "data-album", subs: { locomotives: "locos", freight: "freight" } } };</script>'
)


def _photos_site(archive=None, gallery=None, fleet=None, files=()) -> Path:
    """A built tree with the Photos page, any of the three data files, and small files at the given paths."""
    root = _site({"photos/index.html": _page(title="Photos — HART", body=f"<h1>Photos</h1><p>{INTRO}</p>" + ALL_CATS)})
    (root / "data").mkdir(exist_ok=True)
    for name, items, extra in (
        ("archive.json", archive, {"kinds": [{"id": "ad", "label": "Advertisement"}]}),
        ("gallery.json", gallery, {"albums": [{"id": "layout", "label": "Session night"}]}),
        ("fleet-gallery.json", fleet, {}),
    ):
        if items is not None:
            (root / "data" / name).write_text(json.dumps({**extra, "items": items}), encoding="utf-8")
    for rel in files:
        (root / rel).parent.mkdir(parents=True, exist_ok=True)
        (root / rel).write_bytes(b"x")
    return root


def _arch(aid="ad-1", **extra):
    return {
        "id": aid,
        "bucket": "curated",
        "kind": "ad",
        "title": "Isle of Chemicals",
        "caption": "A 1949 advertisement.",
        "date": "1949-05",
        "tags": ["neville-island", "chemicals"],
        "credit": "Chemical Society journal",
        "src": f"assets/archive/{aid}.jpg",
        "thumb": f"assets/archive/thumbs/{aid}.jpg",
        "source_url": "https://doi.org/10.1/x",
        "credit_confidence": "verified",
        "rights": "Trade advertisement",
        "reason": "kept for the plant view",
        "origin": "Desktop/private folder",
        **extra,
    }


def _pic(pid="layout-crew-lounge", **extra):
    return {
        "id": pid,
        "album": "layout",
        "src": f"assets/gallery/layout/{pid}.jpg",
        "thumb": f"assets/gallery/thumbs/layout/{pid}.jpg",
        "title": "Crew lounge",
        "caption": "Where operators gather.",
        "credit": "Layout photos",
        **extra,
    }


def _kind(index, kind):
    return [r for r in index["records"] if r["kind"] == kind]


class ArchiveRecords(unittest.TestCase):
    def test_curated_item_record_and_thumb(self):
        root = _photos_site(archive=[_arch()], files=["assets/archive/thumbs/ad-1.jpg"])
        (rec,) = _kind(_index(root), "archive")
        self.assertEqual(rec["url"], "photos/index.html#historical/ad-1")
        self.assertEqual(rec["thumb"], "assets/archive/thumbs/ad-1.jpg")
        self.assertEqual(rec["title"], "Isle of Chemicals")
        for word in ("1949-05", "Advertisement", "neville island", "Chemical Society journal", "A 1949 advertisement."):
            self.assertIn(word, rec["text"])
        self.assertEqual(check.index_problems(root), [])

    def test_hidden_buckets_and_private_items_are_left_out(self):
        items = [
            _arch("a"),
            _arch("b", bucket="discard"),
            _arch("c", bucket="review"),
            _arch("d", public=False),
            _arch("e", bucket=None),
        ]
        (rec,) = _kind(_index(_photos_site(archive=items)), "archive")
        self.assertTrue(rec["url"].endswith("/a"))

    def test_internal_fields_never_appear(self):
        (rec,) = _kind(_index(_photos_site(archive=[_arch()])), "archive")
        blob = json.dumps(rec)
        for leak in (
            "kept for the plant view",
            "Desktop",
            "Trade advertisement",
            "verified",
            "doi.org",
            "assets/archive/ad-1",
            ".jpg",
        ):
            self.assertNotIn(leak, blob)

    def test_credit_with_contact_details_is_dropped(self):
        for credit in ("Jo Smith jo@example.com", "Call 412-555-0100", "see https://example.com/me"):
            (rec,) = _kind(_index(_photos_site(archive=[_arch(credit=credit)])), "archive")
            self.assertNotIn(credit, rec["text"])
        (rec,) = _kind(_index(_photos_site(archive=[_arch(credit="Smith collection, 1921-1935")])), "archive")
        self.assertIn("1921-1935", rec["text"])

    def test_missing_thumb_file_means_no_thumb_field(self):
        (rec,) = _kind(_index(_photos_site(archive=[_arch()])), "archive")
        self.assertNotIn("thumb", rec)

    def test_item_without_id_is_skipped(self):
        self.assertEqual(_kind(_index(_photos_site(archive=[_arch("")])), "archive"), [])


class PhotoRecords(unittest.TestCase):
    def test_record_url_text_and_thumb(self):
        root = _photos_site(gallery=[_pic()], files=["assets/gallery/thumbs/layout/layout-crew-lounge.jpg"])
        (rec,) = _kind(_index(root), "photo")
        self.assertEqual(rec["url"], "photos/index.html#layout/layout-crew-lounge")
        self.assertEqual(rec["thumb"], "assets/gallery/thumbs/layout/layout-crew-lounge.jpg")
        for word in ("Where operators gather.", "Session night", "Layout photos"):
            self.assertIn(word, rec["text"])
        self.assertEqual(check.index_problems(root), [])

    def test_no_thumb_without_the_file_and_no_id_no_record(self):
        index = _index(_photos_site(gallery=[_pic(), _pic("")]))
        (rec,) = _kind(index, "photo")
        self.assertNotIn("thumb", rec)


class FleetThumbs(unittest.TestCase):
    def test_existing_thumb_is_carried_and_a_missing_one_is_not(self):
        fleet = [
            _car("a-1", "A 1", thumb="assets/fleet/thumbs/a-1.jpg"),
            _car("a-2", "A 2", thumb="assets/fleet/thumbs/gone.jpg"),
        ]
        recs = {r["title"]: r for r in _fleet(_index(_photos_site(fleet=fleet, files=["assets/fleet/thumbs/a-1.jpg"])))}
        self.assertEqual(recs["A 1"]["thumb"], "assets/fleet/thumbs/a-1.jpg")
        self.assertNotIn("thumb", recs["A 2"])

    def test_thumb_outside_the_build_is_refused(self):
        root = _photos_site(fleet=[_car("a-1", "A 1", thumb="../secret.jpg")], files=["../secret.jpg"])
        (rec,) = _fleet(_index(root))
        self.assertNotIn("thumb", rec)


class ArticleKind(unittest.TestCase):
    def test_only_listed_library_pages_are_articles(self):
        body = f"<h1>History</h1><p>{INTRO}</p>"
        root = _site(
            {
                "library/a.html": _page(body=body),
                "library/b.html": _page(body=body),
                "plants/index.html": _page(body=body),
            }
        )
        (root / "data").mkdir()
        listed = [{"id": "a", "href": "library/a.html"}, {"id": "p", "href": "plants/index.html"}]
        (root / "data" / "articles.json").write_text(json.dumps({"items": listed}), encoding="utf-8")
        kinds = {r["url"]: r["kind"] for r in _index(root)["records"]}
        self.assertEqual(kinds, {"library/a.html": "article", "library/b.html": "page", "plants/index.html": "page"})


class PhotoCheck(unittest.TestCase):
    def _with(self, root, rec_fields):
        index = _index(root)
        index["records"].append({"title": "t", "snippet": "s", "text": "", "kind": "photo", **rec_fields})
        (root / "search-index.json").write_text(json.dumps(index), encoding="utf-8")
        return check.index_problems(root)

    def test_thumb_must_be_a_built_string_path(self):
        root = _photos_site(archive=[_arch()], files=["assets/ok.jpg"])
        self.assertEqual(self._with(root, {"url": "photos/index.html", "thumb": "assets/ok.jpg"}), [])
        self.assertIn("thumb", " ".join(self._with(root, {"url": "photos/index.html", "thumb": "assets/gone.jpg"})))
        self.assertIn("thumb", " ".join(self._with(root, {"url": "photos/index.html", "thumb": "/assets/ok.jpg"})))
        self.assertIn("string", " ".join(self._with(root, {"url": "photos/index.html", "thumb": 5})))

    def test_other_extra_fields_are_still_refused(self):
        root = _photos_site()
        self.assertIn("exactly", " ".join(self._with(root, {"url": "photos/index.html", "extra": "x"})))

    def test_anchors_for_all_three_tabs_are_checked_against_the_data(self):
        root = _photos_site(archive=[_arch()], gallery=[_pic()], fleet=[_car("a-1", "A 1")])
        good = [
            "historical/ad-1",
            "layout/layout-crew-lounge",
            "rolling-stock/a-1",
            "historical/ads",
            "layout/session-night",
        ]
        for anchor in good:
            self.assertEqual(self._with(root, {"url": f"photos/index.html#{anchor}"}), [], anchor)
        for anchor in ("historical/gone", "layout/ad-1", "historical/a-1"):
            self.assertIn("not an item id", " ".join(self._with(root, {"url": f"photos/index.html#{anchor}"})), anchor)

    def test_a_hidden_bucket_id_is_not_a_public_anchor(self):
        root = _photos_site(archive=[_arch(), _arch("hid", bucket="discard")])
        self.assertIn("not an item id", " ".join(self._with(root, {"url": "photos/index.html#historical/hid"})))

    def test_id_guards_for_every_tab(self):
        root = _photos_site(archive=[_arch("ads"), _arch("x"), _arch("x")], gallery=[_pic("panels"), _pic("")])
        joined = " ".join(check.tab_id_problems(root, "historical") + check.tab_id_problems(root, "layout"))
        self.assertIn("id ads is a chip name", joined)
        self.assertIn("id x is used twice", joined)
        self.assertIn("id panels is a chip name", joined)
        self.assertIn("has no id", joined)

    def test_slugs_are_read_for_each_tab(self):
        root = _photos_site()
        self.assertEqual(check.tab_slugs(root, "layout"), {"session-night", "panels", "build"})
        self.assertEqual(check.tab_slugs(root, "historical"), {"photos", "ads", "maps"})


class SourceDataIds(unittest.TestCase):
    def test_source_gallery_and_archive_ids_are_unique_and_not_chip_names(self):
        page = (SCRIPTS.parent / "photos" / "index.html").read_text(encoding="utf-8")
        root = _site({"photos/index.html": page})
        for name, tab in (("gallery.json", "layout"), ("archive.json", "historical")):
            items = json.loads((SCRIPTS.parent / "data" / name).read_text())["items"]
            ids = [i.get("id") for i in items]
            self.assertTrue(all(ids), name)
            self.assertEqual(len(ids), len(set(ids)), name)
            self.assertTrue(check.tab_slugs(root, tab), name)  # the page's real CATS map was found
            self.assertFalse(set(ids) & check.tab_slugs(root, tab), name)

    def test_new_layout_items_get_a_numbered_slug(self):
        import serve_portal

        self.assertEqual(serve_portal._gallery_id("layout", "Dispatcher's desk", set()), "layout-dispatcher-s-desk")
        self.assertEqual(
            serve_portal._gallery_id("layout", "Crew lounge", {"layout-crew-lounge"}), "layout-crew-lounge-2"
        )
        self.assertEqual(serve_portal._gallery_id("layout", "", set()), "layout")


class ReviewFixesStage3(unittest.TestCase):
    """Behaviour changed after the PR #396 review."""

    def test_photo_outside_the_layout_tab_albums_gets_no_record_or_id(self):
        root = _photos_site(gallery=[_pic(), _pic("events-picnic", album="events")])
        self.assertEqual(
            [r["url"] for r in build._photo_records(root)], ["photos/index.html#layout/layout-crew-lounge"]
        )
        self.assertEqual(check.tab_ids(root, "layout"), {"layout-crew-lounge"})

    def test_search_thumb_is_a_small_square_copy(self):
        try:
            from PIL import Image
        except ImportError:
            self.skipTest("Pillow not installed")
        root = _photos_site(gallery=[_pic()])
        big = root / "assets/gallery/thumbs/layout/layout-crew-lounge.jpg"
        big.parent.mkdir(parents=True, exist_ok=True)
        Image.new("RGB", (640, 480), (90, 120, 150)).save(big)
        (rec,) = build._photo_records(root)
        build._search_thumbs([rec], root)
        self.assertTrue(rec["thumb"].startswith("assets/search/"))
        with Image.open(root / rec["thumb"]) as im:
            self.assertEqual(im.size, (build.SEARCH_THUMB_PX, build.SEARCH_THUMB_PX))

    def test_search_thumb_is_reused_until_its_source_changes(self):
        try:
            from PIL import Image
        except ImportError:
            self.skipTest("Pillow not installed")
        root = _photos_site(gallery=[_pic()])
        big = root / "assets/gallery/thumbs/layout/layout-crew-lounge.jpg"
        big.parent.mkdir(parents=True, exist_ok=True)
        Image.new("RGB", (640, 480), (90, 120, 150)).save(big)
        os.utime(big, (1_000_000, 1_000_000))

        def run():
            (rec,) = build._photo_records(root)
            build._search_thumbs([rec], root)
            return root / rec["thumb"]

        small = run()
        first = small.read_bytes()
        self.assertEqual(run().read_bytes(), first)
        with mock.patch.object(Image.Image, "save", side_effect=AssertionError("regenerated")):
            run()  # unchanged source: nothing is rebuilt
        # a replaced photo with an older mtime (as copy2 leaves it) and another size is still noticed
        Image.new("RGB", (700, 500), (200, 10, 10)).save(big)
        os.utime(big, (500_000, 500_000))
        self.assertNotEqual(run().read_bytes(), first)
        # a missing source keeps the copy that exists
        second = small.read_bytes()
        big.unlink()
        rec = {"thumb": "assets/gallery/thumbs/layout/layout-crew-lounge.jpg"}
        build._search_thumbs([rec], root)
        self.assertEqual((root / rec["thumb"]).read_bytes(), second)

    def test_a_thumb_that_is_not_an_image_is_kept(self):
        root = _photos_site(gallery=[_pic()], files=["assets/gallery/thumbs/layout/layout-crew-lounge.jpg"])
        (rec,) = build._photo_records(root)
        build._search_thumbs([rec], root)
        self.assertEqual(rec["thumb"], "assets/gallery/thumbs/layout/layout-crew-lounge.jpg")

    def test_a_thumb_that_cannot_be_copied_is_reported(self):
        try:
            import PIL  # noqa: F401
        except ImportError:
            self.skipTest("Pillow not installed")
        root = _photos_site(gallery=[_pic()], files=["assets/gallery/thumbs/layout/layout-crew-lounge.jpg"])
        (rec,) = build._photo_records(root)
        err = io.StringIO()
        with contextlib.redirect_stderr(err):
            build._search_thumbs([rec], root)
        self.assertIn("no small thumbnail for assets/gallery/thumbs/layout/layout-crew-lounge.jpg", err.getvalue())

    def test_without_pillow_the_grid_thumbs_stay_and_stderr_says_so(self):
        root = _photos_site(gallery=[_pic()], files=["assets/gallery/thumbs/layout/layout-crew-lounge.jpg"])
        (rec,) = build._photo_records(root)
        err = io.StringIO()
        with mock.patch.dict(sys.modules, {"PIL": None}), contextlib.redirect_stderr(err):
            build._search_thumbs([rec], root)
        self.assertEqual(rec["thumb"], "assets/gallery/thumbs/layout/layout-crew-lounge.jpg")
        self.assertIn("Pillow is not installed", err.getvalue())


if __name__ == "__main__":
    unittest.main()
