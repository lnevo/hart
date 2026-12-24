"""Agent outcomes on the agent-experience report card: wiki/report-cards.md."""

from __future__ import annotations

import datetime
import json
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path
from typing import Any
from unittest import mock

sys.path[:0] = [
    str(p / "tools/hartlib/src") for p in Path(__file__).resolve().parents if (p / "tools/hartlib/src").is_dir()
][:1] or sys.exit(f"no tools/hartlib/src above {__file__}")
import hartlib.root  # noqa: E402

hartlib.root.use("factory/agent")

import agent_outcomes as ao  # noqa: E402
import friction  # noqa: E402

TODAY = datetime.date(2026, 12, 6)
SINCE = "2026-11-30"
UUID = "0d1001cf-1c28-4e41-9492-576a7e2a6703"


def pr(
    number: int, body: str, merged: str | None = "2026-12-03T15:00:00Z", closed: str | None = None
) -> dict[str, Any]:
    return {"number": number, "body": body, "mergedAt": merged, "closedAt": closed or merged, "state": "MERGED"}


def turn_line(task: str, agent: str, at: str) -> str:
    content = f'<task-id>{task}</task-id><summary>Agent "{agent}" stopped at its 80-turn limit (partial result)'
    return json.dumps({"type": "queue-operation", "operation": "enqueue", "timestamp": at, "content": content})


