import sys
import tempfile
import unittest
from pathlib import Path
from unittest import mock

sys.path[:0] = [
    str(p / "tools/hartlib/src") for p in Path(__file__).resolve().parents if (p / "tools/hartlib/src").is_dir()
][:1] or sys.exit(f"no tools/hartlib/src above {__file__}")
import hartlib.root  # noqa: E402

hartlib.root.use("www/scripts/tests")
import test_prepare_pages_stages as base  # noqa: E402  # why: puts www/scripts on the path

import site_probe  # noqa: E402

build = base.build


class TreeDiff(unittest.TestCase):
    def setUp(self):
        self._tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self._tmp.cleanup)
        self.a, self.b = Path(self._tmp.name) / "a", Path(self._tmp.name) / "b"
        for root in (self.a, self.b):
            (root / "x").mkdir(parents=True)
            (root / "x/p.html").write_text("same", encoding="utf-8")

    def test_equal_trees_have_no_difference(self):
        self.assertEqual(site_probe.tree_diff(self.a, self.b), [])

    def test_a_changed_a_missing_and_an_extra_file_are_each_named(self):
        (self.a / "x/p.html").write_text("other", encoding="utf-8")
        (self.a / "only-a.txt").write_text("1", encoding="utf-8")
        (self.b / "only-b.txt").write_text("2", encoding="utf-8")
        self.assertEqual(
            site_probe.tree_diff(self.a, self.b),
            [
                "differs: x/p.html",
                "only in the full build: only-b.txt",
                "only in the incremental build: only-a.txt",
            ],
        )

    def test_ignored_prefixes_are_left_out(self):
        (self.a / "assets/search").mkdir(parents=True)
        (self.a / "assets/search/t.jpg").write_text("1", encoding="utf-8")
        self.assertEqual(site_probe.tree_diff(self.a, self.b, ignore=("assets/search/",)), [])


class ProbeWithFakeBuilds(unittest.TestCase):
    def setUp(self):
        self._tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self._tmp.cleanup)
        self.work = Path(self._tmp.name) / "work"
        self.src = Path(self._tmp.name) / "page.html"
        self.src.write_text("<body>hi</body>", encoding="utf-8")

    def edits(self):
        return [site_probe.Edit(self.src, site_probe.append_line)]

    def test_a_build_that_ignores_the_cache_passes_and_the_source_is_restored(self):
        def honest(dest: Path, full: bool) -> None:
            dest.mkdir(parents=True)
            (dest / "page.html").write_text(self.src.read_text(encoding="utf-8"), encoding="utf-8")

        got = site_probe.probe(honest, self.edits(), self.work)
        self.assertEqual(got, {self.src.as_posix(): []})
        self.assertEqual(self.src.read_text(encoding="utf-8"), "<body>hi</body>")

    def test_a_build_that_reuses_a_stale_output_fails_and_names_the_file(self):
        saved: dict[str, str] = {}

        def stale(dest: Path, full: bool) -> None:
            dest.mkdir(parents=True)
            text = self.src.read_text(encoding="utf-8")
            if not full and "page" in saved:
                text = saved["page"]  # why: an incremental build that did not see the edit
            saved.setdefault("page", text)
            (dest / "page.html").write_text(text, encoding="utf-8")

        got = site_probe.probe(stale, self.edits(), self.work)
        self.assertEqual(got[self.src.as_posix()], ["differs: page.html"])

    def test_the_source_is_restored_when_a_build_fails(self):
        def broken(dest: Path, full: bool) -> None:
            if full:
                raise RuntimeError("build failed")
            dest.mkdir(parents=True)

        with self.assertRaises(RuntimeError):
            site_probe.probe(broken, self.edits(), self.work)
        self.assertEqual(self.src.read_text(encoding="utf-8"), "<body>hi</body>")


class EditHelpers(unittest.TestCase):
    def test_append_line_goes_before_the_closing_body_tag(self):
        self.assertEqual(site_probe.append_line("<body>a</body>"), "<body>a<p>probe edit</p>\n</body>")

    def test_change_first_text_edits_the_first_plain_string_only(self):
        out = site_probe.change_first_text('{"n": 1, "u": "a/b", "t": "hello", "t2": "world"}')
        self.assertIn('"hello probe"', out)
        self.assertIn('"world"', out)
        self.assertIn('"a/b"', out)


class SiteBuildFixture(base.FullBuild):
    """CI's check: on the FullBuild fixture, an incremental build and a full build of an edited source are equal."""

    def build_into(self, dest: Path, full: bool) -> None:
        import contextlib
        import io

        with (
            mock.patch.object(sys, "argv", ["prepare", str(dest), *(["--full"] if full else [])]),
            contextlib.redirect_stdout(io.StringIO()),
            contextlib.redirect_stderr(io.StringIO()),
        ):
            self.assertEqual(build.main(), 0)

    def test_an_edited_page_and_an_edited_data_file_give_the_same_tree_both_ways(self):
        edits = [
            site_probe.Edit(self.portal / "about/index.html", site_probe.append_line),
            site_probe.Edit(self.portal / "data/site.json", site_probe.change_first_text),
        ]
        got = site_probe.probe(
            self.build_into, edits, Path(self._tmp.name) / "work", ignore=("assets/search/", "search-index.json")
        )
        self.assertEqual(got, {e.path.as_posix(): [] for e in edits})


for _name in [n for n in dir(base.FullBuild) if n.startswith("test_")]:
    setattr(SiteBuildFixture, _name, None)
SiteBuildFixture.test_an_edited_page_and_an_edited_data_file_give_the_same_tree_both_ways = SiteBuildFixture.__dict__[
    "test_an_edited_page_and_an_edited_data_file_give_the_same_tree_both_ways"
]

if __name__ == "__main__":
    unittest.main()
