"""Lane F7b of wiki/projects/process-followups.md: the Unowned project as a day view of the local date."""

from __future__ import annotations

import json
import shutil
import subprocess
import sys
import tempfile
import unittest
from datetime import datetime, timedelta, timezone
from pathlib import Path
from typing import Any

sys.path[:0] = [
    str(p / "tools/hartlib/src") for p in Path(__file__).resolve().parents if (p / "tools/hartlib/src").is_dir()
][:1] or sys.exit(f"no tools/hartlib/src above {__file__}")
import hartlib.root  # noqa: E402

ROOT = hartlib.root.REPO_ROOT
hartlib.root.use("factory/status", "factory/agent", "factory/repo")
import agent_outcomes  # noqa: E402
import orient_grabs  # noqa: E402
import unowned  # noqa: E402
import work  # noqa: E402

TZ = timezone(timedelta(hours=-5))
NOW = datetime(2026, 12, 11, 9, 0, tzinfo=TZ)


def at(day: int, hhmm: str, tz: str = "-05:00") -> str:
    return f"2026-12-{day:02d}T{hhmm}:00{tz}"


def pr(number: int, created: str, merged: str | None = None, body: str = "", state: str = "") -> dict[str, Any]:
    return {
        "number": number,
        "title": f"PR {number}",
        "state": state or ("MERGED" if merged else "OPEN"),
        "headRefName": f"agent/claude/b{number}",
        "createdAt": created,
        "mergedAt": merged,
        "closedAt": merged,
        "url": f"https://example.invalid/{number}",
        "isDraft": False,
        "body": body,
        "statusCheckRollup": [],
    }


def proj(status: str, when: str) -> dict[str, Any]:
    return {"at": when, "kind": "project", "project": unowned.ID, "status": status, "source": "reconcile"}


def built(evs: list[dict[str, Any]], prs: list[dict[str, Any]], now: datetime = NOW, **more: Any) -> dict[str, Any]:
    logs = work.Logs(evs, prs, more.pop("pages", {}), [], trees=more.pop("trees", []))
    return work.build(logs, now, name_check=lambda _t: None)


def day(data: dict[str, Any]) -> dict[str, Any] | None:
    return next((p for p in data["projects"] if p["id"] == unowned.ID), None)