class Land(unittest.TestCase):
    def test_merged_unmerged_and_relanded_lane_prs(self) -> None:
        prs = [
            pr(1, "Lane: process-reset P-L18\nbody", merged=None, closed="2026-12-02T10:00:00Z"),
            pr(2, "Lane: P-L18", merged="2026-12-04T10:00:00Z"),
            pr(3, "Lane: P-L19", merged=None, closed="2026-12-05T10:00:00Z"),
            pr(4, "no lane line"),
            pr(5, "Lane: P-L20", merged="2026-11-20T10:00:00Z"),
        ]
        got = ao.land_outcomes(prs, SINCE)
        self.assertEqual(
            got,
            {
                "lane_prs_closed": 3,
                "merged": 1,
                "closed_unmerged": 2,
                "relanded": 1,
                "relanded_prs": [2],
                "series": 0,
                "first_time_share": 0.0,
            },
        )

    def test_a_planned_series_is_not_relanded(self) -> None:
        prs = [
            pr(n, "Lane W3 of wiki/projects/platform-modularity.md", merged=f"2026-12-0{n}T10:00:00Z")
            for n in (1, 2, 3)
        ]
        prs.append(pr(4, "Lane: platform-modularity W4", merged="2026-12-04T10:00:00Z"))
        got = ao.land_outcomes(prs, SINCE)
        self.assertEqual((got["merged"], got["relanded_prs"], got["series"]), (4, [], 1))
        self.assertEqual(got["first_time_share"], 1.0)

    def test_a_redo_after_a_pr_closed_unmerged_is_relanded_once(self) -> None:
        prs = [
            pr(1, "Lane W3 of wiki/projects/platform-modularity.md", merged="2026-12-01T10:00:00Z"),
            pr(2, "Lane W3 of wiki/projects/platform-modularity.md", merged=None, closed="2026-12-02T10:00:00Z"),
            pr(3, "Lane W3 of wiki/projects/platform-modularity.md", merged="2026-12-03T10:00:00Z"),
            pr(4, "Lane W3 of wiki/projects/platform-modularity.md", merged="2026-12-04T10:00:00Z"),
        ]
        got = ao.land_outcomes(prs, SINCE)
        self.assertEqual((got["closed_unmerged"], got["relanded_prs"], got["series"]), (1, [3], 1))
        self.assertEqual(got["first_time_share"], 0.5)

    def test_a_redo_after_a_revert_is_relanded(self) -> None:
        lane = "Lane: U-10 of unowned"
        prs = [
            pr(10, lane, merged="2026-12-01T10:00:00Z"),
            pr(11, "Reverts lnevo/hart#10\n\nLane: U-10 of unowned", merged="2026-12-02T10:00:00Z"),
            pr(12, lane, merged="2026-12-03T10:00:00Z"),
            pr(20, "Lane: U-20 of unowned", merged="2026-12-03T10:00:00Z"),
        ]
        got = ao.land_outcomes(prs, SINCE)
        self.assertEqual((got["merged"], got["relanded_prs"], got["series"]), (4, [12], 1))
        self.assertEqual(ao.reverts(prs), ao.Reverts({10: "2026-12-02T10:00:00Z"}, {11}))

    def test_only_a_revert_line_names_a_reverted_pr(self) -> None:
        prs = [
            {"number": 5, "title": "Revert #3", "body": "", "mergedAt": "2026-12-02T10:00:00Z"},
            pr(6, "Bump x\n> Reverts other/repo#4\nthe revert of #2 is in"),
            pr(7, "Reverts lnevo/hart#1", merged=None, closed="2026-12-02T10:00:00Z"),
        ]
        self.assertEqual(ao.reverts(prs), ao.Reverts({3: "2026-12-02T10:00:00Z"}, {5}))

    def test_one_off_lanes_of_unowned_are_lanes_of_their_own(self) -> None:
        self.assertEqual(ao.lane_of("Lane: U-2078 of unowned\n\nbody"), "U-2078")
        self.assertEqual(ao.lane_of("Lane W3 of wiki/projects/platform-modularity.md"), "W3")
        self.assertEqual(ao.lane_of("x\nLane: process-reset P-L18"), "P-L18")
        prs = [pr(n, f"Lane: U-{n} of unowned", merged=f"2026-12-0{n}T10:00:00Z") for n in (1, 2)]
        self.assertEqual(ao.land_outcomes(prs, SINCE)["relanded"], 0)

    def test_a_pr_that_changes_only_project_pages_is_not_a_lane_pr(self) -> None:
        page = [{"path": "wiki/projects/process-reset.md"}]
        prs = [
            {**pr(1, "Lane: P-L50", merged="2026-12-02T10:00:00Z"), "files": page},
            {**pr(2, "Lane: P-L50", merged="2026-12-03T10:00:00Z"), "files": [{"path": "tools/a.py"}]},
            {**pr(3, "Lane: P-L50", merged="2026-12-04T10:00:00Z"), "files": page},
            {**pr(4, "Lane: P-L51", merged="2026-12-04T10:00:00Z"), "files": [*page, {"path": "tools/b.py"}]},
            {**pr(5, "Lane: P-L51", merged="2026-12-05T10:00:00Z"), "files": [{"path": "external/x"}, *page]},
            {**pr(6, "Lane: P-L52", merged="2026-12-05T10:00:00Z"), "files": []},
        ]
        got = ao.land_outcomes(prs, SINCE)
        self.assertEqual((4, [], 1.0, 1), (got["merged"], got["relanded_prs"], got["first_time_share"], got["series"]))
        self.assertTrue({"files", "title"} <= set(ao.PR_FIELDS.split(",")))

    def test_the_row_names_lanes_in_a_series(self) -> None:
        prs = [pr(n, "Lane: W3 of platform-modularity", merged=f"2026-12-0{n}T10:00:00Z") for n in (1, 2)]
        text = ao.measured_text({"land": ao.land_outcomes(prs, SINCE), "days": 7})
        self.assertEqual(
            text,
            "2 lane PRs closed: 2 merged (0 re-landed, 1 lanes in a series), 0 closed unmerged; first-time share 1.0.",
        )

    def test_no_lane_prs_has_no_share(self) -> None:
        self.assertIsNone(ao.land_outcomes([pr(1, "")], SINCE)["first_time_share"])


class PageLaneOutcomes(unittest.TestCase):
    def test_two_projects_p0_prs_are_not_a_reland(self) -> None:
        prs = [
            pr(1, "Lane P0 of wiki/projects/repo-trim.md", "2026-12-03T10:00:00Z"),
            pr(2, "Lane P0 of wiki/projects/ux-content.md", None, "2026-12-04T10:00:00Z"),
            pr(3, "Lane P0 of wiki/projects/multi-lead.md", "2026-12-05T10:00:00Z"),
        ]
        lines = ao.timeline([(ao.lane_key_of(p["body"]), p) for p in prs], ao.Reverts({}, set()))
        self.assertEqual(len(lines), 3)
        self.assertEqual(ao.relanded_prs(lines), [])

    def test_one_projects_p0_prs_still_are(self) -> None:
        prs = [
            pr(1, "Lane P0 of wiki/projects/repo-trim.md", None, "2026-12-03T10:00:00Z"),
            pr(2, "Lane P0 of wiki/projects/repo-trim.md", "2026-12-04T10:00:00Z"),
        ]
        lines = ao.timeline([(ao.lane_key_of(p["body"]), p) for p in prs], ao.Reverts({}, set()))
        self.assertEqual(list(lines), [("repo-trim", "p0")])
        self.assertEqual(ao.relanded_prs(lines), [2])


