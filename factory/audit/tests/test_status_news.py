import json
import sys
import tempfile
import unittest
from pathlib import Path

sys.path[:0] = [
    str(p / "tools/hartlib/src") for p in Path(__file__).resolve().parents if (p / "tools/hartlib/src").is_dir()
][:1] or sys.exit(f"no tools/hartlib/src above {__file__}")
import hartlib.root  # noqa: E402

hartlib.root.use("factory/status", "factory/agent")
import news  # noqa: E402

LESSONS = (
    "# Lessons\n\n- 2026-01-01, not in the log: skipped\n\n## Log\n\n"
    "- 2026-12-13, repo-trim: the review left nits.\n"
    "- 2026-12-12, site: see /Users/someone/x for the file.\n"
    "- not a dated line\n\n## Reviews\n\n- 2026-12-01, late: skipped\n"
)


def answer(did: str, at: str, question: str, option: str, note: str = "") -> dict[str, str]:
    return {"at": at, "id": did, "project": "p", "lane": "", "session": "", "branch": "", "question": question,
            "pick": "A", "option": option, "note": note}  # fmt: skip


class NewsTest(unittest.TestCase):
    def feed(self, recs: list[dict[str, str]]) -> dict:
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / "answers.jsonl"
            path.write_text("".join(json.dumps(r) + "\n" for r in recs), encoding="utf-8")
            return news.build(LESSONS, path, check=lambda text: "secretname" in text)

    def test_decisions_and_lessons_come_newest_first(self):
        out = self.feed([answer("D1", "2026-12-14T10:00:00-05:00", "Which way?", "this way", "because")])
        self.assertEqual([i["kind"] for i in out["items"]], ["decision", "lesson"])
        self.assertEqual(
            out["items"][0] | {"at": ""},
            {"kind": "decision", "date": "2026-12-14", "at": "", "project": "p", "title": "Which way?",
             "decided": "this way", "why": "because"},
        )  # fmt: skip
        self.assertEqual(out["items"][1]["date"], "2026-12-13")

    def test_only_the_log_section_is_read(self):
        self.assertEqual([i["project"] for i in self.feed([])["items"]], ["repo-trim"])

    def test_private_text_is_left_out(self):
        recs = [
            answer("D1", "2026-12-14T10:00:00-05:00", "Ask secretname?", "yes"),
            answer("D2", "2026-12-14T11:00:00-05:00", "Where?", "a host at " + ".".join(["10", "0", "0", "5"])),
            answer("D3", "2026-12-14T12:00:00-05:00", "Plan?", "go", "session at 19:30"),
            answer("D4", "2026-12-14T13:00:00-05:00", "Plan?", "go", "mail a@b.org"),
        ]
        self.assertEqual([i["kind"] for i in self.feed(recs)["items"]], ["lesson"])

    def test_long_lesson_is_cut_at_a_word(self):
        self.assertTrue(news.trim("word " * 200).endswith(" ..."))
        self.assertEqual(news.trim("short"), "short")


if __name__ == "__main__":
    unittest.main()
