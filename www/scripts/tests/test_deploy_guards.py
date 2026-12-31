"""Deploy guards: a build without the photo mirrors, or with no last-deploy record, must stop."""

import io
import json
import sys
import tempfile
import unittest
from contextlib import redirect_stderr, redirect_stdout
from pathlib import Path
from unittest import mock

sys.path[:0] = [
    str(p / "tools/hartlib/src") for p in Path(__file__).resolve().parents if (p / "tools/hartlib/src").is_dir()
][:1] or sys.exit(f"no tools/hartlib/src above {__file__}")
import hartlib.root  # noqa: E402

SCRIPTS = hartlib.root.REPO_ROOT / "www/scripts"
hartlib.root.use("www/scripts")
import check_portal_build as check  # noqa: E402
import prepare_site as build  # noqa: E402


def _portal(tmp: str, items: dict[str, list[dict]]) -> Path:
    portal = Path(tmp) / "repo" / "www"
    (portal / "data").mkdir(parents=True)
    for name, rows in items.items():
        (portal / "data" / name).write_text(json.dumps({"items": rows}), encoding="utf-8")
    return portal


class MissingMirrorsTest(unittest.TestCase):
    def test_mirror_photo_without_original_is_reported(self):
        with tempfile.TemporaryDirectory() as tmp:
            portal = _portal(tmp, {"gallery.json": [{"src": "../media/photos-layout/a.jpg"}]})
            self.assertEqual(build._missing_mirrors(portal)[-1], "data/gallery.json: ../media/photos-layout/a.jpg")

    def test_present_original_and_tracked_assets_pass(self):
        with tempfile.TemporaryDirectory() as tmp:
            portal = _portal(
                tmp,
                {
                    "fleet-gallery.json": [{"src": "../ops/car-cards/x.png"}, {"src": "assets/panels/p.png"}],
                },
            )
            original = portal.parent / "ops" / "car-cards" / "x.png"
            original.parent.mkdir(parents=True)
            original.write_bytes(b"x")
            self.assertEqual([m for m in build._missing_mirrors(portal) if m.startswith("data/")], [])

    def test_private_and_review_items_are_not_required(self):
        with tempfile.TemporaryDirectory() as tmp:
            portal = _portal(
                tmp,
                {
                    "archive.json": [
                        {"src": "../media/hart-research/a.jpg", "public": False},
                        {"src": "../media/hart-research/b.jpg", "bucket": "review"},
                    ]
                },
            )
            self.assertEqual([m for m in build._missing_mirrors(portal) if m.startswith("data/")], [])


class PreviousManifestTest(unittest.TestCase):
    def _run(self, *extra: str) -> int:
        with tempfile.TemporaryDirectory() as tmp:
            dist = Path(tmp) / "dist"
            dist.mkdir()
            (dist / "search-index.json").write_text(
                '{"version": 1, "generated": "2026-01-01T00:00:00Z", "records": []}'
            )
            argv = ["check_portal_build.py", "--dist", str(dist), "--previous", str(Path(tmp) / "absent.json"), *extra]
            # why: main() writes a check-total row; keep it out of the real step-timings log
            with (
                mock.patch.object(sys, "argv", argv),
                mock.patch.object(check.share_cards, "report", return_value=0),
                mock.patch.dict("os.environ", {"HART_STEP_TIMINGS_LOG": ""}),
                redirect_stdout(io.TextIOWrapper(io.BytesIO())),
                redirect_stderr(io.StringIO()),
            ):
                return check.main()

    def test_missing_previous_manifest_stops(self):
        self.assertEqual(self._run(), 3)

    def test_force_accepts_missing_previous_manifest(self):
        self.assertEqual(self._run("--allow-drop"), 0)


