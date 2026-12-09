"""Per-page cache of ux_measure.py: wiki/projects/ux-eight.md."""

from __future__ import annotations

import copy
import functools
import http.server
import json
import shutil
import sys
import tempfile
import threading
import unittest
from pathlib import Path
from typing import Any
from unittest import mock

sys.path[:0] = [
    str(p / "tools/hartlib/src") for p in Path(__file__).resolve().parents if (p / "tools/hartlib/src").is_dir()
][:1] or sys.exit(f"no tools/hartlib/src above {__file__}")
import hartlib.root  # noqa: E402

hartlib.root.use("tools/agent")
hartlib.root.use("tools/audit/tests")
import test_ux_measure as base  # noqa: E402
import ux_measure  # noqa: E402
import ux_page_cache  # noqa: E402


class Site(unittest.TestCase):
    # why: a served folder where /a/ loads /site.css and /logo.png and /b/ loads nothing; Chrome is a stub
    def setUp(self) -> None:
        self.dir = tempfile.TemporaryDirectory()
        self.root = Path(self.dir.name)
        for path, body in {"a/index.html": "a1", "b/index.html": "b1", "site.css": "c1", "logo.png": "p1"}.items():
            self.write(path, body)
        handler = functools.partial(base.Quiet, directory=str(self.root / "www"))
        self.server = http.server.ThreadingHTTPServer(("127.0.0.1", 0), handler)
        threading.Thread(target=self.server.serve_forever, daemon=True).start()
        self.base = f"http://127.0.0.1:{self.server.server_address[1]}"
        self.measured: list[str] = []

    def tearDown(self) -> None:
        self.server.shutdown()
        self.server.server_close()
        self.dir.cleanup()

    def write(self, path: str, body: str) -> None:
        out = self.root / "www" / path
        out.parent.mkdir(parents=True, exist_ok=True)
        out.write_text(body, encoding="utf-8")

    def page(self, browser: Any, url: str, probe: str, axe: str, rubric: Any) -> dict[str, Any]:
        path = url.removeprefix(self.base)
        self.measured.append(path)
        got = base.Rules().page_data()
        if path == "/a/":
            got["requests"] = {self.base + "/site.css": "Stylesheet", self.base + "/logo.png": "Image"}
        return got

    def go(self, fresh: bool = False) -> tuple[list[str], dict[str, Any], Path | None]:
        self.measured = []
        args = ux_measure.argparse.Namespace(
            commit="HEAD", base=self.base, pages=["/a/", "/b/"], workers=1, fresh=fresh, rubric="ux-2"
        )
        with (
            mock.patch.object(ux_measure, "CACHE", self.root / "cache"),
            mock.patch.object(ux_measure.ux_cdp, "Browser"),
            mock.patch.object(ux_measure, "axe_source", return_value=""),
            mock.patch.object(ux_measure, "measure_page", side_effect=self.page),
            mock.patch.object(ux_measure, "check_links", return_value={"status": {}, "ids": {}}),
            mock.patch.object(ux_measure.ux_strict, "check_outbound", return_value={"external": {}, "hops": {}}),
        ):
            path, result = ux_measure.run(args, lambda m: None)
        return sorted(self.measured), result, path

    def test_only_the_page_whose_html_or_loaded_file_changed_is_measured_again(self) -> None:
        self.assertEqual(["/a/", "/b/"], self.go()[0])
        self.assertEqual([], self.go()[0])
        self.write("b/index.html", "b2")
        self.assertEqual(["/b/"], self.go()[0])
        self.write("site.css", "c2")
        self.assertEqual(["/a/"], self.go()[0])
        self.write("logo.png", "a larger picture")
        self.assertEqual(["/a/"], self.go()[0])

    def test_a_run_from_the_cache_writes_what_a_full_run_writes(self) -> None:
        self.go()
        self.write("b/index.html", "b2")
        measured, mixed, path = self.go()
        self.assertEqual(["/b/"], measured)
        self.assertIsNotNone(path)
        _, full, full_path = self.go(fresh=True)
        self.assertEqual(path, full_path)
        self.assertEqual(json.dumps(full, sort_keys=True), json.dumps(mixed, sort_keys=True))
        self.assertFalse(any("requests" in d for d in full["pages"].values()))

    def test_a_scoring_change_scores_the_kept_pages_and_a_measuring_change_measures_them(self) -> None:
        _, first, first_path = self.go()
        with mock.patch.object(ux_measure, "score_version", return_value="other scoring"):
            measured, again, path = self.go()
        self.assertEqual([], measured)
        self.assertNotEqual(first_path, path)
        self.assertEqual(first["areas"], again["areas"])
        with mock.patch.object(ux_page_cache, "measure_version", return_value="other measuring"):
            self.assertEqual(["/a/", "/b/"], self.go()[0])

    def test_a_page_not_read_is_measured_and_the_run_not_cached(self) -> None:
        self.go()
        shutil.rmtree(self.root / "www" / "b")
        measured, result, path = self.go()
        self.assertEqual(["/b/"], measured)
        self.assertIsNone(path)
        self.assertIsNone(result["site"])


class Measures(unittest.TestCase):
    def test_the_measuring_version_follows_the_run_and_axe_settings_not_the_ladders(self) -> None:
        rubric = ux_measure.load_rubric()
        first = ux_page_cache.measure_version(rubric)
        self.assertEqual(first, ux_page_cache.measure_version(ux_measure.rubric_for("ux-2")))
        slower = copy.deepcopy(rubric)
        slower["run"]["settle_s"] += 1
        self.assertNotEqual(first, ux_page_cache.measure_version(slower))


if __name__ == "__main__":
    unittest.main()
