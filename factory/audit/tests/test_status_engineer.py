# why: the cloud Engineer's Running today row, read from the Context line in PR #2780's state section
import sys
import unittest
from datetime import datetime, UTC
from pathlib import Path

sys.path[:0] = [
    str(p / "tools/hartlib/src") for p in Path(__file__).resolve().parents if (p / "tools/hartlib/src").is_dir()
][:1] or sys.exit(f"no tools/hartlib/src above {__file__}")
import hartlib.root  # noqa: E402

hartlib.root.use("factory/status", "factory/agent")
import engineer  # noqa: E402

NOW = datetime(2026, 12, 19, 17, 50, tzinfo=UTC)  # why: 12:50 EST


def body(line: str) -> str:
    return f"intro\n\n## Engineer state\n\nNext step: x.\n{line}\n\n## Other\nContext: 99% at 2026-12-19 12:49 EST\n"


class EngineerRow(unittest.TestCase):
    def test_fresh_line_gives_a_row(self):
        (r,) = engineer.rows(body("Context: 52% at 2026-12-19 12:40 EST"), NOW)
        self.assertEqual((r["name"], r["context"], r["model"], r["projects"]), ("Engineer", 52, "", []))
        self.assertEqual(datetime.fromisoformat(r["at"]), datetime(2026, 12, 19, 17, 40, tzinfo=UTC))

    def test_model_and_other_zones(self):
        (r,) = engineer.rows(body("- Context: 7% at 2026-12-19 17:45 UTC, model opus 4.7"), NOW)
        self.assertEqual((r["context"], r["model"]), (7, "opus 4.7"))
        (r,) = engineer.rows(body("Context: 7% at 2026-12-19T12:45-05:00"), NOW)
        self.assertEqual(r["context"], 7)

    def test_old_reading_is_stale(self):
        (r,) = engineer.rows(body("Context: 52% at 2026-12-19 10:40 EST"), NOW)
        self.assertIsNone(r["context"])
        self.assertTrue(r["at"])

    def test_newest_line_in_the_section_wins(self):
        (r,) = engineer.rows(body("Context: 40% at 2026-12-19 12:00 EST\nContext: 41% at 2026-12-19 12:30 EST"), NOW)
        self.assertEqual(r["context"], 41)

    def test_no_row_for_bad_input(self):
        for text in (
            None,
            "",
            "no section",
            body("Next step: y. Context about 52%."),
            body("Context: 152% at 2026-12-19 12:40 EST"),
            body("Context: 5% at 2026-12-19 12:40 PST"),
            body("Context: 5% at 2026-13-45 12:40 EST"),
            body("Context: 5% at 2026-12-19 12:40 +25:00"),
            body("Context: 5% at 2026-12-19 12:40 -24:00"),
            body("Context: 5% at 2026-12-19 12:40 +0099"),
        ):
            self.assertEqual(engineer.rows(text, NOW), [], text)

    def test_line_outside_the_section_is_ignored(self):
        self.assertEqual(engineer.rows("## Other\nContext: 5% at 2026-12-19 12:40 EST\n", NOW), [])

    def test_from_prs_picks_the_pr(self):
        prs = [{"number": 1, "body": "x"}, {"number": 2780, "body": body("Context: 52% at 2026-12-19 12:40 EST")}]
        self.assertEqual(len(engineer.from_prs(prs, NOW)), 1)
        self.assertEqual(engineer.from_prs(prs[:1], NOW), [])
        self.assertEqual(engineer.from_prs([{"number": 2780, "body": None}], NOW), [])


if __name__ == "__main__":
    unittest.main()