class ManifestTest(unittest.TestCase):
    def test_counts_pages_and_share_cards(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            (root / "assets" / "share").mkdir(parents=True)
            (root / "assets" / "share" / "a.jpg").write_bytes(b"x")
            (root / "index.html").write_text("x")
            (root / "a" / "b.html").parent.mkdir()
            (root / "a" / "b.html").write_text("x")
            summary = check.manifest(root)
            self.assertEqual((summary["files"], summary["html_pages"], summary["share_cards"]), (3, 2, 1))

    def test_a_missing_previous_manifest_or_a_drop_stops_unless_allowed(self):
        with tempfile.TemporaryDirectory() as tmp:
            old = Path(tmp) / "old.json"
            old.write_text(json.dumps({"html_pages": 100}), encoding="utf-8")
            args = mock.Mock(previous=str(old), allow_drop=False)
            with redirect_stdout(io.StringIO()), redirect_stderr(io.StringIO()):
                self.assertEqual(check._drop_status(args, {"html_pages": 80}), 3)
                self.assertEqual(check._drop_status(args, {"html_pages": 100}), 0)
                self.assertEqual(check._drop_status(mock.Mock(previous=str(old) + "x", allow_drop=False), {}), 3)
                self.assertEqual(check._drop_status(mock.Mock(previous=str(old) + "x", allow_drop=True), {}), 0)

    def test_the_deploy_record_is_not_a_count(self):
        old = {"html_pages": 100, "deploy": {"commit": "abc"}}
        self.assertEqual(check.drops({"html_pages": 95}, old), [])
        self.assertEqual(check.drops({"html_pages": 80}, old), ["html_pages: 100 → 80"])


class SkippedLinksTest(unittest.TestCase):
    """A built page that links a file the build leaves out is named, whatever the folder depth."""

    def test_link_to_skipped_file_or_folder_is_reported(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            (root / "ai").mkdir()
            (root / "ai" / "construction.html").write_text(
                '<a href="../helix/build-status.html">s</a> <a href="/scripts/x.py">x</a>'
                ' <a href="../helix/index.html">ok</a> <a href="https://example.org/helix/build-status.html">ext</a>',
                encoding="utf-8",
            )
            bad = check.skipped_links(root, {Path("helix/build-status.html")}, {Path("scripts")})
        self.assertEqual(
            bad,
            [
                "ai/construction.html: ../helix/build-status.html (skipped by the build)",
                "ai/construction.html: /scripts/x.py (skipped by the build)",
            ],
        )

    def test_build_skip_lists_are_read(self):
        self.assertIn(Path("helix/build-status.html"), build.SKIP_FILES)
        self.assertIn(Path("scripts"), build.SKIP_DIRS)


class ThemeHeadTest(unittest.TestCase):
    def problems(self, pages: dict[str, str]) -> list[str]:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            for rel, text in pages.items():
                (root / rel).parent.mkdir(parents=True, exist_ok=True)
                (root / rel).write_text(text, encoding="utf-8")
            return check.theme_head_problems(root)

    def test_pages_with_the_script_pass(self):
        head = '<head><link rel="stylesheet" href="../css/ops.css"><script src="../js/theme.js"></script></head>'
        headless = '<meta charset="utf-8"><script src="../../js/theme.js"></script><style></style><body></body>'
        self.assertEqual(
            self.problems(
                {
                    "a/index.html": head,
                    "404.html": head.replace("../", "/"),
                    "b/c.html": headless,
                    "d.html": '<head><script src="js/theme.js?v=2"></script></head>',
                }
            ),
            [],
        )

    def test_missing_deferred_or_body_script_is_named(self):
        pages = {
            "none.html": "<head><title>x</title></head><body></body>",
            "defer.html": '<head><script defer src="js/theme.js"></script></head>',
            "body.html": '<head></head><body><script src="js/theme.js"></script></body>',
        }
        self.assertEqual([p.split(":")[0] for p in self.problems(pages)], ["body.html", "defer.html", "none.html"])

    def test_the_google_verification_file_is_left_out(self):
        self.assertEqual(self.problems({"google542f49f1175c633f.html": "google-site-verification: x"}), [])

    def test_any_page_under_benchwork_is_left_out_and_a_neighbour_is_not(self):
        bare = "<head><title>x</title></head><body></body>"
        pages = {"benchwork/index.html": bare, "benchwork/sheets/a.html": bare, "benchworks/index.html": bare}
        self.assertEqual([p.split(":")[0] for p in self.problems(pages)], ["benchworks/index.html"])


if __name__ == "__main__":
    unittest.main()
