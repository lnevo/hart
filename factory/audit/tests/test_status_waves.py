"""Lane F31 of wiki/projects/process-followups.md: Unowned and Dependabot work as waves."""

from __future__ import annotations

import json
import shutil
import subprocess
import sys
import tempfile
import unittest
import unittest.mock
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
import close_rules  # noqa: E402
import unowned  # noqa: E402
import work  # noqa: E402
import work_check  # noqa: E402

TZ = timezone(timedelta(hours=-5))
NOW = datetime(2026, 12, 11, 15, 0, tzinfo=TZ)
SITE = ROOT / "factory/status/site/work"


_APPLY = unittest.mock.patch.object(work.owners, "apply", return_value={})


def setUpModule() -> None:
    # why: these tests cover the time waves of Unowned; PR-based owners are tested in test_status_owners.py
    _APPLY.start()


def tearDownModule() -> None:
    _APPLY.stop()


def at(day: int, hhmm: str, tz: str = "-05:00") -> str:
    return f"2026-12-{day:02d}T{hhmm}:00{tz}"


def pr(number: int, created: str, ended: str | None = None, body: str = "", state: str = "", **more: Any) -> dict[str, Any]:  # fmt: skip
    return {
        "number": number,
        "title": f"PR {number}",
        "state": state or ("MERGED" if ended else "OPEN"),
        "headRefName": more.pop("branch", f"agent/claude/b{number}"),
        "createdAt": created,
        "mergedAt": ended if (state or "MERGED") == "MERGED" else None,
        "closedAt": ended,
        "url": f"https://example.invalid/{number}",
        "isDraft": False,
        "body": body,
        "statusCheckRollup": [],
    } | more


def dep(number: int, created: str, ended: str | None = None, state: str = "") -> dict[str, Any]:
    return pr(number, created, ended, state=state, branch=f"dependabot/pip/x{number}")


def built(evs: list[dict[str, Any]], prs: list[dict[str, Any]], now: datetime = NOW, **more: Any) -> dict[str, Any]:
    logs = work.Logs(evs, prs, more.pop("pages", {}), [], trees=more.pop("trees", []), flow=more.pop("flow", None))
    return work.build(logs, now, name_check=lambda _t: None)


def waves(data: dict[str, Any], kind: str = unowned.ID) -> list[dict[str, Any]]:
    return sorted((p for p in data["projects"] if p.get("wave") == kind), key=lambda p: p["started"])


def running(data: dict[str, Any], kind: str = unowned.ID) -> dict[str, Any] | None:
    return next((p for p in waves(data, kind) if p["status"] == "running"), None)


def lanes(p: dict[str, Any]) -> list[tuple[str, str]]:
    return sorted((ln["id"], ln["status"]) for ln in p["lanes"])  # why: lane_waits orders open lanes first


def same_time(a: str, b: str) -> bool:
    return datetime.fromisoformat(a) == datetime.fromisoformat(b)


