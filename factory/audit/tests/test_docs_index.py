"""factory/repo/build_docs_index.py: the summary rule and --check / --strict."""

from __future__ import annotations

import contextlib
import importlib.util
import io
import sys
import tempfile
import unittest
from pathlib import Path
from unittest import mock

sys.path[:0] = [
    str(p / "tools/hartlib/src") for p in Path(__file__).resolve().parents if (p / "tools/hartlib/src").is_dir()
][:1] or sys.exit(f"no tools/hartlib/src above {__file__}")
import hartlib.root  # noqa: E402

ROOT = hartlib.root.REPO_ROOT
SPEC = importlib.util.spec_from_file_location("build_docs_index", ROOT / "factory/repo/build_docs_index.py")
INDEX = importlib.util.module_from_spec(SPEC)
SPEC.loader.exec_module(INDEX)


class Summary(unittest.TestCase):
    """summarize(): the first plain prose line after the first '# ' heading, or a summary: line."""

    def test_plain_line_after_heading(self) -> None:
        self.assertEqual(INDEX.summarize("# T\n\nHello there.\nMore"), "Hello there")

    def test_each_skipped_prefix(self) -> None:
        for skipped in (
            "| a | b |",
            "- item",
            "* item",
            "> quote",
            "`code`",
            "<div>",
            "## sub",
            "![img](x.png)",
            "1. step",
            "12. step",
        ):
            self.assertEqual(INDEX.summarize(f"# T\n{skipped}\n\nReal text."), "Real text", skipped)

    def test_digit_without_dot_is_prose(self) -> None:
        self.assertEqual(INDEX.summarize("# T\n2026 was the year."), "2026 was the year")

    def test_cut_at_first_sentence_end(self) -> None:
        self.assertEqual(INDEX.summarize("# T\nOne. Two. Three."), "One")

    def test_line_without_sentence_end_is_whole_line(self) -> None:
        self.assertEqual(INDEX.summarize("# T\nNo full stop here"), "No full stop here")

    def test_long_summary_is_capped(self) -> None:
        out = INDEX.summarize("# T\n" + "word " * 100)
        self.assertLessEqual(len(out), INDEX.MAX_SUMMARY)
        self.assertTrue(out.endswith("..."))

    def test_summary_line_wins(self) -> None:
        self.assertEqual(
            INDEX.summarize("# T\nProse line.\nsummary: Chosen. Both sentences."), "Chosen. Both sentences."
        )

    def test_summary_line_works_without_heading(self) -> None:
        self.assertEqual(INDEX.summarize("summary: Only this"), "Only this")

    def test_summary_line_after_ten_lines_is_ignored(self) -> None:
        self.assertEqual(INDEX.summarize("\n".join(["x"] * 10 + ["summary: late"])), "")

    def test_no_heading_no_summary(self) -> None:
        self.assertEqual(INDEX.summarize("Plain text without a heading."), "")

    def test_text_before_heading_is_ignored(self) -> None:
        self.assertEqual(INDEX.summarize("Before.\n# T\nAfter."), "After")

    def test_heading_only(self) -> None:
        self.assertEqual(INDEX.summarize("# T\n\n- only a list"), "")

    def test_wrapped_paragraph_is_joined(self) -> None:
        text = "# T\nThe scripts are rebuilt to read today's sources and\nto write their pages. Second sentence."
        self.assertEqual(
            INDEX.summarize(text), "The scripts are rebuilt to read today's sources and to write their pages"
        )

    def test_paragraph_stops_at_blank_line(self) -> None:
        self.assertEqual(INDEX.summarize("# T\nFirst line\n\nSecond paragraph."), "First line")

    def test_continuation_of_a_skipped_block_is_skipped(self) -> None:
        for block in (
            "- item\n  of the sticker",
            "| a |\ncontinued row",
            "> quote\nstill quote",
            "1. step\n   more step",
        ):
            self.assertEqual(INDEX.summarize(f"# T\n{block}\n\nReal text."), "Real text", block)

    def test_block_skipped_through_blank_lines_between_items(self) -> None:
        self.assertEqual(INDEX.summarize("# T\n- a\n\n- b\n\nReal text."), "Real text")

    def test_code_fence_is_skipped(self) -> None:
        self.assertEqual(INDEX.summarize("# T\n```\ncode line\n\nmore code\n```\nAfter code."), "After code")

    def test_html_comment_is_skipped(self) -> None:
        self.assertEqual(INDEX.summarize("# T\n<!--\nhidden words\n-->\nShown."), "Shown")
        self.assertEqual(INDEX.summarize("# T\n<!-- one line -->\nShown."), "Shown")

    def test_links_keep_only_their_text(self) -> None:
        self.assertEqual(
            INDEX.summarize("# T\nSee [the guide](../../archive/x.md) and ![p](a.png) now."), "See the guide and p now"
        )
        self.assertEqual(INDEX.summarize("summary: Read [it](../a.md)"), "Read it")

    def test_bold_start_is_prose_but_star_bullet_is_not(self) -> None:
        self.assertEqual(INDEX.summarize("# T\n**Bold** start of prose."), "**Bold** start of prose")
        self.assertEqual(INDEX.summarize("# T\n* bullet\n\nProse."), "Prose")
        self.assertEqual(INDEX.summarize("# T\n-dash start of prose."), "-dash start of prose")

    def test_sentence_end_needs_capital_and_not_abbreviation(self) -> None:
        self.assertEqual(
            INDEX.summarize("# T\nUse e.g. the tool, i.e. this one. Then more."), "Use e.g. the tool, i.e. this one"
        )
        self.assertEqual(INDEX.summarize("# T\nVersion v1.0 shipped. Next."), "Version v1.0 shipped")
        self.assertEqual(INDEX.summarize("# T\nIs it done? Yes."), "Is it done?")
        self.assertEqual(INDEX.summarize("# T\nA lower. case follows."), "A lower. case follows")


