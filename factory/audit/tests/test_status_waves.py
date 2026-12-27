"""Lane F31 of wiki/projects/process-followups.md: Dependabot work as waves, and what leaves the "Other" project."""

from __future__ import annotations

import json
import shutil
import subprocess
import sys
import unittest
from datetime import datetime, timedelta, timezone
from pathlib import Path
from typing import Any

sys.path[:0] = [
    str(p / "tools/hartlib/src") for p in Path(__file__).resolve().parents if (p / "tools/hartlib/src").is_dir()
][:1] or sys.exit(f"no tools/hartlib/src above {__file__}")
import hartlib.root  # noqa: E402

ROOT = hartlib.root.REPO_ROOT
hartlib.root.use("factory/status", "factory/agent", "factory/repo", "factory/audit/tests")
import unowned  # noqa: E402
import work  # noqa: E402
from test_status_job_lanes import setUpModule  # noqa: E402, F401  # why: fixes the time zone

TZ = timezone(timedelta(hours=-5))
NOW = datetime(2026, 12, 11, 15, 0, tzinfo=TZ)
SITE = ROOT / "factory/status/site/work"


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
    logs = work.Logs(evs, prs, more.pop("pages", {}), [], flow=more.pop("flow", None))
    return work.build(logs, now, name_check=lambda _t: None)


def waves(data: dict[str, Any], kind: str = "dependabot") -> list[dict[str, Any]]:
    return sorted((p for p in data["projects"] if p.get("wave") == kind), key=lambda p: p["started"])


def same_time(a: str, b: str) -> bool:
    return datetime.fromisoformat(a) == datetime.fromisoformat(b)


class Other(unittest.TestCase):
    PAGES = {"p": "# P\n\nStatus: active\n"}
    BODY = "Lane B1 of wiki/projects/p.md\n\nx"

    def test_a_closed_pr_alone_starts_no_row_of_the_page_it_names(self) -> None:
        data = built([], [pr(3, at(11, "08:00"), at(11, "09:30"), body=self.BODY, state="CLOSED")], pages=self.PAGES)
        got = {p["id"]: [(ln["id"], ln["status"]) for ln in p["lanes"]] for p in data["projects"]}
        self.assertEqual(got, {"p": [], unowned.ID: [("U-3", "done")]})

    def test_a_body_edited_to_a_page_lane_leaves_unowned(self) -> None:
        cases = {
            "review note with no branch": {"kind": "note", "lane": "U-7", "eta": "13:00", "text": "r"},
            "worktree event on its branch": {"kind": "worktree", "lane": "U-b7", "branch": "agent/claude/b7"},
        }
        for name, ev in cases.items():
            with self.subTest(name):
                evs = [{"at": at(11, "08:00"), "project": unowned.ID} | ev]
                data = built(evs, [pr(7, at(11, "08:30"), body=self.BODY)], pages=self.PAGES)
                (p,) = data["projects"]
                self.assertEqual([(ln["id"], ln["prs"]) for ln in p["lanes"]], [("B1", [7])])
                self.assertEqual((p["id"], p["timeline"]), ("p", evs), "the event moves to the page's project")


class WorkPage(unittest.TestCase):
    PRS = [dep(1, at(11, "08:00"), at(11, "09:00")), dep(2, at(11, "10:00"))]

    def node(self, script: str) -> Any:
        stub = "global.window={};global.Portal={esc:String,short:String,hm:String,ms:Date.parse,when:String,REPO:'',out:()=>''};"
        code = stub + "".join((SITE / f).read_text() + ";" for f in ("projects.js", "gantt.js")) + script
        return json.loads(subprocess.run(["node", "-e", code], capture_output=True, text=True, check=True).stdout)

    @unittest.skipUnless(shutil.which("node"), "node not installed")
    def test_a_closed_wave_leaves_the_projects_list_and_the_gantt(self) -> None:
        data = built([], self.PRS)
        data["projects"].append({"id": "p", "title": "P", "status": "done", "lanes": [], "timeline": []})
        got = self.node(
            f"const D={json.dumps(data)};"
            "console.log(JSON.stringify({listed:D.projects.filter(window.Work.listed).map(p=>p.id),"
            "gantt:window.Gantt.rows(D,Date.parse(D.built)).filter(r=>r.t==='head').map(r=>r.p.id)}))"
        )
        self.assertEqual(got, {"listed": ["dependabot-2026-12-11-2", "p"], "gantt": ["dependabot-2026-12-11-2"]})
        html = (SITE / "index.html").read_text()
        self.assertIn("D.projects.filter(Work.listed)", html, "the Projects list reads Work.listed")

    def test_closed_waves_keep_their_merges_in_the_merge_counts(self) -> None:
        prs = [
            dep(1, at(11, "08:00"), at(11, "09:00")),
            dep(2, at(11, "10:00"), at(11, "11:00")),
            dep(3, at(11, "12:00")),
        ]
        data = built([], prs, flow=work.Flow([p for p in prs if p["state"] == "MERGED"]))
        closed = [w["id"] for w in waves(data) if w["status"] == "done"]
        self.assertEqual(closed, ["dependabot-2026-12-11-1", "dependabot-2026-12-11-2"])
        self.assertEqual(sorted(m["number"] for m in data["merged"]), [1, 2])
        self.assertEqual(data["merged_today"], 2)

    @unittest.skipUnless(shutil.which("node"), "node not installed")
    def test_the_portal_names_the_day_a_carried_lane_started(self) -> None:
        lane = {"id": "U-5", "status": "review", "prs": [5], "eta": "", "updated": "", "what": "w", "text": ""}
        p = {"lanes": [lane | {"carried": True, "started": at(10, "23:50")}, lane | {"id": "U-6"}]}
        script = f"const p={json.dumps(p)};console.log(JSON.stringify([window.Work.lanesTable(p),window.Work.openTable(p,'')]))"
        for html in self.node(script):
            self.assertEqual(html.count("from 2026-12-10"), 1, html)