class Reviews(unittest.TestCase):
    def test_each_line_form_seen_on_main(self) -> None:
        cases = {
            "Reviewed: high review in the lane workflow, 3 finding(s), 2 fixed after finding-verifier": (3, 2),
            "Reviewed: /code-review high, 6 findings (4 confirmed, 2 plausible by finding-verifier), all 6 fixed": (
                6,
                6,
            ),
            "Reviewed: /code-review high, 4 findings, all confirmed by finding-verifier and fixed": (4, 4),
            "Reviewed: /code-review high, 2 findings; finding-verifier called 1 wrong and confirmed 1": (2, 1),
            "Reviewed: coordinator read of the workflow and the config (no findings)": (0, 0),
            "Reviewed: /code-review high, 5 findings, fixed": (5, None),
        }
        for line, want in cases.items():
            with self.subTest(line=line):
                self.assertEqual(ao.review_counts(line), want)

    def test_one_count_written_twice_is_counted_once(self) -> None:
        line = "Reviewed: 2 findings (2 confirmed); 2 fixed after finding-verifier"
        self.assertEqual(ao.review_counts(line), (2, 2))

    def test_rounds_are_read_one_at_a_time(self) -> None:
        line = (
            "Reviewed: /code-review high twice. Round 1, 4 findings, all confirmed or plausible by finding-verifier;"
            " 2 fixed (why, date). Round 2, 9 findings; finding-verifier confirmed 4, called 1 plausible and 4 wrong"
        )
        self.assertEqual(ao.review_counts(line), (13, 9))
        self.assertEqual(ao.review_counts("Reviewed: round 1, 3 findings, 2 confirmed; round 2, 2 findings"), (5, None))

    def test_a_count_with_nothing_to_be_a_share_of_is_unparsed(self) -> None:
        cases = {
            "Reviewed: 5 issues, 4 confirmed": (0, None),
            "Reviewed: 3 findings, 5 confirmed by finding-verifier": (3, None),
            "Reviewed: coordinator; the cause was confirmed from git": (0, 0),
        }
        for line, want in cases.items():
            with self.subTest(line=line):
                self.assertEqual(ao.review_counts(line), want)

    def test_window_share_and_unparsed(self) -> None:
        prs = [
            pr(1, "x\nReviewed: high review in the lane workflow, 4 finding(s), 3 fixed after finding-verifier"),
            pr(2, "Reviewed: /code-review high, 5 findings, fixed"),
            pr(3, "Reviewed: 9 findings, 9 fixed after finding-verifier", merged="2026-11-01T10:00:00Z"),
            pr(4, "Reviewed: 2 findings, 2 fixed after finding-verifier", merged=None, closed="2026-12-04T10:00:00Z"),
        ]
        got = ao.review_outcomes(prs, SINCE)
        self.assertEqual(
            got, {"reviewed_lines": 2, "findings": 4, "confirmed": 3, "confirmed_share": 0.75, "unparsed_prs": [2]}
        )


