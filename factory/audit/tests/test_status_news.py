import json
import sys
import tempfile
import unittest
from datetime import UTC, datetime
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
NOW = datetime(2026, 12, 14, 12, 0, tzinfo=UTC)


def answer(did: str, at: str, question: str, option: str, note: str = "") -> dict[str, str]:
    return {"at": at, "id": did, "project": "p", "lane": "", "session": "", "branch": "", "question": question,
            "pick": "A", "option": option, "note": note}  # fmt: skip


def no_name(text: str) -> bool:
    return False


class NewsTest(unittest.TestCase):
    def feed(self, recs: list[dict[str, str]]) -> dict:
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / "answers.jsonl"
            path.write_text("".join(json.dumps(r) + "\n" for r in recs), encoding="utf-8")
            return news.build(LESSONS, path, check=lambda text: "secretname" in text)

    def test_only_the_log_section_is_read(self):
        self.assertEqual([i["project"] for i in self.feed([])["items"]], ["repo-trim"])

    def test_private_text_is_left_out_and_a_lan_address_shows(self):
        recs = [
            answer("D1", "2026-12-14T10:00:00-05:00", "Ask secretname?", "yes"),
            answer(
                "D2", "2026-12-14T11:00:00-05:00", "Where?", "the session host is " + ".".join(["10", "0", "0", "5"])
            ),
            answer("D3", "2026-12-14T12:00:00-05:00", "Plan?", "go", "session at 19:30"),
            answer("D4", "2026-12-14T13:00:00-05:00", "Plan?", "go", "mail a@b.org"),
        ]
        self.assertEqual([i.get("title") for i in self.feed(recs)["items"] if i["kind"] == "decision"], ["Where?"])

    def test_session_time_or_date_is_private_in_either_order(self):
        for text in (
            "session at 19:30",
            "19:30 session",
            "2026-12-20 operating session",
            "next session Saturday 7pm",
            "sessions run Dec 20",
            "the 12/20 session",
        ):
            self.assertFalse(news.clean(text, check=no_name), text)
        self.assertTrue(news.clean("a session ended and its worktree was swept", check=no_name))

    def test_day_first_session_dates_are_private_in_either_order(self):
        for when in ("20 December", "20th Dec", "1st of Jan", "22nd Feb.", "3rd-Mar", "20.12", "20-12", "20 dec"):
            for text in (f"operating session on {when}", f"{when} operating session"):
                self.assertFalse(news.clean(text, check=no_name), text)
        self.assertTrue(news.clean("a session ran 20 checks", check=no_name))


def gh_record(body: str, at: str = "2026-12-14T10:00:00Z", url: str = "") -> dict:
    url = url or "https://github.com/lnevo/hart/pull/7#issuecomment-1"
    return {"body": body, "html_url": url, "created_at": at, "user": "someone", "pr": True}


class TaggedTest(unittest.TestCase):
    def test_tagged_items_are_agent_written_filtered_and_trimmed(self):
        lines = news.tag_lines(
            gh_record("Brief: ok\nBrief: see /Users/x\nDecision: ask secretname\nBrief: " + "w " * 300)
        )
        lines += news.tag_lines(gh_record("Brief: too old", at="2026-12-01T10:00:00Z"))
        lines += news.tag_lines(gh_record("Brief: elsewhere", url="https://example.com/x"))
        items = news.from_tags(lines, NOW, lambda text: "secretname" in text)
        self.assertEqual(len(items), 3)
        self.assertTrue(all(i["agent_written"] for i in items))
        self.assertIn("ok", [i["title"] for i in items])
        self.assertTrue(any(i["title"].endswith(" ...") and len(i["title"]) <= news.TAG_CHARS + 4 for i in items))
        self.assertEqual([i["url"] for i in items if i["title"] == "elsewhere"], [""])


if __name__ == "__main__":
    unittest.main()
