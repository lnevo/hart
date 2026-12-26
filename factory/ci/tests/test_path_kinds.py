"""factory/ci/path_kinds.py: every tracked path has a row, an unmapped path runs everything, the overrides hold."""

from __future__ import annotations

import io
import subprocess
import sys
import tempfile
import unittest
from contextlib import redirect_stderr, redirect_stdout
from pathlib import Path
from unittest import mock

sys.path[:0] = [
    str(p / "tools/hartlib/src") for p in Path(__file__).resolve().parents if (p / "tools/hartlib/src").is_dir()
][:1] or sys.exit(f"no tools/hartlib/src above {__file__}")
import hartlib.root

ROOT = hartlib.root.REPO_ROOT
hartlib.root.use("factory/ci")
import path_kinds as pk

ROWS = pk.load()


def tracked() -> list[str]:
    out = subprocess.run(["git", "ls-files", "-z"], cwd=ROOT, capture_output=True, text=True, check=True).stdout
    return [p for p in out.split("\0") if p]


class Coverage(unittest.TestCase):
    def test_every_tracked_path_has_a_row(self) -> None:
        self.assertEqual(
            [], pk.unmapped(tracked(), ROWS), "give the new folder or file a row in factory/ci/path_kinds.csv"
        )

    def test_an_unmapped_folder_fails_the_coverage_check_but_runs_everything(self) -> None:
        paths = [*tracked(), "newfolder/page.html", "newfolder/deeper/data.csv"]
        self.assertEqual(["newfolder/page.html", "newfolder/deeper/data.csv"], pk.unmapped(paths, ROWS))
        self.assertEqual("full", pk.kind_of("newfolder/page.html", ROWS))
        self.assertEqual(frozenset({"full"}), pk.classify(["newfolder/page.html"], ROWS))
        self.assertIn("full", pk.classify(["www/index.html", "newfolder/page.html"], ROWS))


class Overrides(unittest.TestCase):
    def test_each_kind_by_its_folder(self) -> None:
        for path, kind in (
            ("www/index.html", "website"),
            ("www/data/crew.json", "website"),
            ("www/css/ai.css", "website"),
            ("ops/hart-ops/data/trains.csv", "ops"),
            ("ops/hart-ops/docs/note.md", "ops"),
            ("docs/jmri/TRACK_LENGTHS.md", "docs"),
            ("wiki/projects/rerail.md", "docs"),
        ):
            with self.subTest(path=path):
                self.assertEqual(kind, pk.kind_of(path, ROWS))

    def test_layout_paths_are_full(self) -> None:
        self.assertEqual(("full", "docs", "website", "ops"), pk.KINDS)
        for path in ("jmri/layouts/hart/output/tables.xml", "cats/layouts/hart/desk.xml", "cats/hart_trains.csv"):
            with self.subTest(path=path):
                self.assertEqual("full", pk.kind_of(path, ROWS))

    def test_only_a_content_ending_narrows_the_website_and_ops(self) -> None:
        for folder, kind in (("www/x", "website"), ("ops/hart-ops/x", "ops")):
            for ending in ("html", "css", "json", "csv", "md", "svg", "png", "jpg", "jpeg", "webp", "pdf"):
                with self.subTest(folder=folder, ending=ending):
                    self.assertEqual(kind, pk.kind_of(f"{folder}/a.{ending}", ROWS))
            for name in ("a", "a.PY", "a.HTML", "a.cfg", "a.lock", "a.pth", "a.xml", "a.docx", "a.mp4", "a.csv "):
                with self.subTest(folder=folder, name=name):
                    self.assertEqual("full", pk.kind_of(f"{folder}/{name}", ROWS))

    def test_a_gitlink_is_full(self) -> None:
        out = subprocess.run(["git", "ls-files", "-s"], cwd=ROOT, capture_output=True, text=True, check=True).stdout
        links = [line.split("\t", 1)[1] for line in out.splitlines() if line.startswith("160000")]
        self.assertTrue(links)
        for link in links:
            with self.subTest(link=link):
                self.assertEqual("full", pk.kind_of(link, ROWS))

    def test_code_scripts_tests_and_rules_are_full_wherever_they_lie(self) -> None:
        for path in (
            "factory/check.sh",
            "www/scripts/build.py",
            "www/js/nav.js",
            "www/admin/decisions/index.php",
            "ops/lib/hartops/x.py",
            "ops/hart-ops/publications/crew_master.py",
            "ops/hart-ops/requirements-test.txt",
            "ops/station_maps/maps/a.svg",
            "jmri/build/schematic/a.py",
            "jmri/layouts/hart/scripts/a.py",
            "cats/scripts/a.py",
            "www/tests/x.html",
            "ops/hart-ops/data/tests/x.csv",
            "www/AGENTS.md",
            "docs/jmri/AGENTS.md",
            "AGENTS.md",
            "docs/wiring/scripts/a.py",
            "docs/pipeline-map/checks-and-remote.md",
            "docs/benchwork/helix/model.stl",
            "wiki/rulings.toml",
            "archive/old.md",
            "external/model-railroad-skills",
            ".github/workflows/check.yml",
            ".claude/skills/coordinate/merging.md",
            "Makefile",
            "ruff.toml",
        ):
            with self.subTest(path=path):
                self.assertEqual("full", pk.kind_of(path, ROWS))

    def test_the_first_matching_row_wins(self) -> None:
        self.assertEqual(("www/scripts/*", "full"), pk.row_of("www/scripts/a.html", ROWS))
        self.assertEqual(("www/*.html", "website"), pk.row_of("www/a.html", ROWS))
        self.assertEqual("full", pk.kind_of("docs/x.md", [("docs/*", "full"), ("docs/*.md", "docs")]))