class GhPrs(unittest.TestCase):
    def run_gh(
        self, per_day: dict[str, list[int]], limit: int, until: datetime.date = TODAY
    ) -> tuple[list[list[str]], list[dict[str, Any]] | str]:
        def answer(argv: list[str], **_kw: Any) -> subprocess.CompletedProcess[str]:
            day = argv[argv.index("--search") + 1].removeprefix("closed:").split("..")[0]
            rows = [{"number": n} for n in per_day.get(day, [])]
            return subprocess.CompletedProcess(argv, 0, json.dumps(rows), "")

        with mock.patch.object(ao.subprocess, "run", side_effect=answer) as run:
            try:
                got: list[dict[str, Any]] | str = ao.gh_prs(SINCE, limit, until)
            except ao.OutcomeError as err:
                got = str(err)
        return [c[0][0] for c in run.call_args_list], got

    def test_one_search_a_day_from_the_day_before_asking_one_more_than_the_limit(self) -> None:
        calls, got = self.run_gh({"2026-11-29": [1, 2, 3]}, 3)
        searches = [argv[argv.index("--search") + 1] for argv in calls]
        self.assertEqual(searches[0], "closed:2026-11-29..2026-11-29")
        self.assertEqual(searches[-1], "closed:2026-12-06..2026-12-06")
        self.assertEqual(len(searches), 8)
        self.assertTrue(all(argv[argv.index("--limit") + 1] == "4" for argv in calls))
        assert isinstance(got, list), got
        self.assertEqual([r["number"] for r in got], [1, 2, 3])

    def test_a_window_over_the_limit_is_measured_in_days_and_a_pr_seen_twice_counts_once(self) -> None:
        days = {f"2026-12-0{d}": list(range(d * 10, d * 10 + 3)) for d in range(1, 7)}
        days["2026-12-02"][-1] = 10
        _calls, got = self.run_gh(days, 3)
        assert isinstance(got, list), got
        numbers = [r["number"] for r in got]
        self.assertEqual(sorted(numbers), sorted({n for rows in days.values() for n in rows}))
        self.assertEqual(len(numbers), 17)

    def test_one_day_over_the_limit_is_not_measured(self) -> None:
        _calls, got = self.run_gh({"2026-12-03": [1, 2, 3, 4]}, 3)
        self.assertEqual(got, "gh pr list: more than 3 PRs closed on 2026-12-03; a day's search holds 3")


