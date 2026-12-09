from __future__ import annotations

import sys
import tempfile
import unittest
from pathlib import Path

sys.path[:0] = [
    str(p / "tools/hartlib/src") for p in Path(__file__).resolve().parents if (p / "tools/hartlib/src").is_dir()
][:1] or sys.exit(f"no tools/hartlib/src above {__file__}")
import hartlib.root  # noqa: E402

hartlib.root.use("tools/agent")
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
        self.assertEqual("First.", RT.without_unpushed_update(self.KEPT, "aaaaaaaaaaaa" + "0" * 28, "b" * 40))

    def test_a_section_whose_head_never_reached_the_pr_is_dropped(self) -> None:
        self.assertEqual("First.", RT.without_unpushed_update(self.KEPT, "c" * 40, "b" * 40))

    def test_a_pushed_section_or_an_unknown_pr_head_stays(self) -> None:
        self.assertEqual(self.KEPT, RT.without_unpushed_update(self.KEPT, "c" * 40, "aaaaaaaaaaaa" + "1" * 28))
        self.assertEqual(self.KEPT, RT.without_unpushed_update(self.KEPT, "c" * 40, ""))
        self.assertEqual(
            "Old.\n\n## Update 01:00\n\nx", RT.without_unpushed_update("Old.\n\n## Update 01:00\n\nx", "c", "")
        )


if __name__ == "__main__":
    unittest.main()
