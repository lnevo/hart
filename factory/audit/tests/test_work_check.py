"""Lane U-L12 of wiki/projects/ux-eight.md: the data check over work.json, on work.json built from a fixture."""

import io
import json
import os
import sys
import tempfile
import time
import unittest
import unittest.mock
from contextlib import redirect_stderr, redirect_stdout
from datetime import datetime, timedelta, timezone
from pathlib import Path

sys.path[:0] = [
    str(p / "tools/hartlib/src") for p in Path(__file__).resolve().parents if (p / "tools/hartlib/src").is_dir()
][:1] or sys.exit(f"no tools/hartlib/src above {__file__}")
import hartlib.root  # noqa: E402

hartlib.root.use("factory/status", "factory/agent")
import summary  # noqa: E402
import work  # noqa: E402
import work_check  # noqa: E402

TZ = timezone(timedelta(hours=-5))
NOW = datetime(2026, 12, 7, 12, 0, tzinfo=TZ)
PAGE = (
    "# Fixture project\n\nStatus: active\n\n## Lanes\n\n| Lane | Work | Agent |\n|---|---|---|\n"
    "| F-L1 | Merged lane. More. | tool-fixer |\n| F-L2 | Lane in review. | tool-fixer |\n"
    "| F-L3 | Running lane. | tool-fixer |\n\n| Lane | PR | Change |\n|---|---|---|\n| F-L1 | #1 | not a description |\n"
)


def at(hhmm: str) -> str:
    return datetime.fromisoformat(f"2026-12-07T{hhmm}:00").replace(tzinfo=TZ).isoformat()


def worktree(hhmm: str, lane: str, **more: str) -> dict[str, str]:
    branch = f"agent/claude/{lane.lower()}"
    return {
        "at": at(hhmm),
        "kind": "worktree",
        "branch": branch,
        "topic": lane.lower(),
        "project": "fix",
        "lane": lane,
    } | more


def pr(number: int, lane: str, state: str) -> dict:
    return {
        "number": number,
        "title": f"PR {number}",
        "state": state,
        "headRefName": f"agent/claude/{lane.lower()}",
        "createdAt": "2026-12-07T15:00:00Z",
        "mergedAt": "2026-12-07T16:00:00Z" if state == "MERGED" else None,
        "closedAt": None,
        "url": f"https://example.invalid/{number}",
        "isDraft": False,
        "body": f"Lane {lane} of wiki/projects/fix.md",
        "statusCheckRollup": [],
    }


EVENTS = [
    worktree("08:00", "F-L1"),
    worktree("08:10", "F-L2"),
    {"at": at("08:11"), "kind": "note", "text": "review started", "project": "fix", "lane": "F-L2", "eta": "13:15"},
    worktree("08:20", "F-L3"),
    {"at": at("08:21"), "kind": "note", "text": "build started", "project": "fix", "lane": "F-L3", "eta": "13:00"},
    worktree("08:30", "F-L4", what="Lane with no row, described when it started."),
    {"at": at("08:31"), "kind": "note", "text": "build started", "project": "fix", "lane": "F-L4", "eta": "13:30"},
]
PRS = [pr(1, "F-L1", "MERGED"), pr(2, "F-L2", "OPEN")]


def fixture() -> dict:
    return json.loads(json.dumps(work.build(work.Logs(EVENTS, PRS, {"fix": PAGE}, []), NOW)))


class NewYorkClock(unittest.TestCase):
    def setUp(self) -> None:
        old = os.environ.get("TZ")
        os.environ["TZ"] = "America/New_York"
        time.tzset()

        def back() -> None:
            if old is None:
                os.environ.pop("TZ", None)
            else:
                os.environ["TZ"] = old
            time.tzset()

        self.addCleanup(back)


class FixtureTest(NewYorkClock):
    def test_the_fixture_built_by_work_py_misses_nothing(self) -> None:
        data = fixture()
        p = next(x for x in data["projects"] if x["id"] == "fix")
        self.assertEqual(
            {ln["id"]: (ln["status"], ln["what"]) for ln in p["lanes"]},
            {
                "F-L1": ("merged", "Merged lane."),
                "F-L2": ("review", "Lane in review."),
                "F-L3": ("running", "Running lane."),
                "F-L4": ("running", "Lane with no row, described when it started."),
            },
        )
        self.assertEqual(work_check.gaps(data), {c.name: [] for c in work_check.CHECKS})
        self.assertEqual(work_check.line(work_check.gaps(data)), "")

    def test_a_lane_with_a_pr_and_no_page_row_reads_as_the_pr_title(self) -> None:
        evs = [*EVENTS, worktree("08:40", "F-L5")]
        data = json.loads(
            json.dumps(work.build(work.Logs(evs, [*PRS, pr(5, "F-L5", "MERGED")], {"fix": PAGE}, []), NOW))
        )
        p = next(x for x in data["projects"] if x["id"] == "fix")
        self.assertEqual(next(ln["what"] for ln in p["lanes"] if ln["id"] == "F-L5"), "PR 5")

    def test_work_py_dropping_a_field_fails_the_check(self) -> None:
        for field, check in (("what", "what"), ("eta_at", "eta"), ("status", "status")):
            with self.subTest(field=field):
                data = fixture()
                for ln in data["projects"][0]["lanes"]:
                    ln.pop(field)
                self.assertTrue(work_check.gaps(data)[check], field)