class Collect(unittest.TestCase):
    def setUp(self) -> None:
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name)
        self.blocks = self.root / "blocks.jsonl"
        rows = [
            {
                "at": "2026-12-05T10:00:00-05:00",
                "hook": "subagent_guard",
                "rule": "git-write",
                "session": UUID,
                "command": "git stash list",
            },
            {
                "at": "2026-12-05T11:00:00-05:00",
                "hook": "subagent_guard",
                "rule": "git-write",
                "session": UUID,
                "command": "git checkout -- a.py",
            },
            {"at": "2026-12-01T11:00:00-05:00", "hook": "main_guard", "rule": "main-checkout", "session": "s1"},
            {"at": "2026-11-20T11:00:00-05:00", "hook": "main_guard", "rule": "main-checkout"},
        ]
        self.blocks.write_text("".join(json.dumps(r) + "\n" for r in rows) + "not json\n", encoding="utf-8")
        self.folder = self.root / "transcripts"
        self.folder.mkdir()
        line = turn_line("t1", "P-L18 build", "2026-12-05T15:00:00Z")
        (self.folder / "a.jsonl").write_text(line + "\n" + line + "\n", encoding="utf-8")
        (self.folder / "b.jsonl").write_text(line + "\n", encoding="utf-8")

    def collect(self, fetch: ao.Fetch) -> dict[str, Any]:
        return ao.collect(TODAY, fetch=fetch, blocks_path=self.blocks, folders=[self.folder])

    def test_every_measure_and_the_row(self) -> None:
        asked = []

        def fetch(since: str) -> list[dict[str, Any]]:
            asked.append(since)
            return [pr(1, "Lane: P-L1\nReviewed: 2 finding(s), 1 fixed after finding-verifier")]

        got = self.collect(fetch)
        self.assertEqual(asked, [SINCE])
        self.assertEqual((got["since"], got["until"], got["days"]), (SINCE, "2026-12-06", 7))
        self.assertEqual(got["blocks"]["by_rule"], {"subagent_guard: git-write": 2, "main_guard: main-checkout": 1})
        blocks = got["blocks"]
        self.assertEqual([blocks[k] for k in ("total", "real", "false", "unknown", "test")], [3, 0, 0, 2, 1])
        self.assertEqual(
            blocks["split_by_rule"],
            {"subagent_guard: git-write": {"unknown": 2}, "main_guard: main-checkout": {"test": 1}},
        )
        self.assertEqual(
            blocks["by_guard"],
            {"subagent_guard: git-write": {"blocks": 2, "sessions": 1, "repeated": 0.0, "verdict": ""}},
        )
        self.assertIn("subagent_guard: git-write | 2 | 1 | 0% | -", ao.guard_lines(blocks["by_guard"]))
        self.assertEqual(got["unreadable"], {"blocks": 1, "block_sorting": 0, "turn_limits": 0})
        self.assertEqual(got["turn_limits"], {"total": 1, "by_agent": {"P-L18 build (80 turns)": 1}})
        self.assertEqual(got["not_measured"], {})
        self.assertEqual(got["row"][:2], ["Outcomes (7 days to 06 Dec)", ""])
        self.assertEqual(
            got["row"][2],
            "1 lane PRs closed: 1 merged (0 re-landed), 0 closed unmerged; first-time share 1.0; "
            "3 guard blocks (subagent_guard: git-write 2, main_guard: main-checkout 1): 0 real, 0 false (0.0 a day), "
            "2 not sorted, 1 from tests; "
            "2 review findings, 1 confirmed by finding-verifier (share 0.5); 1 turn-limit stops.",
        )

    def test_what_the_agent_did_next_outranks_the_command_shape(self) -> None:
        at = datetime.datetime.fromisoformat("2026-12-05T11:00:00-05:00")
        seen = friction.Sorted(at, UUID, "git checkout -- a.py", "git-write", "real")
        rows = [
            {"at": at.isoformat(), "hook": "subagent_guard", "rule": "git-write", "session": UUID, "command": c}
            for c in ("git checkout -- a.py", "git stash list")
        ]
        got = ao.split_blocks(rows, SINCE, {UUID: [seen]})
        self.assertEqual(got.by_rule, {"subagent_guard: git-write": {"real": 2}})
        self.assertEqual(got.false_by_day, {"2026-12-05": 0})
        got = ao.split_blocks(rows, SINCE, {})
        self.assertEqual(got.by_rule, {"subagent_guard: git-write": {"unknown": 2}})
        self.assertEqual(got.false_by_day, {"2026-12-05": 0})

    def test_ten_blocks_mostly_repeated_say_fix_the_match(self) -> None:
        rows = [
            {"at": f"2026-12-05T10:{m:02d}:00-05:00", "hook": "main_guard", "rule": r, "session": UUID}
            for r in ("kill-shared-name", "layout-command")
            for m in range(10)
        ]
        got = ao.guard_outcomes(rows, SINCE)
        self.assertEqual(got["main_guard: kill-shared-name"]["verdict"], "fix the match or remove")
        self.assertEqual(got["main_guard: layout-command"]["verdict"], "fix the match")
        spaced = [{**r, "at": f"2026-12-05T{10 + m % 10:02d}:00:00-05:00"} for m, r in enumerate(rows)]
        self.assertEqual(ao.guard_outcomes(spaced, SINCE)["main_guard: layout-command"]["verdict"], "")

    def test_running_the_alternative_is_not_a_repeat(self) -> None:
        # why: the alternative (git push after a blocked git push -f) is allowed, so it writes no block row
        block = {"at": "2026-12-05T10:00:00-05:00", "hook": "main_guard", "rule": "force-push", "session": UUID}
        other = {**block, "at": "2026-12-05T10:01:00-05:00", "session": "1d1001cf-1c28-4e41-9492-576a7e2a6703"}
        again = {**block, "at": "2026-12-05T10:05:00-05:00"}
        self.assertEqual(ao.guard_outcomes([block, other], SINCE)["main_guard: force-push"]["repeated"], 0.0)
        self.assertEqual(ao.guard_outcomes([block, again], SINCE)["main_guard: force-push"]["repeated"], 0.5)

    def test_a_source_that_fails_is_named_not_counted(self) -> None:
        def fetch(since: str) -> list[dict[str, Any]]:
            raise ao.OutcomeError("gh pr list: not logged in")

        got = ao.collect(TODAY, fetch=fetch, blocks_path=self.blocks, folders=[self.root / "gone"])
        self.assertNotIn("land", got)
        self.assertNotIn("turn_limits", got)
        self.assertEqual(got["not_measured"]["land"], "gh pr list: not logged in")
        self.assertIn("no transcript folder", got["not_measured"]["turn_limits"])
        self.assertTrue(got["row"][2].endswith("land not measured; reviews not measured; turn_limits not measured."))


if __name__ == "__main__":
    unittest.main()
