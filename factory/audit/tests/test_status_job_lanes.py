"""The portal's lanes from the job records and GitHub: factory/status/job_lanes.py (archive/history/wiki/projects/rerail.md, W3b)."""

from __future__ import annotations

import contextlib
import io
import json
import sys
import tempfile
import unittest
from dataclasses import replace
from datetime import datetime, timedelta, timezone
from pathlib import Path
from typing import Any

sys.path[:0] = [
    str(p / "tools/hartlib/src") for p in Path(__file__).resolve().parents if (p / "tools/hartlib/src").is_dir()
][:1] or sys.exit(f"no tools/hartlib/src above {__file__}")
import hartlib.root  # noqa: E402

hartlib.root.use("factory/status", "factory/agent", "factory/repo")
import job_lanes  # noqa: E402
import job_record  # noqa: E402
import work  # noqa: E402
from host_case import new_york  # noqa: E402

TZ = timezone(timedelta(hours=-5))
NOW = datetime(2026, 12, 26, 12, 0, tzinfo=TZ)
PAGE = """# Rerail

Status: active (2026-12-25)

## Lanes

| Lane | What | State |
|---|---|---|
| W9 | Last by name, first by row. | Queued |
| W3 | The job record. | Running |
| W1 | Shipping. | Done, #1 |
| W2 | Checks. | Queued |
"""


def at(hour: int, minute: int = 0) -> str:
    return NOW.replace(hour=hour, minute=minute).isoformat()


def job(ident: str, lane: str = "", **more: Any) -> dict[str, Any]:
    facts = {
        "id": ident,
        "project": "rerail" if lane else "",
        "lane": lane,
        "title": f"title of {ident}",
        "who": {"session": "s-1"},
        "state": "running",
        "started": at(9),
        "due": at(12, 30),
        "branch": ident,
        "updated": at(9),
    }
    return job_record.BLANK | facts | more


def pr(number: int, state: str = "OPEN", lane: str = "", **more: Any) -> dict[str, Any]:
    facts = {
        "number": number,
        "title": f"PR {number}",
        "state": state,
        "headRefName": f"agent/claude/b{number}",
        "body": f"Lane: {lane} of rerail" if lane else "",
        "createdAt": at(10),
        "updatedAt": at(11),
        "mergedAt": at(11) if state == "MERGED" else None,
        "closedAt": at(11) if state != "OPEN" else None,
        "url": f"https://example.invalid/{number}",
    }
    return facts | more


def projects(
    prs: list[dict[str, Any]], pages: dict[str, str], jobs: list[dict[str, Any]] | None = None
) -> dict[str, work.Project]:
    known = job_lanes.Jobs(jobs or [], ("s-1",))
    return {p.id: p for p in job_lanes.build_projects([], prs, pages, {}, [], NOW, known)}


def lanes(jobs: list[dict[str, Any]], prs: list[dict[str, Any]] | None) -> dict[str, dict[str, Any]]:
    logs = work.Logs([], prs, {"rerail": PAGE}, [], jobs=job_lanes.Jobs(jobs, ("s-1",), ()), leads=[])
    data = json.loads(json.dumps(work.build(logs, NOW, name_check=lambda _t: None)))
    return {ln["id"]: ln for p in data["projects"] if p["id"] == "rerail" for ln in p["lanes"]}


class FromRecords(unittest.TestCase):
    def setUp(self) -> None:
        new_york(self)

    def test_a_second_open_pr_keeps_the_job_and_the_last_one_ends_it(self) -> None:
        mine = [job("a", "W3", pr=5, state="review")]
        for first, second, want in (
            ("MERGED", "OPEN", "review"),
            ("CLOSED", "OPEN", "review"),
            ("MERGED", "CLOSED", "merged"),
            ("CLOSED", "CLOSED", "done"),
        ):
            with self.subTest(first=first, second=second):
                ln = lanes(mine, [pr(5, first, "W3"), pr(6, second, "W3")])["W3"]
                self.assertEqual((ln["status"], ln["prs"]), (want, [5, 6]))
        ln = lanes([], [pr(5, lane="W3"), pr(6, "MERGED", "W3")])["W3"]
        self.assertEqual(ln["status"], "review", "an older open PR beside a newer merged one")
        ln = lanes(mine, [pr(5, "CLOSED", "W3", closedAt=at(10, 30))])["W3"]
        self.assertEqual((ln["status"], ln["updated"]), ("done", at(10, 30)), "it ends when its only PR closed")

    def test_github_unread_or_cut_off_closes_nothing(self) -> None:
        mine = [job("a", "W3", pr=5, state="review"), job("b", "W2")]
        for prs in (None, [pr(99)]):
            with self.subTest(prs=prs):
                got = lanes(mine, prs)
                self.assertEqual((got["W3"]["status"], got["W2"]["status"]), ("review", "running"))
        self.assertEqual(set(lanes(mine, None)), {"W3", "W2"}, "no row reads as queued on a failed read")


class Public(unittest.TestCase):
    def test_who_is_the_agent_type_or_the_sessions_public_name(self) -> None:
        for who, want in (({"agent": "tool-fixer"}, "tool-fixer"), ({}, "hart-1"), ({"session": "s-2"}, "")):
            with self.subTest(who=who):
                mine = job("a", "W3", who={"session": "s-1", "name": "a private summary"} | who)
                ln = job_lanes.Lane("W3")
                group = job_lanes.Group("W3", [mine])
                job_lanes.fill(ln, group, job_lanes.Jobs([mine], names={"s-1": "hart-1"}), NOW)
                self.assertEqual(ln.who, want)

    def test_a_block_gives_its_rule_id_and_count_and_no_words(self) -> None:
        words = "push from box.example at /Users/someone"
        rows = [
            {"at": NOW - timedelta(days=days), "hook": "main_guard", "rule": rule, "why": words, "command": words, "session": words}
            for days, rule in ((0, "force-push"), (0, words), (2, "force-push"), (2, "gh-write"), (8, "gh-write"))
        ]  # fmt: skip
        stuck = job("a", "W3", who={"session": words, "name": words})
        with tempfile.TemporaryDirectory() as tmp:
            Path(tmp, "blocks.jsonl").write_text("\n".join(json.dumps(r, default=datetime.isoformat) for r in rows))
            found = work.hook_blocks(Path(tmp), NOW - timedelta(days=work.BLOCK_DAYS))
        logs = work.Logs([], [], {"rerail": PAGE}, found, jobs=job_lanes.Jobs([stuck]))
        data = work.build(logs, NOW, name_check=lambda _t: None)
        self.assertEqual([b["rule"] for b in data["blocks"]], ["force-push"])
        self.assertEqual(data["block_counts"], [{"rule": "force-push", "count": 2}, {"rule": "gh-write", "count": 1}])
        self.assertNotIn(words, json.dumps(data))
        many = work.build(replace(logs, blocks=found[:1] * 31), NOW, name_check=lambda _t: None)
        self.assertEqual((len(many["blocks"]), many["block_counts"][0]["count"]), (30, 31))

    def test_an_unread_guards_file_shows_no_block_and_the_build_goes_on(self) -> None:
        with contextlib.redirect_stderr(io.StringIO()):
            self.assertEqual(work.guard_ids(Path("/nonexistent/guards.json")), set())


if __name__ == "__main__":
    unittest.main()