class UnownedWaves(unittest.TestCase):
    def test_an_open_pr_opens_a_wave_named_by_day_and_number(self) -> None:
        (w,) = waves(built([], [pr(5, at(11, "08:00"))]))
        self.assertEqual((w["id"], w["title"], w["status"]), ("unowned-2026-12-11-1", "Unowned · 11 Dec #1", "running"))
        self.assertEqual((w["day"], w["page"], lanes(w)), ("2026-12-11", "", [("U-5", "review")]))
        self.assertTrue(same_time(w["started"], at(11, "08:00")))

    def test_overlapping_prs_are_one_wave_that_closes_when_the_last_one_merges(self) -> None:
        first = pr(1, at(11, "08:00"), at(11, "10:00"))
        (w,) = waves(built([], [first, pr(2, at(11, "09:00"))]))
        self.assertEqual((w["status"], lanes(w)), ("running", [("U-1", "merged"), ("U-2", "review")]))
        (w,) = waves(built([], [first, pr(2, at(11, "09:00"), at(11, "11:00"))]))
        self.assertEqual((w["title"], w["status"]), ("Unowned · 11 Dec #1", "done"))
        self.assertTrue(same_time(w["ended"], at(11, "11:00")))

    def test_the_next_pr_after_a_close_opens_a_second_wave_the_same_day(self) -> None:
        data = built([], [pr(1, at(11, "08:00"), at(11, "09:00")), pr(2, at(11, "10:00"))])
        one, two = waves(data)
        self.assertEqual(
            (one["title"], one["status"], lanes(one)), ("Unowned · 11 Dec #1", "done", [("U-1", "merged")])
        )
        self.assertEqual((two["title"], two["status"], lanes(two)), ("Unowned · 11 Dec #2", "running", [("U-2", "review")]))  # fmt: skip
        self.assertEqual(two["id"], "unowned-2026-12-11-2")
        self.assertFalse(any(work_check.gaps(data).values()), work_check.gaps(data))

    def test_a_pr_starting_the_minute_the_last_one_merged_opens_the_next_wave(self) -> None:
        data = built([], [pr(1, at(11, "08:00"), at(11, "09:00")), pr(2, at(11, "09:00"))])
        self.assertEqual([w["title"] for w in waves(data)], ["Unowned · 11 Dec #1", "Unowned · 11 Dec #2"])

    def test_a_pr_closed_unmerged_ends_its_wave_when_it_closed(self) -> None:
        (w,) = waves(built([], [pr(3, at(11, "08:00"), at(11, "09:30"), state="CLOSED")]))
        self.assertEqual((w["status"], lanes(w)), ("done", [("U-3", "done")]))
        self.assertTrue(same_time(w["ended"], at(11, "09:30")))

    def test_a_closed_pr_whose_worktree_is_gone_ends_its_wave_though_make_wt_said_running(self) -> None:
        # why: #1630 and #1742 kept a wave open from 4 Dec: their make wt event left the lane running
        made = {"at": at(11, "07:50"), "kind": "worktree", "branch": "agent/claude/b3", "topic": "b3", "text": "w"}
        closed = pr(3, at(11, "08:00"), at(11, "09:30"), state="CLOSED")
        (w,) = waves(built([made], [closed]))
        self.assertEqual((w["status"], lanes(w)), ("done", [("U-3", "done")]))
        tree = unowned.Tree("b3", "agent/claude/b3", at(11, "07:50"))
        (w,) = waves(built([made], [closed], trees=[tree]))
        self.assertEqual(
            (w["status"], lanes(w)), ("running", [("U-3", "running")]), "a live worktree still works on it"
        )

    def test_a_closed_pr_whose_lane_line_names_a_page_is_not_unowned(self) -> None:
        body = "Lane B1 of wiki/projects/p.md\n\nx"
        data = built([], [pr(3, at(11, "08:00"), at(11, "09:30"), body=body, state="CLOSED")])
        self.assertEqual(waves(data), [])

    def test_a_wave_across_midnight_keeps_the_day_it_opened(self) -> None:
        prs = [pr(5, at(10, "23:50"), at(11, "00:10")), pr(6, at(11, "00:05"), at(11, "00:30"))]
        (w,) = waves(built([], prs))
        self.assertEqual((w["title"], w["day"], w["status"]), ("Unowned · 10 Dec #1", "2026-12-10", "done"))
        self.assertEqual({ln["id"]: ln["carried"] for ln in w["lanes"]}, {"U-5": False, "U-6": True}, "U-6 on the 11th")

    def test_numbers_count_waves_per_local_day_whatever_the_offset(self) -> None:
        now = datetime(2026, 12, 11, 12, 0, tzinfo=timezone(timedelta(hours=9)))
        prs = [
            pr(1, "2026-12-10T13:00:00Z", "2026-12-10T14:00:00Z"),  # why: 22:00 on 12-10 there
            pr(2, "2026-12-10T21:00:00Z", "2026-12-10T22:30:00Z"),  # why: 06:00 on 12-11 there
            pr(3, "2026-12-11T00:00:00Z"),  # why: 09:00 on 12-11 there
        ]
        titles = [w["title"] for w in waves(built([], prs, now))]
        self.assertEqual(titles, ["Unowned · 10 Dec #1", "Unowned · 11 Dec #1", "Unowned · 11 Dec #2"])

    def test_events_go_to_the_wave_of_their_lane_else_the_wave_they_fall_in(self) -> None:
        def note(hhmm: str, **kw: Any) -> dict[str, Any]:
            return {"at": at(11, hhmm), "kind": "note", "project": unowned.ID, "text": hhmm} | kw

        evs = [note("08:30", lane="U-1"), note("08:45"), note("09:45"), note("10:30", lane="U-2"), note("10:40")]
        one, two = waves(built(evs, [pr(1, at(11, "08:00"), at(11, "09:00")), pr(2, at(11, "10:00"))]))
        self.assertEqual([e["text"] for e in one["timeline"]], ["08:30", "08:45"])
        self.assertEqual([e["text"] for e in two["timeline"]], ["10:30", "10:40"], "09:45 fell between waves")

    def test_a_live_worktree_with_no_pr_keeps_the_wave_open(self) -> None:
        tree = unowned.Tree("agent-a1", "worktree-agent-a1", at(10, "15:00"))
        (w,) = waves(built([], [], trees=[tree]))
        self.assertEqual((w["title"], w["status"], lanes(w)), ("Unowned · 10 Dec #1", "running", [("U-agent-a1", "running")]))  # fmt: skip
        fresh = running(built([], [], trees=[unowned.Tree("agent-a2", "worktree-agent-a2")]))
        assert fresh is not None
        self.assertEqual(fresh["day"], "2026-12-11", "a blank start opens the wave now")

    def test_an_open_lane_older_than_the_stale_days_no_longer_holds_its_wave_open(self) -> None:
        old = unowned.Tree("agent-old", "worktree-agent-old", at(8, "15:00"))
        data = built([], [pr(1, at(11, "08:00"), at(11, "09:00"))], trees=[old])
        one, two = waves(data)
        self.assertEqual((one["status"], lanes(one)), ("done", [("U-agent-old", "running")]))
        self.assertTrue(same_time(one["ended"], at(8, "15:00")))
        self.assertEqual((two["status"], lanes(two)), ("done", [("U-1", "merged")]))
        self.assertIsNone(running(data))
        edge = unowned.Tree("agent-edge", "worktree-agent-edge", at(9, "15:00"))
        self.assertIsNotNone(running(built([], [], trees=[edge])), "exactly STALE_DAYS old still counts")

    def test_a_live_worktree_or_open_pr_with_recent_activity_keeps_the_wave_open(self) -> None:
        busy = unowned.Tree("agent-busy", "worktree-agent-busy", at(8, "15:00"), at(11, "08:00"))
        self.assertIsNotNone(running(built([], [], trees=[busy])), "recent commits keep a worktree alive")
        quiet = pr(4, at(8, "08:00"), updatedAt=at(11, "07:00"))
        self.assertIsNotNone(running(built([], [quiet])), "an open PR updated on GitHub is alive")
        idle = pr(5, at(8, "08:00"), updatedAt=at(8, "09:00"))
        self.assertIsNone(running(built([], [idle])), "no sign of life for STALE_DAYS goes stale")

    def test_a_merged_lane_with_a_live_worktree_is_not_relabelled(self) -> None:
        done = {"at": at(11, "09:30"), "kind": "lane", "project": unowned.ID, "lane": "U-1", "status": "done",
                "branch": "agent/claude/b1", "text": "x"}  # fmt: skip
        tree = unowned.Tree("b1", "agent/claude/b1", at(11, "07:50"), at(11, "09:40"))
        (w,) = waves(built([done], [pr(1, at(11, "08:00"), at(11, "09:00"))], trees=[tree]))
        self.assertEqual(lanes(w), [("U-1", "done")])

    def test_a_done_lane_whose_pr_merged_reads_merged(self) -> None:
        done = {"at": at(11, "09:30"), "kind": "lane", "project": unowned.ID, "lane": "U-1", "status": "done",
                "branch": "agent/claude/b1", "text": "removed b1"}  # fmt: skip
        (w,) = waves(built([done], [pr(1, at(11, "08:00"), at(11, "09:00"))]))
        self.assertEqual(lanes(w), [("U-1", "merged")])
        (w,) = waves(built([done], [pr(1, at(11, "08:00"), at(11, "09:00"), state="CLOSED")]))
        self.assertEqual(lanes(w), [("U-1", "done")], "closed unmerged stays done")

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
                self.assertIsNone(running(data))
                (p,) = [x for x in data["projects"] if x["id"] == "p"]
                self.assertEqual([(ln["id"], ln["prs"]) for ln in p["lanes"]], [("B1", [7])])