class DayView(unittest.TestCase):
    def test_opened_at_2350_and_merged_at_0010_shows_on_the_day_it_merged_carried(self) -> None:
        evs = [proj("running", at(10, "23:50")), proj("done", at(11, "00:10"))]
        prs = [pr(5, at(10, "23:50"), at(11, "00:10"), "Lane U-5 of unowned")]
        p = day(built(evs, prs))
        assert p is not None
        self.assertEqual((p["title"], p["day"], p["status"]), ("Unowned 2026-12-11", "2026-12-11", "done"))
        (ln,) = p["lanes"]
        self.assertEqual((ln["id"], ln["status"], ln["carried"]), ("U-5", "merged", True))
        self.assertEqual(datetime.fromisoformat(ln["started"]), datetime.fromisoformat(at(10, "23:50")))
        self.assertEqual(p["started"], ln["started"])

    def test_a_lane_that_ends_at_2359_shows_until_midnight_and_hides_at_0000(self) -> None:
        evs = [proj("running", at(10, "20:00")), proj("done", at(10, "23:59"))]
        prs = [pr(6, at(10, "20:00"), at(10, "23:59"), "Lane U-6 of unowned")]
        late = day(built(evs, prs, datetime(2026, 12, 10, 23, 59, 30, tzinfo=TZ)))
        assert late is not None
        self.assertEqual(([ln["id"] for ln in late["lanes"]], late["status"]), (["U-6"], "done"))
        self.assertIsNone(day(built(evs, prs, datetime(2026, 12, 11, 0, 0, tzinfo=TZ))))

    def test_a_reopened_lane_shows_carried_with_its_first_start(self) -> None:
        lane = {"project": unowned.ID, "lane": "U-fix", "branch": "agent/claude/fix"}
        evs = [
            {"at": at(10, "10:00"), "kind": "worktree", "text": "w"} | lane,
            {"at": at(10, "12:00"), "kind": "lane", "status": "done"} | lane,
            {"at": at(11, "08:00"), "kind": "worktree", "text": "w again"} | lane,
        ]
        p = day(built(evs, []))
        assert p is not None
        (ln,) = p["lanes"]
        self.assertEqual((ln["id"], ln["status"], ln["carried"]), ("U-fix", "running", True))
        self.assertEqual(ln["started"][:10], "2026-12-10")
        self.assertEqual(len(p["timeline"]), 3, "a shown lane keeps its earlier days' events")
        reopened = pr(8, at(10, "11:00"), body="", state="OPEN")  # why: closed yesterday, reopened: open again
        (u8,) = day(built([], [reopened]))["lanes"]  # type: ignore[index]
        self.assertEqual((u8["id"], u8["status"], u8["carried"]), ("U-8", "review", True))

    def test_a_body_edited_to_a_page_lane_leaves_unowned(self) -> None:
        pages = {"p": "# P\n\nStatus: active\n"}
        body = "Lane B1 of wiki/projects/p.md\n\nx"
        cases = {
            "review note with no branch": {"kind": "note", "lane": "U-7", "eta": "13:00", "text": "r"},
            "worktree event on its branch": {"kind": "worktree", "lane": "U-b7", "branch": "agent/claude/b7"},
        }
        for name, ev in cases.items():
            with self.subTest(name):
                evs = [{"at": at(11, "08:00"), "project": unowned.ID} | ev]
                data = built(evs, [pr(7, at(11, "08:30"), body=body)], pages=pages)
                self.assertIsNone(day(data))
                (p,) = [x for x in data["projects"] if x["id"] == "p"]
                self.assertEqual([(ln["id"], ln["prs"]) for ln in p["lanes"]], [("B1", [7])])

    def test_a_day_with_no_prs_has_no_entry(self) -> None:
        evs = [proj("running", at(10, "08:00")), proj("done", at(10, "12:00"))]
        prs = [pr(4, at(10, "08:00"), at(10, "12:00"), "Lane U-4 of unowned")]
        self.assertIsNone(day(built(evs, prs)))
        # why: reconcile may write its done event after midnight; yesterday's lanes still do not show
        self.assertIsNone(day(built([*evs[:1], proj("done", at(11, "00:20"))], prs)))

    def test_a_harness_worktree_with_no_pr_carries_with_its_folder_time(self) -> None:
        tree = unowned.Tree("agent-a1", "worktree-agent-a1", at(10, "15:00"))
        p = day(built([], [], trees=[tree]))
        assert p is not None
        (ln,) = p["lanes"]
        self.assertEqual((ln["id"], ln["status"], ln["carried"], ln["started"]), ("U-agent-a1", "running", True, at(10, "15:00")))  # fmt: skip
        fresh = day(built([], [], trees=[unowned.Tree("agent-a2", "worktree-agent-a2")]))
        assert fresh is not None
        self.assertFalse(fresh["lanes"][0]["carried"], "a blank start is not an earlier day")

    def test_the_worktree_list_stamps_each_folder_with_its_time(self) -> None:
        porcelain = "worktree /repo\nHEAD 1\nbranch refs/heads/main\n\nworktree /w/agent-a1\nHEAD 2\nbranch refs/heads/worktree-agent-a1\n"
        got = unowned.parse_trees(porcelain, lambda path: f"t:{path}")
        self.assertEqual(got, [unowned.Tree("agent-a1", "worktree-agent-a1", "t:/w/agent-a1")])
        with tempfile.TemporaryDirectory() as d:
            self.assertIsNotNone(unowned.when(unowned.born(d)))
            self.assertEqual(unowned.born(f"{d}/gone"), "")

    def test_a_non_utc_offset_reads_the_local_date(self) -> None:
        now = datetime(2026, 12, 11, 8, 0, tzinfo=timezone(timedelta(hours=9)))
        evs = [proj("running", "2026-12-10T13:00:00Z"), proj("done", "2026-12-10T22:40:00Z")]
        prs = [
            pr(1, "2026-12-10T13:00:00Z", "2026-12-10T14:00:00Z", "Lane U-1 of unowned"),  # why: 23:00 on 12-10 there
            pr(2, "2026-12-10T21:00:00Z", "2026-12-10T22:30:00Z", "Lane U-2 of unowned"),  # why: 07:30 on 12-11 there
        ]
        p = day(built(evs, prs, now))
        assert p is not None
        self.assertEqual((p["title"], [ln["id"] for ln in p["lanes"]]), ("Unowned 2026-12-11", ["U-2"]))
        self.assertEqual([ln["carried"] for ln in p["lanes"]], [False])
        self.assertTrue(all(e["at"] >= "2026-12-10T15:00:00Z" for e in p["timeline"]), p["timeline"])

    def test_the_timeline_holds_todays_events_and_those_of_shown_lanes(self) -> None:
        evs = [
            {"at": at(10, "09:00"), "kind": "note", "project": unowned.ID, "lane": "U-old", "text": "x"},
            {"at": at(10, "09:30"), "kind": "lane", "project": unowned.ID, "lane": "U-old", "status": "done"},
            {"at": at(10, "22:00"), "kind": "note", "project": unowned.ID, "lane": "U-9", "eta": "10:00", "text": "r"},
            {"at": at(11, "08:00"), "kind": "note", "project": unowned.ID, "text": "today, no lane"},
        ]
        p = day(built(evs, [pr(9, at(10, "21:00"))]))
        assert p is not None
        self.assertEqual([ln["id"] for ln in p["lanes"]], ["U-9"])
        self.assertEqual([e["at"] for e in p["timeline"]], [at(10, "22:00"), at(11, "08:00")])

    def test_two_projects_page_prs_are_not_a_reland(self) -> None:
        def page_pr(n: int, slug: str, merged: str | None, closed: str) -> dict[str, Any]:
            body = f"Lane P0 of wiki/projects/{slug}.md\n\nx"
            return {"number": n, "body": body, "mergedAt": merged, "closedAt": closed, "state": "MERGED"}

        failed = page_pr(1, "a", None, "2026-12-02T10:00:00Z")
        other = page_pr(2, "b", "2026-12-03T10:00:00Z", "2026-12-03T10:00:00Z")
        same = page_pr(3, "a", "2026-12-04T10:00:00Z", "2026-12-04T10:00:00Z")
        self.assertEqual(agent_outcomes.land_outcomes([failed, other], "2026-11-30")["relanded"], 0)
        self.assertEqual(agent_outcomes.land_outcomes([failed, same], "2026-11-30")["relanded_prs"], [3])

    def test_orient_up_for_grabs_still_lists_a_pr_opened_yesterday(self) -> None:
        opened = pr(5, at(10, "10:00"))
        notice = {"at": at(10, "18:00"), "kind": "notice", "trigger": "pr-unlanded", "key": "pr-unlanded:5"}
        lines = orient_grabs.unlanded([notice], [opened], NOW, lambda _o, _n: "owner gone", lambda _n: False)
        self.assertEqual(len(lines), 1)
        self.assertIn("PR #5", lines[0])
        (ln,) = day(built([], [opened]))["lanes"]  # type: ignore[index]
        self.assertEqual((ln["id"], ln["carried"]), ("U-5", True))

    @unittest.skipUnless(shutil.which("node"), "node not installed")
    def test_the_portal_names_the_day_a_carried_lane_started(self) -> None:
        js = (ROOT / "factory/status/site/work/projects.js").read_text()
        lane = {"id": "U-5", "status": "review", "prs": [5], "eta": "", "updated": "", "what": "w", "text": ""}
        p = {"lanes": [lane | {"carried": True, "started": at(10, "23:50")}, lane | {"id": "U-6"}]}
        script = (
            "global.window={};global.Portal={esc:String,short:String,hm:String,ms:Date.parse,when:String,REPO:'',out:()=>''};"
            + js
            + f";const p={json.dumps(p)};console.log(JSON.stringify([window.Work.lanesTable(p),window.Work.openTable(p,'')]))"
        )
        out = subprocess.run(["node", "-e", script], capture_output=True, text=True, check=True).stdout
        for html in json.loads(out):
            self.assertEqual(html.count("from 2026-12-10"), 1, html)


if __name__ == "__main__":
    unittest.main()
