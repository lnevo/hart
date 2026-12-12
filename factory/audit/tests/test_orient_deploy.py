"""orient_deploy.py, make orient's deploy, website and ingest lines (wiki/projects/repo-trim.md, seam 1)."""

from __future__ import annotations

import json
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

hartlib.root.use("factory/repo")
import orient_deploy as OD  # noqa: E402


class Ingest(unittest.TestCase):
    def test_one_pi_answer_gives_three_pi_lines(self) -> None:
        got = OD.ingest_lines((0, "ops roster\n", ""), (0, "absent\n", ""), "last dump x")
        self.assertEqual(got[0], "JMRI tables, Pi: nothing waiting (make tables-pull-pi)")
        self.assertEqual(
            got[1], "JMRI tables, Mac: nothing waiting (no ~/JMRI_UserFiles/tables.xml) (make tables-pull)"
        )
        self.assertTrue(got[2].startswith("Operations Pro, Pi: the Pi's session changed"))
        self.assertTrue(got[3].endswith("last dump x (make sts-pull)"))
        self.assertTrue(got[4].startswith("DecoderPro roster, Pi: DecoderPro changed the roster"))

    def test_the_base_note_reads_git_diff(self) -> None:
        self.assertIsNone(OD.ingest_base_note(lambda cmd, timeout: (0, "", "")))
        self.assertIn("merge it in", OD.ingest_base_note(lambda cmd, timeout: (1, "", "")) or "")

    def test_no_dump_folder_and_a_dated_dump(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            self.assertEqual(OD.last_sts_pull(Path(tmp)), "no dump pulled to this Mac yet")
            (Path(tmp) / "db").mkdir()
            (Path(tmp) / "db" / "sts_db3_20261201-093000.sql.gz").write_text("")
            with mock.patch.dict(os.environ, {"STS_PI_COPY": tmp}):
                self.assertEqual(OD.last_sts_pull(Path("/nowhere")), "last dump 2026-12-01 09:30")


class Website(unittest.TestCase):
    def test_the_deployed_commit_against_origin_main(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            record = {"deploy": {"commit": "abcdef1234", "finished": "t", "branch": "main", "worktree": "/w"}}
            (Path(tmp) / ".deploy-manifest.json").write_text(json.dumps(record), encoding="utf-8")
            answers = iter([(0, "2\n", ""), (1, "", "")])
            got = OD.site_deploy_lines(lambda cmd, timeout: next(answers), Path(tmp), lambda p: f"<{p}>")
        self.assertEqual(
            got,
            [
                "website: abcdef12 at t (main, </w>)",
                "  origin/main has 2 commit(s) under www/ that the site lacks",
                "  NOTE: the deployed commit is not on origin/main",
            ],
        )


if __name__ == "__main__":
    unittest.main()