class WorkPage(unittest.TestCase):
    def node(self, script: str) -> Any:
        stub = "global.window={};global.Portal={esc:String,short:String,hm:String,ms:Date.parse,when:String,REPO:'',out:()=>''};"
        code = stub + "".join((SITE / f).read_text() + ";" for f in ("projects.js", "gantt.js")) + script
        return json.loads(subprocess.run(["node", "-e", code], capture_output=True, text=True, check=True).stdout)

    @unittest.skipUnless(shutil.which("node"), "node not installed")
    def test_a_closed_wave_leaves_the_projects_list_and_the_gantt(self) -> None:
        data = built([], [pr(1, at(11, "08:00"), at(11, "09:00")), pr(2, at(11, "10:00"))])
        data["projects"].append({"id": "p", "title": "P", "status": "done", "lanes": [], "timeline": []})
        got = self.node(
            f"const D={json.dumps(data)};"
            "console.log(JSON.stringify({listed:D.projects.filter(window.Work.listed).map(p=>p.id),"
            "gantt:window.Gantt.rows(D,Date.parse(D.built)).filter(r=>r.t==='head').map(r=>r.p.id)}))"
        )
        self.assertEqual(got, {"listed": ["unowned-2026-12-11-2", "p"], "gantt": ["unowned-2026-12-11-2"]})
        html = (SITE / "index.html").read_text()
        self.assertIn("D.projects.filter(Work.listed)", html, "the Projects list reads Work.listed")

    def test_a_closed_wave_stays_for_the_activity_tab_and_its_own_page(self) -> None:
        evs = [{"at": at(11, "08:30"), "kind": "note", "project": unowned.ID, "lane": "U-1", "text": "reviewed"}]
        data = built(evs, [pr(1, at(11, "08:00"), at(11, "09:00")), pr(2, at(11, "10:00"))])
        (closed,) = [p for p in data["projects"] if p["id"] == "unowned-2026-12-11-1"]
        self.assertEqual((closed["status"], lanes(closed)), ("done", [("U-1", "merged")]))
        self.assertEqual([e["text"] for e in closed["timeline"]], ["reviewed"], "the Activity milestones read it")

    def test_closed_waves_keep_their_merges_in_the_clean_merge_counts(self) -> None:
        prs = [pr(1, at(11, "08:00"), at(11, "09:00")), pr(2, at(11, "10:00"), at(11, "11:00")), pr(3, at(11, "12:00"))]
        merged = [p for p in prs if p["state"] == "MERGED"]
        data = built([], prs, flow=work.Flow(merged, [], [], {}))
        self.assertTrue(all(w["status"] == "done" for w in waves(data)[:2]))
        self.assertEqual(sorted(m["number"] for m in data["merged"]), [1, 2])
        self.assertEqual(data["merged_today"], 2)
        today = data["friction"]["days"][-1]
        self.assertEqual((today["day"], today["merges"], today["clean"]), ("2026-12-11", 2, 2))


