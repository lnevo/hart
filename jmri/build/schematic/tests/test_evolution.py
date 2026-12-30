"""evolution: where the schematic's pictures are kept, and how its failures are reported (no rendering)."""

import contextlib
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

hartlib.root.use("jmri/build/schematic")

import evolution  # noqa: E402


class DefaultFolderTest(unittest.TestCase):
    def test_the_default_is_media_under_the_repo_root(self):
        with tempfile.TemporaryDirectory() as d:
            (Path(d) / "media").mkdir()
            with mock.patch.object(evolution, "REPO", Path(d)):
                self.assertEqual(Path(d) / "media/schematic-evolution", evolution.default_folder())

    def test_without_media_it_stops_and_makes_nothing(self):
        with tempfile.TemporaryDirectory() as d, mock.patch.object(evolution, "REPO", Path(d)):
            with self.assertRaises(evolution.EvolutionError) as stop:
                evolution.default_folder()
            self.assertIn("media", str(stop.exception))
            self.assertEqual([], list(Path(d).iterdir()))


class Failures(unittest.TestCase):
    """git, Chrome and the command line stop with a message, not a traceback or a silent fallback."""

    def test_a_git_failure_names_git_and_its_message(self):
        done = evolution.subprocess.CompletedProcess([], 128, "", "fatal: bad revision")
        with (
            mock.patch.object(evolution.subprocess, "run", return_value=done),
            self.assertRaisesRegex(evolution.EvolutionError, "git show x failed .exit 128.: fatal: bad revision"),
        ):
            evolution.git("show", "x")

    def test_a_missing_spike_ref_says_how_to_fetch_it(self):
        done = evolution.subprocess.CompletedProcess([], 128, "", "unknown revision")
        with (
            mock.patch.object(evolution.subprocess, "run", return_value=done),
            self.assertRaisesRegex(evolution.EvolutionError, "run git fetch origin") as caught,
        ):
            evolution.versions()
        self.assertIsInstance(caught.exception.__cause__, evolution.EvolutionError)

    def test_chrome_that_makes_no_image_stops(self):
        done = evolution.subprocess.CompletedProcess([], 1, "", "crashed")
        with (
            tempfile.TemporaryDirectory() as tmp,
            mock.patch.object(evolution, "CHROME", __file__),
            mock.patch.object(evolution.subprocess, "run", return_value=done) as run,
            self.assertRaisesRegex(evolution.EvolutionError, "Chrome made no image of a.svg .exit 1.: crashed"),
        ):
            evolution.render(Path(tmp) / "a.svg", Path(tmp) / "a.png")
        self.assertEqual(run.call_count, 1)  # no second try with sips

    def test_the_command_line(self):
        self.assertEqual(evolution.parse_args(["out"]).folder, Path("out"))
        for bad in (["--nope"], ["a", "b"]):
            with self.subTest(bad), contextlib.redirect_stderr(io.StringIO()), self.assertRaises(SystemExit) as e:
                evolution.parse_args(bad)
            self.assertEqual(e.exception.code, 2)

    def test_an_error_is_an_exit_1_with_its_message(self):
        err = io.StringIO()
        with (
            mock.patch.object(evolution, "main", side_effect=evolution.EvolutionError("git failed")),
            contextlib.redirect_stderr(err),
        ):
            self.assertEqual(evolution.run_cli(["out"]), 1)
        self.assertEqual(err.getvalue(), "evolution.py: git failed\n")


if __name__ == "__main__":
    unittest.main()
