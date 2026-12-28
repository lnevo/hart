"""The repository guide's lists and counts follow the checkout, and the build stops on anything it cannot describe."""

import io
import sys
import unittest
from pathlib import Path
from unittest import mock

sys.path[:0] = [
    str(p / "tools/hartlib/src") for p in Path(__file__).resolve().parents if (p / "tools/hartlib/src").is_dir()
][:1] or sys.exit(f"no tools/hartlib/src above {__file__}")
import hartlib.root  # noqa: E402

SCRIPTS = hartlib.root.REPO_ROOT / "www/scripts"
hartlib.root.use("www/scripts")
import repo_guide_page as rg  # noqa: E402


class RepoGuide(unittest.TestCase):
    def setUp(self):
        self.page = (rg.ROOT / "www" / rg.PAGE_REL).read_text(encoding="utf-8")
        self.facts = rg.facts()

    def test_unknown_region_stops(self):
        with self.assertRaisesRegex(rg.PageError, "unknown region rg:nope"):
            rg.fill(self.page + "<!--rg:nope-->x<!--/rg-->", self.facts)

    def test_missing_region_stops(self):
        cut = self.page.replace("<!--rg:ops-count-->", "", 1)
        with self.assertRaisesRegex(rg.PageError, "missing .*ops-count"):
            rg.fill(cut, self.facts)

    def test_an_undescribed_name_stops(self):
        for table, key in (
            ("FOLDERS", "wiki"),
            ("SUBMODULES", "sts-helpers"),
            ("HARTLIB_OTHER", "parked"),
            ("HARTLIB_OTHER", "bands"),
        ):
            less = {k: v for k, v in getattr(rg, table).items() if k != key}
            with self.subTest(table, key=key), mock.patch.object(rg, table, less):
                with self.assertRaisesRegex(rg.PageError, rf"not described \['{key}'\]"):
                    rg.facts()
        with mock.patch.object(rg, "LAYOUT_TREE", {k: v for k, v in rg.LAYOUT_TREE.items() if k != ("output",)}):
            with self.assertRaisesRegex(rg.PageError, r"LAYOUT_TREE.*not described \['output'\]"):
                rg.facts()


class Cli(unittest.TestCase):
    def test_check_writes_nothing_and_says_current(self):
        with (
            mock.patch.object(rg, "write", side_effect=AssertionError("wrote")),
            mock.patch("sys.stdout", new_callable=io.StringIO) as out,
        ):
            self.assertEqual(0, rg.main(["--check"]))
        self.assertEqual("repository-guide.html is current\n", out.getvalue())

    def test_an_unknown_argument_is_a_usage_error_not_a_write_run(self):
        for argv in (["--chek"], ["check"], ["--check", "extra"]):
            with (
                self.subTest(argv),
                mock.patch.object(rg, "write", side_effect=AssertionError("wrote")),
                mock.patch("sys.stderr", new_callable=io.StringIO) as err,
                self.assertRaises(SystemExit) as stop,
            ):
                rg.main(argv)
            self.assertEqual(2, stop.exception.code)
            self.assertIn("usage:", err.getvalue())

    def test_an_error_goes_to_stderr_with_exit_1(self):
        with (
            mock.patch.object(rg, "write", side_effect=rg.PageError("a &amp; b")),
            mock.patch("sys.stdout", new_callable=io.StringIO) as out,
            mock.patch("sys.stderr", new_callable=io.StringIO) as err,
        ):
            self.assertEqual(1, rg.main([]))
        self.assertEqual("", out.getvalue())
        self.assertEqual("repo_guide_page: a & b\n", err.getvalue())

    def test_a_stale_page_fails_the_check_on_stderr(self):
        with (
            mock.patch.object(rg, "fill", return_value="changed"),
            mock.patch("sys.stderr", new_callable=io.StringIO) as err,
        ):
            self.assertEqual(1, rg.main(["--check"]))
        self.assertIn("is stale", err.getvalue())


if __name__ == "__main__":
    unittest.main()