class Classify(unittest.TestCase):
    def test_the_kinds_of_a_mixed_change_are_all_named(self) -> None:
        self.assertEqual(
            frozenset({"docs", "website", "ops"}),
            pk.classify(["wiki/a.md", "www/a.html", "ops/hart-ops/data/a.csv"], ROWS),
        )

    def test_an_empty_list_a_blank_and_an_odd_path_are_full(self) -> None:
        self.assertEqual(frozenset({"full"}), pk.classify([], ROWS))
        self.assertEqual(frozenset({"full"}), pk.classify(["", "  "], ROWS))
        for odd in ('"www/caf\\303\\251.html"', "www/../tools/a.py", "www//a.html", "/www/a.html", "."):
            with self.subTest(path=odd):
                self.assertEqual("full", pk.kind_of(odd, ROWS))

    def test_a_path_is_never_trimmed(self) -> None:
        self.assertEqual(frozenset({"website", "full"}), pk.classify(["www/a.html", "   "], ROWS))
        for padded in (" www/a.html", "www/a.html ", "www/a.html\t", "   "):
            with self.subTest(path=padded):
                self.assertEqual("full", pk.kind_of(padded, ROWS))
        self.assertEqual(
            frozenset({"website", "full"}),
            pk.classify(["www/a.html", " www/a.html"], ROWS),
            "not read as the same path",
        )
        self.assertEqual(frozenset({"website"}), pk.classify(["www/a.html", ""], ROWS))

    def test_a_dot_slash_prefix_is_the_same_path(self) -> None:
        self.assertEqual("website", pk.kind_of("./www/a.html", ROWS))

    def test_a_bad_table_is_refused(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            for text in ("pattern,kind\nwww/*,websit\n", "pattern,kind\n,full\n", "pattern,kind\n"):
                bad = Path(tmp) / "k.csv"
                bad.write_text(text, encoding="utf-8")
                with self.subTest(text=text), self.assertRaises(pk.KindError):
                    pk.load(bad)


class Cli(unittest.TestCase):
    def run_main(self, text: str, *args: str) -> tuple[int, str]:
        out = io.StringIO()
        with mock.patch.object(sys, "stdin", io.StringIO(text)), redirect_stdout(out), redirect_stderr(io.StringIO()):
            return pk.main(list(args)), out.getvalue()

    def test_it_prints_the_kinds_one_per_line(self) -> None:
        self.assertEqual((0, "docs\nwebsite\n"), self.run_main("wiki/a.md\nwww/a.html\n"))
        self.assertEqual((0, "docs\nwebsite\n"), self.run_main("wiki/a.md\0www/a.html\0", "-z"))
        self.assertEqual((0, "full\n"), self.run_main(""))

    def test_a_bad_call_is_exit_2(self) -> None:
        self.assertEqual(2, self.run_main("", "--bad")[0])


if __name__ == "__main__":
    unittest.main()