class DependabotWaves(unittest.TestCase):
    def test_dependabot_prs_make_waves_the_same_way(self) -> None:
        batch = {"kind": "lane", "project": "dependabot", "lane": "weekly", "text": "batch"}
        evs = [{"at": at(11, "08:30"), "status": "review"} | batch, {"at": at(11, "10:45"), "status": "review"} | batch]
        prs = [dep(1, at(11, "08:00"), at(11, "09:00")), dep(2, at(11, "10:00")), dep(3, at(11, "10:30"))]
        data = built(evs, prs)
        one, two = waves(data, "dependabot")
        self.assertEqual((one["id"], one["title"], one["status"]), ("dependabot-2026-12-11-1", "Dependabot · 11 Dec #1", "done"))  # fmt: skip
        self.assertEqual([(ln["id"], ln["status"], ln["prs"]) for ln in one["lanes"]], [("weekly", "merged", [1])])
        self.assertEqual((two["title"], two["status"]), ("Dependabot · 11 Dec #2", "running"))
        self.assertEqual([(ln["status"], ln["prs"]) for ln in two["lanes"]], [("review", [2, 3])])
        self.assertEqual(([e["at"] for e in one["timeline"]], [e["at"] for e in two["timeline"]]), ([at(11, "08:30")], [at(11, "10:45")]))  # fmt: skip
        self.assertEqual(data["unowned"], [])

    def test_a_batch_event_from_before_the_open_wave_leaves_it_queued_for_monday(self) -> None:
        evs = [{"at": at(11, "08:30"), "kind": "lane", "project": "dependabot", "lane": "weekly", "status": "review"}]
        (w,) = waves(built(evs, [dep(2, at(11, "10:00"))]), "dependabot")
        (ln,) = w["lanes"]
        due = close_rules.next_batch(NOW)  # why: 09:00 on the build's local clock, New York's or CI's UTC
        self.assertEqual((ln["status"], ln["eta_at"]), ("queued", due.isoformat(timespec="seconds")))
        self.assertEqual(w["timeline"], [], "08:30 fell before the wave")

    def test_no_dependabot_pr_is_no_wave(self) -> None:
        evs = [{"at": at(11, "08:00"), "kind": "lane", "project": "dependabot", "lane": "weekly", "status": "blocked"}]
        data = built(evs, [])
        self.assertEqual([p["id"] for p in data["projects"]], [])


class Unchanged(unittest.TestCase):
    def test_the_worktree_list_stamps_each_folder_with_its_time(self) -> None:
        porcelain = "worktree /repo\nHEAD 1\nbranch refs/heads/main\n\nworktree /w/agent-a1\nHEAD 2\nbranch refs/heads/worktree-agent-a1\n"
        got = unowned.parse_trees(porcelain, lambda path: f"t:{path}")
        self.assertEqual(got, [unowned.Tree("agent-a1", "worktree-agent-a1", "t:/w/agent-a1")])
        with tempfile.TemporaryDirectory() as d:
            self.assertIsNotNone(unowned.when(unowned.born(d)))
            self.assertEqual(unowned.born(f"{d}/gone"), "")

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
        w = running(built([], [opened]))
        assert w is not None
        self.assertEqual((w["title"], lanes(w)), ("Unowned · 10 Dec #1", [("U-5", "review")]))

    @unittest.skipUnless(shutil.which("node"), "node not installed")
    def test_the_portal_names_the_day_a_carried_lane_started(self) -> None:
        js = (SITE / "projects.js").read_text()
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