class Tree(unittest.TestCase):
    """A fake docs tree in a temporary ROOT, with `doc_files` patched to its files."""

    FILES = {
        "docs/AI.md": "# AI\nTop level doc.\n",
        "docs/ops/README.md": "# Ops\nThe ops folder.\n",
        "docs/ops/A B.md": "# A\nSpaced name.\n",
        "docs/ops/sheet.docx": "x",
        "docs/ops/pic.jpg": "x",
        "docs/ops/site.css": "x",
        "docs/ops/old.PNG": "x",
        "docs/wiring/bare.md": "# Bare\n- list only\n",
        "docs/wiring/x.csv": "a,b",
    }

    def setUp(self) -> None:
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.root = Path(self.tmp.name)
        for name, body in self.FILES.items():
            (self.root / name).parent.mkdir(parents=True, exist_ok=True)
            (self.root / name).write_text(body)
        for patch in (
            mock.patch.object(INDEX, "ROOT", self.root),
            mock.patch.object(INDEX, "doc_files", return_value=sorted(self.FILES)),
        ):
            patch.start()
            self.addCleanup(patch.stop)

    def run_main(self, argv):
        out, err = io.StringIO(), io.StringIO()
        with contextlib.redirect_stdout(out), contextlib.redirect_stderr(err):
            status = INDEX.main(argv)
        return status, out.getvalue(), err.getvalue()

    def test_check_warns_about_missing_summary_but_passes(self) -> None:
        status, out, err = self.run_main(["--check"])
        self.assertEqual(status, 0)
        self.assertIn("WARNING: 1 Markdown documents have no summary", err)
        self.assertIn("docs/wiring/bare.md", err)
        self.assertEqual("docs/ checked: 9 files (1 Markdown documents without a summary)\n", out)

    def test_strict_fails_on_missing_summary(self) -> None:
        status, out, err = self.run_main(["--check", "--strict"])
        self.assertEqual(status, 1)
        self.assertIn("ERROR: 1 Markdown documents have no summary", err)
        self.assertIn("docs/wiring/bare.md", err)

    def test_strict_passes_when_all_have_summaries(self) -> None:
        (self.root / "docs/wiring/bare.md").write_text("# Bare\nNow it has one.\n")
        self.assertEqual(self.run_main(["--check", "--strict"])[0], 0)

    def test_check_needs_no_index_file(self) -> None:
        status, out, _ = self.run_main(["--check"])
        self.assertEqual(status, 0)
        self.assertEqual("docs/ checked: 9 files (1 Markdown documents without a summary)\n", out)

    def test_check_writes_nothing(self) -> None:
        self.run_main(["--check"])
        self.assertFalse((self.root / "docs/INDEX.md").exists())


