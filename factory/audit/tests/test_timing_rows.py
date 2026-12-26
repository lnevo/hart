from __future__ import annotations

import os
import sys
import tempfile
import unittest
from pathlib import Path
from unittest import mock

sys.path[:0] = [
    str(p / "tools/hartlib/src") for p in Path(__file__).resolve().parents if (p / "tools/hartlib/src").is_dir()
][:1] or sys.exit(f"no tools/hartlib/src above {__file__}")
import hartlib.root  # noqa: E402

hartlib.root.use("factory/pipeline")
import timing_rows as R  # noqa: E402


class ReadyPath(unittest.TestCase):
    def setUp(self) -> None:
        R.KIND.clear()
        self.addCleanup(R.KIND.clear)

    def test_the_path_is_the_word_before_the_colon_of_changed_kinds_line_and_is_asked_once(self) -> None:
        done = mock.Mock(returncode=0, stdout="docs: 1 changed path, all Markdown docs\n")
        with mock.patch.object(R.subprocess, "run", return_value=done) as run:
            self.assertEqual((R.ready_path(), R.ready_path()), ("docs", "docs"))
        run.assert_called_once()

    def test_an_unreadable_or_unknown_answer_is_no_path(self) -> None:
        with mock.patch.object(R.subprocess, "run", return_value=mock.Mock(returncode=1, stdout="full: x")):
            self.assertEqual(R.ready_path(), "")
        R.KIND.clear()
        with mock.patch.object(R.subprocess, "run", side_effect=OSError("no python")):
            self.assertEqual(R.ready_path(), "")
        R.KIND.clear()
        with mock.patch.object(R.subprocess, "run", return_value=mock.Mock(returncode=0, stdout="other: x")):
            self.assertEqual(R.ready_path(), "")


class Host(unittest.TestCase):
    def test_cloud_then_windows_then_mac_else_none(self) -> None:
        mac = {"platform": "darwin", "release": ""}
        self.assertEqual(R.host({}, **mac), "mac")
        self.assertEqual(R.host({"CLAUDE_CODE_REMOTE": "true"}, platform="linux", release=""), "cloud")
        self.assertEqual(R.host({"CLAUDE_CODE_REMOTE": "false"}, **mac), "mac")
        self.assertEqual(R.host({}, platform="linux", release="5.15.167.4-microsoft-standard-WSL2"), "windows")
        self.assertEqual(R.host({"WSL_DISTRO_NAME": "Ubuntu-24.04"}, platform="linux", release=""), "windows")
        self.assertEqual(R.host({}, platform="win32", release=""), "windows")
        self.assertEqual(R.host({}, platform="linux", release="6.8.0-generic"), "")  # why: unknown is never guessed

    def test_the_pin_names_it_and_any_other_value_is_none(self) -> None:
        self.assertEqual(
            R.host({"HART_TIMINGS_HOST": " windows ", "CLAUDE_CODE_REMOTE": "true"}, platform="darwin"), "windows"
        )
        self.assertEqual(R.host({"HART_TIMINGS_HOST": ""}, platform="darwin", release=""), "")
        self.assertEqual(R.host({"HART_TIMINGS_HOST": "linux"}, platform="darwin", release=""), "")

    def test_every_row_ends_its_detail_with_the_host(self) -> None:
        with (
            tempfile.TemporaryDirectory() as tmp,
            # why: no caller's HART_* value (HART_TESTS_RAN_FILE would be deleted) and no note left by another test
            mock.patch.dict(os.environ, {"HART_TIMINGS_HOST": "cloud"}, clear=True),
            mock.patch.dict(R.PENDING, clear=True),
        ):
            log = Path(tmp) / "t.tsv"
            R.record("review", "start", 0, "ok", log)
            with mock.patch.object(R, "ready_path", return_value="full"):
                R.record("ready", "pr", 3, "ok", log)
            rows = [r.split("\t") for r in log.read_text(encoding="utf-8").splitlines()]
        self.assertEqual([(r[7], r[10]) for r in rows], [("", "host=cloud"), ("", "host=cloud path=full")])


if __name__ == "__main__":
    unittest.main()
