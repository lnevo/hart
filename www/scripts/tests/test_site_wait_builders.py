"""The site wait list's builder rows: docs/hosts/DEPLOY.md, G0c."""

from __future__ import annotations

import inspect
import re
import sys
import unittest
import unittest.mock
from pathlib import Path

sys.path[:0] = [
    str(p / "tools/hartlib/src") for p in Path(__file__).resolve().parents if (p / "tools/hartlib/src").is_dir()
][:1] or sys.exit(f"no tools/hartlib/src above {__file__}")
import hartlib.root  # noqa: E402

with unittest.mock.patch.object(sys, "path", list(sys.path)):
    hartlib.root.use("tools/hosts/deploy")
    import site_wait


class SiteWaitBuildersTest(unittest.TestCase):
    def test_every_builder_of_a_site_view_is_a_builder_row(self) -> None:
        # why: the site's own list of built files (VIEWS, TRACKED) names each builder; one of them not in the wait list would deploy unchecked
        with unittest.mock.patch.object(sys, "path", list(sys.path)):
            hartlib.root.use("www/scripts")
            import site_views
            import site_package
        root = hartlib.root.REPO_ROOT
        writers = set()
        for make in (*site_views.VIEWS.values(), *site_package.TRACKED.values()):
            source = inspect.getsourcefile(make)
            if source and Path(source).is_relative_to(root):
                writers.add(Path(source).relative_to(root).as_posix())
        self.assertTrue(writers)
        missing = sorted(p for p in writers if site_wait.kind(site_wait.Change(p), frozenset()) != site_wait.BUILDER)
        self.assertEqual([], missing, "add them as builder rows of tools/hosts/deploy/site_wait.csv")

    def test_every_tool_the_site_build_loads_by_path_is_a_builder_row(self) -> None:
        # why: tools site_package.py and prepare_site.py load by path; a change to one must wait
        root = hartlib.root.REPO_ROOT
        loaded = set()
        for rel in ("jmri/build/site/site_package.py", "www/scripts/prepare_site.py"):
            text = (root / rel).read_text(encoding="utf-8")
            loaded |= {p for p in LOADED_PATH.findall(text) if (root / p).is_file()}
        self.assertIn("jmri/build/anyrail/levels_page.py", loaded)
        missing = sorted(p for p in loaded if site_wait.kind(site_wait.Change(p), frozenset()) != site_wait.BUILDER)
        self.assertEqual([], missing, "add them as builder rows of tools/hosts/deploy/site_wait.csv")


LOADED_PATH = re.compile(r"[\"']([\w.-]+(?:/[\w.-]+)+\.(?:py|sh|js))[\"']")


if __name__ == "__main__":
    unittest.main()