class CheckTest(unittest.TestCase):
    def project(self, status: str = "running", **lanes: dict) -> dict:
        return {"id": "p", "status": status, "lanes": [{"id": k, **v} for k, v in lanes.items()]}

    def test_each_gap_is_counted_by_its_own_check(self) -> None:
        ok = {"what": "x", "status": "running", "eta_at": "2026-12-07T13:00:00-05:00"}
        work_json = {
            "projects": [
                self.project(
                    A=ok | {"what": "", "prs": [7]},
                    B=ok | {"eta_at": ""},
                    C=ok | {"status": "parked"},
                    D=ok | {"what": " ", "eta_at": "", "text": "t"},
                    E=ok | {"status": "review", "eta_at": ""},
                ),
                {"id": "q", "status": "running", "lanes": [{"id": "Z", "what": "z", "status": "merged"}]},
                {"id": "r", "status": "done", "lanes": [{"id": "Y", "what": "y", "status": "merged"}]},
                {"id": "s", "status": "running", "lanes": []},
            ]
        }
        found = work_check.gaps(work_json)
        none: dict[str, list[str]] = {c.name: [] for c in work_check.CHECKS}
        self.assertEqual(
            found,
            none
            | {
                "what": ["p/A", "p/D"],
                "eta": ["p/B", "p/D"],
                "step_eta": ["p/E"],
                "status": ["p/C"],
                "all_merged": ["q"],
                "no_waits": ["s"],
            },
        )
        self.assertEqual(work_check.lanes_missing(found), 5)  # why: D misses two things and counts once
        self.assertEqual(
            work_check.line(found),
            "lanes missing data: 5 (no description 2, running with no ETA 2, in review or CI with no ETA 1, "
            "unknown status 1); projects running with every lane merged: q; "
            "projects running with no lanes and no waits line: s",
        )

    def test_a_lane_with_no_source_or_a_finished_one_in_a_paused_project_is_no_gap(self) -> None:
        bare = {"what": "", "status": "running", "eta_at": "2026-12-07T13:00:00-05:00"}
        work_json = {
            "projects": [
                {
                    "id": "p",
                    "status": "paused",
                    "lanes": [
                        {"id": "N", **bare},
                        {"id": "M", **bare, "status": "merged", "prs": [1]},
                        {"id": "R", **bare, "prs": [2]},
                    ],
                }
            ]
        }
        self.assertEqual(work_check.gaps(work_json)["what"], ["p/R"])

    def test_the_portal_shows_the_line_under_agents_are_handling(self) -> None:
        work_json = {"projects": [self.project("running", A={"what": "", "prs": [3], "status": "queued"})]}
        main = summary.main_state(None)
        self.assertEqual(
            summary.handling(work_json, main),
            [{"kind": "data", "text": "lanes missing data: 1 (no description 1)", "url": ""}],
        )
        self.assertEqual(summary.handling({"projects": []}, main), [])

    def test_the_command_exits_1_on_a_gap_0_when_clean_and_2_when_unreadable(self) -> None:
        with tempfile.TemporaryDirectory() as d:
            path = Path(d) / "work.json"
            cases: tuple[tuple[object, int], ...] = (
                ({"projects": [self.project(A={"what": "", "prs": [3], "status": "done"})]}, 1),
                ({"projects": [self.project("done", A={"what": "a", "status": "done"})]}, 0),
                ([], 2),
                ({"projects": [5]}, 2),
            )
            for data, code in cases:
                with self.subTest(code=code):
                    path.write_text(json.dumps(data))
                    out, err = io.StringIO(), io.StringIO()
                    with redirect_stdout(out), redirect_stderr(err):
                        self.assertEqual(work_check.main([str(path), "--list"]), code)
                    if code == 1:
                        self.assertIn("    p/A", out.getvalue())
            path.write_text("{")
            with redirect_stderr(io.StringIO()):
                self.assertEqual(work_check.main([str(path)]), 2)


class WorktreeWhatTest(unittest.TestCase):
    def test_make_wt_what_is_logged_on_the_worktree_event_and_left_out_when_empty(self) -> None:
        import worktree_events

        with tempfile.TemporaryDirectory() as d, unittest.mock.patch.dict(os.environ, {"HART_EVENTS_DIR": d}):
            worktree_events.record_new("a", "agent/claude/a", "fix", "F-L5", " One line. ")
            worktree_events.record_new("b", "agent/claude/b", "fix", "F-L6")
            got = [json.loads(x) for f in Path(d).glob("*.jsonl") for x in f.read_text().splitlines()]
        self.assertEqual([(e["lane"], e.get("what")) for e in got], [("F-L5", "One line."), ("F-L6", None)])


if __name__ == "__main__":
    unittest.main()
