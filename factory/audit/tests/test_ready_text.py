from __future__ import annotations

import json
import os
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path
from unittest import mock

sys.path[:0] = [
    str(p / "tools/hartlib/src") for p in Path(__file__).resolve().parents if (p / "tools/hartlib/src").is_dir()
][:1] or sys.exit(f"no tools/hartlib/src above {__file__}")
import hartlib.root  # noqa: E402

hartlib.root.use("factory/agent")
import ready_text as RT  # noqa: E402

LINES = RT.Attribution(("Co-Authored-By: X <x@example.com>",), ("made by a tool",))


class ReadyTextTest(unittest.TestCase):
    def test_trailers_with_an_attribution_key_are_dropped(self) -> None:
        msg = "title\n\nbody\nco-authored-by: Y <y@example.com>\nRefs: 12"
        self.assertEqual(RT.without_trailers(msg, LINES.commit), "title\n\nbody\nRefs: 12")

    def test_body_ends_with_marker_notes_and_attribution(self) -> None:
        req = RT.Request((), "m", body="Body\n")
        body = RT.pr_body(req, "light", LINES, draft=True)
        self.assertTrue(body.startswith("Body\n\n" + RT.FOOTER_MARKER + "\n"))
        self.assertIn(RT.LIGHT_NOTE, body)
        self.assertIn(RT.DRAFT_NOTE, body)
        self.assertTrue(body.endswith("made by a tool\n"))
        self.assertEqual(RT.kept_description(body, LINES), "Body")

    def test_a_body_that_opens_with_a_lane_line_gets_no_second_one(self) -> None:
        for lane in ("D", "SW", "P0", "G6b", "U-fix-forward"):
            body = f"Lane {lane} of wiki/projects/x.md\n\nBody"
            self.assertEqual(body, RT.with_lane_line(body, "Lane D of wiki/projects/x.md"), lane)
        for prose in ("Lane-based work", "Lane briefs changed", "Lane changes"):
            self.assertTrue(RT.with_lane_line(prose, "Lane D of x").startswith("Lane D of x\n\n"), prose)

    def test_no_body_or_title_is_refused(self) -> None:
        with self.assertRaises(RT.ReadyError):
            RT.pr_text(RT.Request((), "", title="t"), "full", LINES)
        with self.assertRaises(RT.ReadyError):
            RT.pr_text(RT.Request((), "", body="b"), "full", LINES)

    def test_the_session_comes_from_the_environment(self) -> None:
        lines = RT.Attribution(("x session_old",), ("y session_old",))
        got = RT.with_session(lines, Path("f.json"), "session_new")
        self.assertEqual((got.commit, got.pr), (("x session_new",), ("y session_new",)))
        self.assertIn("check it is this session's", RT.with_session(lines, Path("f.json"), "").source)

    def test_a_callers_file_is_kept_and_no_session_adds_nothing(self) -> None:
        # why: D1214-9ab2: these two paths used to copy the file and swap session_<id>
        import ready as R

        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / "mine.json"
            path.write_text(
                json.dumps(
                    {
                        "commit": ["Co-Authored-By: Grok (Cursor)"],
                        "pr": ["Written by Grok in Cursor session_OLD1"],
                    }
                ),
                encoding="utf-8",
            )
            with mock.patch.dict(os.environ, {R.ATTRIBUTION_ENV: str(path), R.SESSION_ENV: "session_NEW2"}):
                got = R.read_attribution(Path(tmp))
            self.assertEqual(got.commit, ("Co-Authored-By: Grok (Cursor)",))
            self.assertIn("session_OLD1", got.pr[0])
            self.assertNotIn("session_NEW2", "\n".join(got.commit + got.pr))
            self.assertIn(f"{R.ATTRIBUTION_ENV}, no session swap", got.source)
            with mock.patch.dict(os.environ, {R.ATTRIBUTION_ENV: "", R.SESSION_ENV: ""}):
                none = R.read_attribution(Path(tmp))
            self.assertEqual((none.commit, none.pr), ((), ()))
            self.assertIn("attribution: none", none.source)

    def test_body_file_is_a_text_file_in_the_temp_folder(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            good = Path(tmp) / "body.md"
            good.write_text("hello", encoding="utf-8")
            self.assertEqual(RT.read_body_file(Path(tmp), str(good)), "hello")
            with self.assertRaises(RT.ReadyError):
                RT.read_body_file(Path(tmp), str(Path(tmp) / "body.json"))


class UnpushedUpdateTest(unittest.TestCase):
    KEPT = "First.\n\n## Update 01:00 (aaaaaaaaaaaa)\n\nSecond."

    def test_a_retry_of_the_same_head_replaces_its_section(self) -> None:
        self.assertEqual("First.", RT.drop_unpushed(self.KEPT, "aaaaaaaaaaaa" + "0" * 28, lambda sha: True))

    def test_a_section_whose_head_never_reached_the_pr_is_dropped(self) -> None:
        self.assertEqual("First.", RT.drop_unpushed(self.KEPT, "c" * 40, lambda sha: False))

    def test_a_pushed_section_stays_and_one_with_no_head_stays(self) -> None:
        self.assertEqual(self.KEPT, RT.drop_unpushed(self.KEPT, "c" * 40, lambda sha: sha == "aaaaaaaaaaaa"))
        old = "Old.\n\n## Update 01:00\n\nx"
        self.assertEqual(old, RT.drop_unpushed(old, "c", lambda sha: False))


class OnBranchTest(unittest.TestCase):
    def git(self, cwd: Path, *args: str) -> str:
        ident = ("-c", "user.email=t@t", "-c", "user.name=t")
        return subprocess.run(["git", *ident, *args], cwd=cwd, check=True, capture_output=True, text=True).stdout

    def test_a_head_behind_the_pushed_tip_counts_as_pushed_and_a_later_or_unknown_one_does_not(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            origin, work = Path(tmp) / "origin.git", Path(tmp) / "work"
            self.git(Path(tmp), "init", "-q", "--bare", str(origin))
            self.git(Path(tmp), "clone", "-q", str(origin), str(work))
            self.git(work, "commit", "-q", "--allow-empty", "-m", "a")
            first = self.git(work, "rev-parse", "HEAD").strip()
            self.git(work, "commit", "-q", "--allow-empty", "-m", "a2")
            self.git(work, "push", "-q", "origin", "HEAD:refs/heads/topic")
            self.git(work, "commit", "-q", "--allow-empty", "-m", "local")
            local = self.git(work, "rev-parse", "HEAD").strip()
            self.assertTrue(RT.on_branch(work, "topic", first[:12]))
            self.assertFalse(RT.on_branch(work, "topic", local[:12]))
            self.assertFalse(RT.on_branch(work, "topic", "abcdefabcdef"))


if __name__ == "__main__":
    unittest.main()
