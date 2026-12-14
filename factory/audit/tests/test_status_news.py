import json
import subprocess
import sys
import tempfile
import unittest
from datetime import UTC, datetime, timedelta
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

    def test_a_lesson_dated_line_about_sessions_is_kept(self):
        lessons = "## Log\n\n- 2026-12-13, desk: a session left its worktree.\n"
        self.assertEqual([i["project"] for i in news.build(lessons, Path("/nonexistent"), no_name)["items"]], ["desk"])


def no_name(text: str) -> bool:
    return False


NOW = datetime(2026, 12, 14, 12, 0, tzinfo=UTC)


def gh_record(body: str, at: str = "2026-12-14T10:00:00Z", pr: bool = True, url: str = "") -> dict:
    url = url or "https://github.com/lnevo/hart/pull/7#issuecomment-1"
    return {"body": body, "html_url": url, "created_at": at, "user": "someone", "pr": pr}


def gh_output(*recs: dict) -> str:
    return "\n".join(json.dumps(r) for r in recs) + "\n"


class TaggedTest(unittest.TestCase):
    def test_brief_and_decision_lines_are_parsed_with_their_source(self):
        rec = gh_record("Brief: three lanes running\nsome text\n  Decision: keep the cache  \nnot Brief: here\n")
        lines = news.tag_lines(rec)
        self.assertEqual([(t["kind"], t["text"]) for t in lines], [("brief", "three lanes running"),
                                                                    ("decision-note", "keep the cache")])  # fmt: skip
        self.assertEqual(lines[0]["url"], rec["html_url"])
        self.assertEqual(lines[0]["author"], "someone")

    def test_lowercase_or_empty_tags_are_not_lines(self):
        self.assertEqual(news.tag_lines(gh_record("brief: lower\nBrief:   \n")), [])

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

    def test_fetch_reads_bodies_and_comments_and_counts_opened_prs(self):
        calls = []

        def run(args):
            calls.append(args)
            if "issues/comments" in args[2]:
                return gh_output(gh_record("Decision: from a comment", pr=False))
            return gh_output(gh_record("Brief: from a body"), gh_record("no tag", pr=False))

        out = news.fetch(NOW, run)
        self.assertEqual(sorted(t["text"] for t in out["lines"]), ["from a body", "from a comment"])
        self.assertEqual(out["opened"], ["2026-12-14T10:00:00Z"])
        self.assertIn("since=2026-12-07T12:00:00Z", calls[0][2])

    def test_a_failed_gh_call_keeps_the_cache_and_warns(self):
        with tempfile.TemporaryDirectory() as tmp:
            cache = Path(tmp) / "tags.json"
            first, warn = news.fetch_tags(NOW, cache, lambda args: gh_output(gh_record("Brief: kept")))
            self.assertEqual(warn, [])

            def fail(args):
                raise subprocess.CalledProcessError(1, args)

            later = NOW + timedelta(hours=1)
            again, warn = news.fetch_tags(later, cache, fail)
            self.assertEqual(again, first)
            self.assertEqual(len(warn), 1)
            self.assertIn("kept the copy", warn[0])
            bad, warn = news.fetch_tags(later, cache, lambda args: "not json")
            self.assertEqual(bad, first)
            self.assertEqual(len(warn), 1)

    def test_a_fresh_cache_is_not_fetched_again(self):
        with tempfile.TemporaryDirectory() as tmp:
            cache = Path(tmp) / "tags.json"
            news.fetch_tags(NOW, cache, lambda args: gh_output())

            def fail(args):
                raise AssertionError("fetched again")

            self.assertEqual(news.fetch_tags(NOW + timedelta(minutes=1), cache, fail)[1], [])


class FactsTest(unittest.TestCase):
    def test_counts_over_a_day_and_a_week(self):
        hour_ago, three_days, old = "2026-12-14T11:00:00Z", "2026-12-11T12:00:00Z", "2026-11-01T12:00:00Z"
        work = {
            "merged": [{"at": hour_ago}, {"at": three_days}, {"at": old}],
            "projects": [{"lanes": [
                {"started": hour_ago, "status": "running", "updated": hour_ago},
                {"started": three_days, "status": "blocked", "updated": hour_ago},
                {"started": old, "status": "done", "blocker": "", "updated": old},
            ]}],
        }  # fmt: skip
        rows = {r["what"]: (r["day"], r["week"]) for r in news.facts(work, None, [hour_ago], [three_days, old], NOW)}
        self.assertEqual(
            rows,
            {"PRs merged": (1, 2), "PRs opened": (None, None), "Decisions asked": (1, 1),
             "Decisions answered": (0, 1), "Lanes started": (1, 2), "Lanes blocked": (1, 1)},
        )  # fmt: skip

    def test_decision_stamps_read_the_event_log_and_the_record(self):
        with tempfile.TemporaryDirectory() as tmp:
            folder = Path(tmp)
            ask = {"at": "2026-12-14T06:00:00-05:00", "kind": "ask", "id": "D1", "options": ["a", "b"]}
            (folder / "2026-12-14.jsonl").write_text(json.dumps(ask) + "\n", encoding="utf-8")
            path = folder / "answers.jsonl"
            path.write_text(json.dumps(answer("D1", "2026-12-14T07:00:00-05:00", "Q?", "a")) + "\n", encoding="utf-8")
            asked, answered = news.decision_stamps(NOW, path, folder)
        self.assertEqual((asked, answered), (["2026-12-14T06:00:00-05:00"], ["2026-12-14T07:00:00-05:00"]))

    def test_build_carries_the_stamp_tagged_lines_and_facts(self):
        tags = {"fetched": "2026-12-14T11:55:00Z", "lines": news.tag_lines(gh_record("Brief: hello")), "opened": []}
        out = news.build("", Path("/nonexistent"), no_name, src=news.Sources(tags=tags, now=NOW))
        self.assertEqual(out["built"], NOW.isoformat(timespec="seconds"))
        self.assertEqual(out["tags_fetched"], "2026-12-14T11:55:00Z")
        self.assertEqual([i["title"] for i in out["tagged"]], ["hello"])
        self.assertEqual(out["facts"][1], {"what": "PRs opened", "day": 0, "week": 0})


if __name__ == "__main__":
    unittest.main()