class Arguments(unittest.TestCase):
    """--help and any bad argument stop before git is read, and write no index."""

    def run_main(self, argv):
        with tempfile.TemporaryDirectory() as tmp:
            (Path(tmp) / "docs").mkdir()
            out, err = io.StringIO(), io.StringIO()
            with (
                mock.patch.object(INDEX, "ROOT", Path(tmp)),
                mock.patch.object(INDEX, "doc_files") as tracked,
                contextlib.redirect_stdout(out),
                contextlib.redirect_stderr(err),
            ):
                status = INDEX.main(argv)
            tracked.assert_not_called()
            self.assertEqual(list((Path(tmp) / "docs").iterdir()), [])
        return status, out.getvalue(), err.getvalue()

    def test_unknown_argument_is_refused(self) -> None:
        cases = (
            (["--chek"], "--chek"),
            (["--check", "docs"], "docs"),
            (["docs"], "docs"),
            (["--check", "--strict", "x"], "x"),
        )
        for argv, bad in cases:
            status, out, err = self.run_main(argv)
            self.assertEqual(status, 2, argv)
            self.assertIn(repr(bad), err)
            self.assertEqual(out, "")

    def test_strict_alone_or_no_argument_is_refused(self) -> None:
        for argv in (["--strict"], []):
            status, _, err = self.run_main(argv)
            self.assertEqual(status, 2)
            self.assertIn("not a valid combination", err)

    def test_help_prints_the_usage(self) -> None:
        for argv in (["--help"], ["-h"], ["--check", "--help"], ["-h", "docs"]):
            status, out, err = self.run_main(argv)
            self.assertEqual(status, 0, argv)
            self.assertIn("build_docs_index.py", out)
            self.assertEqual(err, "")

    def test_help_without_a_docstring(self) -> None:
        """python -OO strips the docstring; --help still prints the usage line, not 'None'."""
        with mock.patch.object(INDEX, "__doc__", None):
            status, out, err = self.run_main(["--help"])
        self.assertEqual((status, out, err), (0, INDEX.USAGE + "\n", ""))


class DocFiles(unittest.TestCase):
    """doc_files(): tracked and new files under docs/, without ignored or deleted ones, so a local run matches CI's."""

    def test_new_untracked_doc_is_listed_and_deleted_or_ignored_are_not(self) -> None:
        import os
        import subprocess

        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            env = {k: v for k, v in os.environ.items() if not k.startswith("GIT_")}  # a hook's GIT_DIR must not leak in
            git = [
                "git",
                "-c",
                "user.email=t@t",
                "-c",
                "user.name=t",
                "-c",
                "commit.gpgsign=false",
                "-c",
                "core.hooksPath=/dev/null",
            ]

            def run(*args: str) -> None:
                subprocess.run([*git, *args], cwd=root, check=True, env=env)

            run("init", "-q")
            (root / "docs").mkdir()
            for name in ("kept.md", "gone.md"):
                (root / "docs" / name).write_text("# T\n\nText.\n")
            run("add", "docs")
            run("commit", "-q", "-m", "x")
            (root / "docs" / "gone.md").unlink()
            (root / "docs" / "new.md").write_text("# T\n\nText.\n")
            (root / ".gitignore").write_text("docs/ignored.md\n")
            (root / "docs" / "ignored.md").write_text("# T\n")
            with mock.patch.object(INDEX, "ROOT", root), mock.patch.dict(os.environ, env, clear=True):
                self.assertEqual(INDEX.doc_files(), ["docs/kept.md", "docs/new.md"])


if __name__ == "__main__":
    unittest.main()