class DependabotWaves(unittest.TestCase):
    PRS = [dep(1, at(11, "08:00"), at(11, "09:00")), dep(2, at(11, "10:00")), dep(3, at(11, "10:30"))]

    def test_dependabot_prs_make_waves(self) -> None:
        data = built([], self.PRS)
        one, two = waves(data)
        self.assertEqual((one["id"], one["title"], one["status"]), ("dependabot-2026-12-11-1", "Dependabot · 11 Dec #1", "done"))  # fmt: skip
        self.assertEqual([(ln["id"], ln["status"], ln["prs"]) for ln in one["lanes"]], [("weekly", "merged", [1])])
        self.assertEqual((two["title"], two["status"]), ("Dependabot · 11 Dec #2", "running"))
        self.assertEqual([(ln["status"], ln["prs"]) for ln in two["lanes"]], [("queued", [2, 3])])
        self.assertEqual(data["unowned"], [])

    def test_a_wave_runs_while_any_of_its_prs_is_open(self) -> None:
        (w,) = waves(built([], [dep(1, at(11, "08:00"), at(11, "10:00")), dep(2, at(11, "09:00"))]))
        self.assertEqual((w["status"], w["ended"], w["lanes"][0]["prs"]), ("running", "", [1, 2]))

    def test_prs_listed_newest_first_make_the_same_waves(self) -> None:
        got = [(w["title"], w["lanes"][0]["prs"]) for w in waves(built([], self.PRS[::-1]))]
        self.assertEqual(got, [("Dependabot · 11 Dec #1", [1]), ("Dependabot · 11 Dec #2", [2, 3])])

    def test_a_pr_with_no_time_joins_no_wave_and_does_not_stop_the_build(self) -> None:
        self.assertEqual([unowned.when(ts) for ts in ("", "soon", None)], [None] * 3)  # type: ignore[arg-type]
        self.assertEqual(waves(built([], [dep(1, ""), dep(2, "", at(11, "09:00")), pr(3, "")])), [])

    def test_a_wave_keeps_the_day_it_opened_and_ends_when_its_last_pr_closed(self) -> None:
        prs = [
            dep(5, at(10, "23:50"), at(11, "00:10")),
            dep(6, at(11, "00:05"), at(11, "00:30"), "CLOSED"),
            dep(7, at(11, "09:00"), at(11, "09:30"), "CLOSED"),
        ]
        one, two = waves(built([], prs))
        self.assertEqual((one["title"], one["day"], one["status"]), ("Dependabot · 10 Dec #1", "2026-12-10", "done"))
        self.assertTrue(same_time(one["ended"], at(11, "00:30")))
        self.assertEqual([(ln["status"], ln["prs"]) for ln in two["lanes"]], [("done", [7])], "closed unmerged")

    def test_numbers_count_waves_per_local_day_whatever_the_offset(self) -> None:
        now = datetime(2026, 12, 11, 12, 0, tzinfo=timezone(timedelta(hours=9)))
        prs = [
            dep(1, "2026-12-10T13:00:00Z", "2026-12-10T14:00:00Z"),  # why: 22:00 on 12-10 there
            dep(2, "2026-12-10T21:00:00Z", "2026-12-10T22:30:00Z"),  # why: 06:00 on 12-11 there
            dep(3, "2026-12-11T00:00:00Z"),  # why: 09:00 on 12-11 there
        ]
        titles = [w["title"] for w in waves(built([], prs, now))]
        self.assertEqual(titles, ["Dependabot · 10 Dec #1", "Dependabot · 11 Dec #1", "Dependabot · 11 Dec #2"])

    def test_an_open_wave_is_queued_with_no_eta_whatever_a_batch_event_says(self) -> None:
        evs = [{"at": at(11, "08:30"), "kind": "lane", "project": "dependabot", "lane": "weekly", "status": "review"}]
        (w,) = waves(built(evs, [dep(2, at(11, "10:00"))]))
        (ln,) = w["lanes"]
        self.assertEqual((ln["status"], ln["eta"], ln["eta_at"]), ("queued", "", ""))

    def test_no_dependabot_pr_is_no_wave(self) -> None:
        evs = [{"at": at(11, "08:00"), "kind": "lane", "project": "dependabot", "lane": "weekly", "status": "blocked"}]
        data = built(evs, [])
        self.assertEqual([p["id"] for p in data["projects"]], [])


if __name__ == "__main__":
    unittest.main()
