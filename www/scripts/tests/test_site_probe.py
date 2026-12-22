import json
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


class RestoresOnSigterm(unittest.TestCase):
    def test_a_sigterm_to_the_probe_leaves_the_edited_source_as_it_was(self):
        import os
        import signal
        import subprocess
        import time

        with tempfile.TemporaryDirectory() as tmp:
            src = Path(tmp) / "page.html"
            src.write_text("<body>hi</body>", encoding="utf-8")
            ready = Path(tmp) / "ready"
            # why: a child that runs the real main() with a build that signals it is mid-edit and then waits
            code = (
                "import sys, time, pathlib\n"
                f"sys.path[:0] = [{str(Path(site_probe.__file__).parent)!r}]\n"
                "import site_probe\n"
                "def slow(dest, full):\n"
                f"    if full: pathlib.Path({str(ready)!r}).write_text('x'); time.sleep(60)\n"
                f"    dest.mkdir(parents=True, exist_ok=True)\n"
                f"site_probe.subprocess.run = lambda cmd, **kw: slow(__import__('pathlib').Path(cmd[2]), '--full' in cmd)\n"
                f"sys.exit(site_probe.main([{str(src)!r}]))\n"
            )
            child = subprocess.Popen([sys.executable, "-c", code], env={**os.environ, "PYTHONPATH": ""})
            for _ in range(200):
                if ready.exists():
                    break
                time.sleep(0.05)
            self.assertTrue(ready.exists(), "the probe never reached its full build")
            self.assertIn("probe edit", src.read_text(encoding="utf-8"))  # why: it is mid-edit now
            child.send_signal(signal.SIGTERM)
            self.assertEqual(child.wait(timeout=20), 143)
            self.assertEqual(src.read_text(encoding="utf-8"), "<body>hi</body>")


class EditHelpers(unittest.TestCase):
    def test_append_line_goes_before_the_closing_body_tag(self):
        self.assertEqual(site_probe.append_line("<body>a</body>"), "<body>a<p>probe edit</p>\n</body>")

    def test_change_first_text_edits_the_first_plain_string_only(self):
        out = site_probe.change_first_text('{"n": 1, "u": "a/b", "t": "hello", "t2": "world"}')
        self.assertIn('"hello probe"', out)
        self.assertIn('"world"', out)
        self.assertIn('"a/b"', out)


class SiteBuildFixture(base.FullBuild):
    # why: CI's check: on the FullBuild fixture, an incremental build and a full build of an edited source are equal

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

    def test_a_stale_saved_fact_makes_the_incremental_tree_differ_and_the_probe_says_so(self):
        # why: the probe is the audit of the fact stores; a saved fact that no longer matches its page must show up
        for name, wrong in (
            ("page-facts.json", [True, None, []]),
            ("search-facts.json", [None]),
            ("leak-facts.json", [[1, "x"]]),
        ):
            self.assert_probe_sees(name, wrong)

    def assert_probe_sees(self, name: str, wrong: list) -> None:
        def break_facts(dest: Path, full: bool) -> None:
            if dest.name == "incremental":
                facts = Path(self._tmp.name) / "cache" / name
                data = json.loads(facts.read_text(encoding="utf-8"))
                data["facts"] = dict.fromkeys(data["facts"], wrong)
                facts.write_text(json.dumps(data), encoding="utf-8")
            self.build_into(dest, full)

        edit = site_probe.Edit(self.portal / "about/index.html", site_probe.append_line)
        work = Path(self._tmp.name) / f"work-{name}"
        try:
            got = site_probe.probe(break_facts, [edit], work, ignore=("assets/search/",))
        except AssertionError:
            return  # why: a build that fails on the stale fact is seen too
        self.assertTrue(got[edit.path.as_posix()], f"a stale fact went unseen in {name}")

    def run_code(self, dest: Path) -> int:
        import contextlib
        import io

        with (
            mock.patch.object(sys, "argv", ["prepare", str(dest)]),
            contextlib.redirect_stdout(io.StringIO()),
            contextlib.redirect_stderr(io.StringIO()),
        ):
            return build.main()

    def test_search_records_are_made_again_only_for_the_page_that_changed(self):
        import portal_search_index as psi

        self.build_into(Path(self._tmp.name) / "o1", False)
        with mock.patch.object(psi, "_index_record", wraps=psi._index_record) as spy:
            self.build_into(Path(self._tmp.name) / "o2", False)
            self.assertEqual(spy.call_count, 0)
            self.track(
                "about/index.html",
                base._page("About — HART", "<h1>About</h1><p>A new paragraph of enough words to index.</p>"),
            )
            self.build_into(Path(self._tmp.name) / "o3", False)
        self.assertEqual([c.args[0].as_posix() for c in spy.call_args_list], ["about/index.html"])

    def test_a_leak_found_before_is_found_again_from_the_saved_scan_and_a_new_one_is_found(self):
        page = self.portal / "docs/page.html"
        clean = page.read_text(encoding="utf-8")
        self.assertEqual(self.run_code(Path(self._tmp.name) / "o1"), 0)
        page.write_text(clean.replace("</body>", "<p>see /Users/someone/private</p></body>"), encoding="utf-8")
        self.assertEqual(self.run_code(Path(self._tmp.name) / "o2"), 1)  # why: a new leak is found
        self.assertEqual(self.run_code(Path(self._tmp.name) / "o3"), 1)  # why: the saved hit still fails the build
        page.write_text(clean, encoding="utf-8")
        self.assertEqual(self.run_code(Path(self._tmp.name) / "o4"), 0)


for _name in [n for n in dir(base.FullBuild) if n.startswith("test_")]:
    setattr(SiteBuildFixture, _name, None)
SiteBuildFixture.test_an_edited_page_and_an_edited_data_file_give_the_same_tree_both_ways = SiteBuildFixture.__dict__[
    "test_an_edited_page_and_an_edited_data_file_give_the_same_tree_both_ways"
]

if __name__ == "__main__":
    unittest.main()
