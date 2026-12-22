from __future__ import annotations

import importlib.util
import json
import os
import shutil
import subprocess
import sys
import tempfile
import time
import unittest
from datetime import date, datetime, timedelta, timezone
from pathlib import Path
from typing import Any
from unittest import mock

sys.path[:0] = [
    str(p / "tools/hartlib/src") for p in Path(__file__).resolve().parents if (p / "tools/hartlib/src").is_dir()
][:1] or sys.exit(f"no tools/hartlib/src above {__file__}")
import hartlib.root  # noqa: E402

hartlib.root.use("factory/agent", "factory/repo", "factory/status")
import eta  # noqa: E402
import events  # noqa: E402
import lanes  # noqa: E402
import work  # noqa: E402

ROOT = hartlib.root.REPO_ROOT
NOW = datetime(2026, 12, 6, 12, 0).astimezone()
PAGE = "# Process reset\n\nStatus: active\nLead: hart-43, since 2026-12-06 08:00\n"
MERGED_HINT = 'a lane whose PR merged needs no ETA: start that PR body "Lane <id> of wiki/projects/process-reset.md"'
NO_CACHE = mock.patch.dict(os.environ, {"HART_LANE_PRS": str(Path(tempfile.gettempdir()) / "hart-no-lane-prs.json")})


def setUpModule() -> None:
    NO_CACHE.start()  # why: no test reads the PR list this Mac's lanes.py last saved


def tearDownModule() -> None:
    NO_CACHE.stop()


def ev(kind: str, minutes_ago: int = 10, **fields: Any) -> dict[str, Any]:
    return {"at": (NOW - timedelta(minutes=minutes_ago)).isoformat(), "kind": kind, **fields}


def note(eta_text: str, lane: str = "", minutes_ago: int = 60, project: str = "process-reset") -> dict[str, Any]:
    return ev(
        "note", minutes_ago, project=project, eta=eta_text, text=f"ETA {eta_text}", **({"lane": lane} if lane else {})
    )


class Reading(unittest.TestCase):
    def test_plus_minutes_resolve_to_a_time_and_past_midnight_to_a_date(self) -> None:
        self.assertEqual(lanes.resolve_eta("+35m", NOW), "12:35")
        self.assertEqual(lanes.resolve_eta("+30m", NOW.replace(hour=23, minute=50)), "2026-12-07 00:20")
        self.assertEqual(lanes.resolve_eta("14:00", NOW), "14:00")
        for bad in ("+m", "+35", "+35h", "-5m", "soon", "25:00"):
            with self.subTest(bad=bad), self.assertRaises(lanes.LaneError):
                lanes.resolve_eta(bad, NOW)

    def test_the_portal_reads_etas_through_lanes(self) -> None:
        at = NOW.isoformat()
        for text in ("11:30", "13:00", "Thu 14:00", "2026-12-08 09:00", "soon"):
            self.assertEqual(work.eta_at(text, at), lanes.eta_at(text, at), text)

    def test_the_portal_keeps_a_projects_own_eta_and_shows_it_only_while_ahead(self) -> None:
        evs = [{**note("11:00"), "at": NOW.isoformat()}, {**note("12:30", "P-L1"), "at": NOW.isoformat()}]
        (p,) = work.build_projects(evs, [], {})
        self.assertEqual(("11:00", lanes.eta_at("11:00", NOW.isoformat())), (p.eta, p.eta_at))
        if not shutil.which("node"):
            self.skipTest("node not installed")
        js = (ROOT / "factory/status/site/work/projects.js").read_text(encoding="utf-8")
        data = json.dumps(
            {
                "timeline": [],
                "status": "running",
                "eta_at": p.eta_at,
                "lanes": [{"status": "running", "eta_at": p.lanes[0].eta_at}],
            }
        )
        script = (
            "global.window={};global.Portal={esc:String,short:String,hm:String,ms:Date.parse,when:String,REPO:'',out:()=>''};"
            + js
            + f";const p={data};"
            + "console.log(JSON.stringify([window.Work.runSummary(p,p.eta_at).eta,"
            + f"window.Work.runSummary(p,{json.dumps(NOW.isoformat())}).eta]))"
        )
        done = subprocess.run(["node", "-e", script], capture_output=True, text=True, check=True, timeout=60)
        self.assertEqual([p.eta_at, p.lanes[0].eta_at], json.loads(done.stdout))

    def test_a_merged_or_ended_lane_has_no_open_eta(self) -> None:
        evs = [
            note("11:00", "P-L1"),
            note("11:00", "P-L2"),
            note("11:00", "P-L3"),
            note("11:00", "P-L4"),
            ev("merge", 5, pr=1, project="process-reset", lane="P-L1"),
            ev("lane", 5, project="process-reset", lane="p-l2", status="done"),
            ev("lane", 5, project="process-reset", lane="P-L3", status="merged", source="reconcile"),
        ]
        found = lanes.open_etas(evs, NOW)["process-reset"]
        self.assertEqual(["p-l4"], list(found.lanes))
        self.assertEqual({}, lanes.open_etas(evs, NOW, merged={("process-reset", "p-l4"): NOW}))

    def test_an_eta_noted_after_the_lanes_merge_ends_unless_a_pr_of_the_lane_is_open(self) -> None:
        merged_at = (NOW - timedelta(minutes=30)).isoformat()
        prs = [{"number": 9, "state": "MERGED", "merged_at": merged_at, "lane": ["process-reset", "P-L5"]}]
        evs = [note("11:00", "P-L5", minutes_ago=10)]  # why: the land workflow's note, posted after the merge
        self.assertEqual({}, lanes.open_etas(evs, NOW, eta.merged(evs, prs)))
        still = [*prs, {"number": 10, "state": "OPEN", "merged_at": "", "lane": ["process-reset", "P-L5"]}]
        found = lanes.open_etas(evs, NOW, eta.merged(evs, still))["process-reset"]
        self.assertEqual(["p-l5"], list(found.lanes), "a follow-up half with an open PR keeps its ETA")

    def test_a_review_lane_ends_once_its_pr_merged_by_its_note_or_pr_field(self) -> None:
        # why: on 2026-12-22 orient listed T3 late after #3040 merged; its notes named no PR the list ties to T3
        merge = ev("merge", 20, pr=40, project="unowned", lane="U-40")
        tied = {
            "merged note": ev("note", 5, project="unowned", lane="T3", text="merged #40"),
            "pr field": ev("note", 50, project="unowned", lane="T3", pr=40, text="review started"),
        }
        for name, link in tied.items():
            evs = [note("11:00", "T3", minutes_ago=40, project="unowned"), merge, link]
            with self.subTest(name):
                self.assertEqual({}, lanes.open_etas(evs, NOW, eta.merged(evs, [])))
                still = [{"number": 41, "state": "OPEN", "merged_at": "", "lane": ["unowned", "T3"]}]
                self.assertIn("unowned", lanes.open_etas(evs, NOW, eta.merged(evs, still)), "T3 holds open #41")
                self.assertIn("unowned", lanes.open_etas(evs[::2], NOW, eta.merged(evs[::2], [])), "#40 unread")

    def test_a_note_naming_another_lanes_merged_pr_keeps_the_eta(self) -> None:
        # why: W4, still at work with no PR, noted "W3 merged #2098"; #2098 is W3's, so W4 keeps its ETA (HK-L7)
        w4 = [
            note("11:00", "W4", minutes_ago=40),
            ev("note", 5, project="process-reset", lane="W4", text="W3 merged #2098"),
        ]
        listed = [{"number": 2098, "state": "MERGED", "merged_at": NOW.isoformat(), "lane": ["process-reset", "W3"]}]
        logged = [ev("merge", 20, pr=2098, project="process-reset", lane="W3")]
        for name, evs, prs in (("listed", w4, listed), ("merge event", [*w4, *logged], [])):
            with self.subTest(name):
                self.assertNotIn(("process-reset", "w4"), eta.merged(evs, prs))
                self.assertEqual(["w4"], list(lanes.open_etas(evs, NOW, eta.merged(evs, prs))["process-reset"].lanes))
        own = [{**listed[0], "lane": ["process-reset", "W4"]}]
        self.assertIn(("process-reset", "w4"), eta.merged(w4, own), "a note naming the lane's own PR still ends it")

    def test_a_project_lanes_note_naming_a_one_off_pr_keeps_the_eta(self) -> None:
        # why: a one-off PR carries U-<pr> of unowned; a project lane's "U-3080 merged #3080" names another lane's PR
        w4 = [
            note("11:00", "W4", minutes_ago=40),
            ev("note", 5, project="process-reset", lane="W4", text="U-3080 merged #3080"),
        ]
        listed = [{"number": 3080, "state": "MERGED", "merged_at": NOW.isoformat(), "lane": ["unowned", "U-3080"]}]
        unlined = [ev("merge", 20, pr=3080)]  # why: a make land merge with no Lane line maps to U-3080 of unowned
        for name, evs, prs in (("listed", w4, listed), ("merge event", [*w4, *unlined], [])):
            with self.subTest(name):
                self.assertNotIn(("process-reset", "w4"), eta.merged(evs, prs))
                self.assertEqual(["w4"], list(lanes.open_etas(evs, NOW, eta.merged(evs, prs))["process-reset"].lanes))

    def test_a_review_lanes_note_ends_it_when_the_listed_pr_carries_its_per_pr_row_or_parent_lane(self) -> None:
        # why: 2026-12-22, list: #3040 as U-3040, #3023 as U-audit-S1; T3 and U-audit-S1-2 noted "merged #N", still late
        at = (NOW - timedelta(minutes=20)).isoformat()
        listed = [
            {"number": 3040, "state": "MERGED", "merged_at": at, "lane": ["unowned", "U-3040"]},
            {"number": 3023, "state": "MERGED", "merged_at": at, "lane": ["unowned", "U-audit-S1"]},
        ]
        for lane, pr in (("T3", 3040), ("U-audit-S1-2", 3023)):
            evs = [
                note("11:00", lane, minutes_ago=40, project="unowned"),
                ev("note", 5, project="unowned", lane=lane, text=f"merged #{pr}"),
            ]
            with self.subTest(lane):
                self.assertEqual({}, lanes.open_etas(evs, NOW, eta.merged(evs, listed)))
        sibling = [note("11:00", "U-audit-S2", minutes_ago=40, project="unowned")]
        sibling.append(ev("note", 5, project="unowned", lane="U-audit-S2", text="S1 merged #3023"))
        self.assertIn("unowned", lanes.open_etas(sibling, NOW, eta.merged(sibling, listed)), "S1 is no parent of S2")

    def test_a_merge_with_an_unknown_lane_open_keeps_the_lane_out_of_merged(self) -> None:
        evs = [ev("merge", 5, pr=12, project="process-reset", lane="P-L1", lane_open="unknown")]
        self.assertEqual({}, eta.merged(evs, []))
        evs = [ev("merge", 5, pr=12, project="process-reset", lane="P-L1", lane_open="#13"), ev("merge", 2, pr=13)]
        self.assertIn(("process-reset", "p-l1"), eta.merged(evs, []))

    def test_a_merged_note_alone_keeps_the_eta_until_github_shows_the_lanes_pr_merged(self) -> None:
        evs = [note("11:00", "P-L3"), ev("note", 5, project="process-reset", lane="P-L3", text="part 1 merged #9")]
        self.assertEqual(["p-l3"], list(lanes.open_etas(evs, NOW)["process-reset"].lanes))

    def test_a_merge_that_leaves_the_lane_another_open_pr_keeps_its_eta(self) -> None:
        for still in ("#13", "unknown"):
            evs = [note("13:00", "P-L1"), ev("merge", 5, pr=12, project="process-reset", lane="P-L1", lane_open=still)]
            with self.subTest(lane_open=still):
                self.assertEqual(["p-l1"], list(lanes.open_etas(evs, NOW)["process-reset"].lanes))

    def test_a_merge_with_no_lane_ends_the_unowned_review_lane_of_that_pr(self) -> None:
        evs = [note("11:00", "U-1990", project="unowned"), note("11:00", "U-7", project="unowned")]
        self.assertEqual(["u-1990", "u-7"], sorted(lanes.open_etas(evs, NOW)["unowned"].lanes))
        merged = lanes.open_etas([*evs, ev("merge", 5, pr=1990)], NOW)["unowned"]
        self.assertEqual(["u-7"], list(merged.lanes))
        self.assertEqual(("unowned", "U-1990"), events.eta_lane({"kind": "merge", "pr": 1990}))
        self.assertEqual(("", ""), events.eta_lane({"kind": "land", "pr": 1990}))

    def test_an_eta_older_than_a_day_is_not_read(self) -> None:
        self.assertEqual({}, lanes.open_etas([note("11:00", "P-L1", minutes_ago=25 * 60)], NOW))

    def test_the_project_shows_its_own_eta_while_ahead_else_the_latest_lane(self) -> None:
        found = lanes.open_etas([note("13:00"), note("12:30", "P-L1"), note("11:00", "P-L2")], NOW)["process-reset"]
        self.assertEqual("13:00", found.shown(NOW).eta)
        self.assertEqual(["P-L2"], [e.lane for e in found.late(NOW)])
        found = lanes.open_etas([note("11:00"), note("12:30", "P-L1")], NOW)["process-reset"]
        self.assertEqual(("P-L1", "12:30"), (found.shown(NOW).lane, found.shown(NOW).eta))
        self.assertEqual([], found.late(NOW))
        found = lanes.open_etas([note("11:00"), note("11:30", "P-L1")], NOW)["process-reset"]
        self.assertEqual([("", "11:30"), ("P-L1", "11:30")], [(e.lane, e.eta) for e in found.late(NOW)])

    def test_the_late_line_names_the_command_that_moves_it_on(self) -> None:
        def line(*evs: dict[str, Any]) -> str:
            return lanes.late_line(lanes.open_etas(list(evs), NOW)["process-reset"], NOW)

        self.assertEqual(
            line(note("11:00")),
            'process-reset: ETA passed (project 11:00); make note PROJECT=process-reset ETA=+30m TEXT="..."',
        )
        self.assertIn('make note PROJECT=process-reset LANE=P-L1 ETA=+30m TEXT="..."', line(note("11:00", "P-L1")))
        self.assertIn(
            'make note PROJECT=process-reset LANE="P-L1 P-L2" ETA=+30m',
            line(note("11:00", "P-L1"), note("11:15", "P-L2")),
        )
        self.assertEqual("", line(note("13:00", "P-L1")))

    def test_the_late_line_lists_a_lane_once_and_never_the_project_for_a_lanes_eta(self) -> None:
        found = lanes.open_etas([note("11:00"), note("11:30", "P-L1")], NOW)["process-reset"]
        self.assertEqual(
            'process-reset: ETA passed (P-L1 11:30); make note PROJECT=process-reset LANE=P-L1 ETA=+30m TEXT="..."; '
            + MERGED_HINT,
            lanes.late_line(found, NOW),
        )
        alone = lanes.late_line(lanes.open_etas([note("11:00")], NOW)["process-reset"], NOW)
        self.assertNotIn("LANE", alone)
        self.assertNotIn("merged", alone)

    def test_a_takeover_ends_the_last_coordinators_project_eta(self) -> None:
        handed = [note("11:00", minutes_ago=200), ev("coordinator", 100, project="process-reset", name="hart-26")]
        self.assertEqual({}, lanes.open_etas(handed, NOW))
        self.assertEqual([], eta.late_lines(NOW, handed))
        found = lanes.open_etas([*handed, note("11:45", minutes_ago=20)], NOW)["process-reset"]
        self.assertEqual("11:45", found.own.eta if found.own else "")
        kept = lanes.open_etas([note("11:00", "P-L1"), *handed], NOW)["process-reset"]
        self.assertEqual(["p-l1"], list(kept.lanes))
        other = [note("11:00"), ev("coordinator", 5, project="slim-down", name="hart-26")]
        self.assertIn("process-reset", lanes.open_etas(other, NOW))

    def test_p_l44_a_merged_pr_with_the_brief_lane_line_ends_the_lane(self) -> None:
        # why: 2026-12-06, #1781 merged 16:49 and P-L44's 17:01 ETA stood until a hand-written note
        evs = [
            ev("note", 230, project="process-reset", lane="P-L44", eta="11:01", text="#1781 reviewed, landing"),
            ev("merge", 210, pr=1781, text="merged b0d4792, main green"),
            ev("note", 208, project="process-reset", lane="P-L44", text="merged"),
        ]
        body = "Lane: process-reset P-L44\n\n## Why\n"
        pr = {"number": 1781, "state": "MERGED", "body": body, "mergedAt": "2026-12-06T21:45:00Z"}
        self.assertEqual([], eta.late_lines(NOW, evs, lanes.lane_prs([pr])))
        unnamed = {**pr, "body": "Lane: P-L44\n\n## Why\n"}
        (line,) = eta.late_lines(NOW, evs, lanes.lane_prs([unnamed]))
        self.assertIn(MERGED_HINT, line)


class Posting(unittest.TestCase):
    def setUp(self) -> None:
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.folder = Path(tmp.name)
        env = mock.patch.dict(os.environ, {"HART_EVENTS_DIR": str(self.folder), "HART_STEP_TIMINGS_LOG": ""})
        env.start()
        self.addCleanup(env.stop)

    def logged(self) -> list[dict[str, Any]]:
        return list(events.read(date.min, self.folder))

    def test_an_eta_for_several_lanes_needs_a_project(self) -> None:
        with self.assertRaisesRegex(lanes.LaneError, "ETA needs PROJECT"):
            lanes.post_note(lanes.Note("", "", "P-L1 P-L2", "23:30"))
        self.assertEqual([], self.logged())

    def test_a_lane_that_is_not_a_lane_id_is_refused(self) -> None:
        with self.assertRaisesRegex(lanes.LaneError, "is not a lane id"):
            lanes.post_note(lanes.Note("build started", "process-reset", "P;L1"))
        self.assertEqual([], self.logged())

    def test_make_note_resolves_plus_minutes_and_checks_before_writing(self) -> None:
        with mock.patch.object(events, "now", return_value=NOW):
            self.assertEqual(
                lanes.post_note(lanes.Note("eta", "process-reset", "P-L1", "+35m")),
                ["noted process-reset P-L1: ETA 12:35"],
            )
        self.assertEqual(
            [("process-reset", "P-L1", "12:35")], [(e["project"], e["lane"], e["eta"]) for e in self.logged()]
        )
        for args in (("x", "no-such-project", "", "12:00"), ("x", "process-reset", "", "soon")):
            with self.subTest(args=args), self.assertRaises(lanes.LaneError):
                lanes.post_note(lanes.Note(*args))
        self.assertEqual(1, len(self.logged()))
        self.assertEqual([], lanes.post_note(lanes.Note("blocked on x", blocker="x")))
        self.assertEqual("x", self.logged()[-1]["blocker"])

    def test_make_note_logs_what_and_leaves_it_out_when_empty(self) -> None:
        with mock.patch.object(events, "now", return_value=NOW):
            self.assertEqual(0, lanes.main(["note", "build started", "--project", "process-reset", "--lane", "P-L1",
                                            "--eta", "+50m", "--what", " Lane descriptions. "]))  # fmt: skip
            lanes.post_note(lanes.Note("later", "process-reset", "P-L1", "+20m"))
        self.assertEqual(["Lane descriptions.", None], [e.get("what") for e in self.logged()])

    def test_make_note_refuses_an_eta_with_no_project_and_writes_nothing(self) -> None:
        for lane in ("", "P-L1"):
            with self.subTest(lane=lane), self.assertRaisesRegex(lanes.LaneError, "ETA needs PROJECT="):
                lanes.post_note(lanes.Note("eta", "", lane, "+30m"))
        self.assertEqual([], self.logged())
        self.assertEqual(2, lanes.main(["note", "eta", "--eta", "+30m"]))

    def test_make_lanes_takes_plus_minutes(self) -> None:
        with mock.patch.object(events, "now", return_value=NOW):
            self.assertEqual(["process-reset P-L1: ETA 12:10"], lanes.post_etas("process-reset", ["P-L1"], "+10m"))


class Gate(Posting):
    LANE = ("process-reset", "P-L1")

    def write(self, *evs: dict[str, Any]) -> None:
        for e in evs:
            fields = {k: v for k, v in e.items() if k not in ("at", "kind", "text")}
            events.append(
                e["kind"], e.get("text", ""), at=datetime.fromisoformat(e["at"]), folder=self.folder, **fields
            )

    def test_a_passed_lane_eta_moves_forward_and_the_portal_shows_the_new_one(self) -> None:
        self.write(note("11:00", "P-L1"))
        self.assertEqual(["process-reset P-L1: ETA moved 11:00 -> 12:30"], eta.gate(self.LANE, "", NOW, self.folder))
        moved = self.logged()[-1]
        self.assertEqual(("P-L1", "12:30", eta.SOURCE), (moved["lane"], moved["eta"], moved["source"]))
        (p,) = work.build_projects(self.logged(), [], {})
        self.assertEqual("12:30", p.lanes[0].eta)
        self.assertEqual([], eta.gate(self.LANE, "", NOW + timedelta(minutes=1), self.folder))

    def test_a_passed_project_eta_moves_by_the_typical_time_left(self) -> None:
        self.write(note("11:00"))
        line = eta.gate(("process-reset", "P-L7"), "", NOW, self.folder, left=timedelta(minutes=81))
        self.assertEqual(["process-reset: ETA moved 11:00 -> 13:21"], line)
        self.assertEqual(("", "13:21"), (self.logged()[-1].get("lane", ""), self.logged()[-1]["eta"]))

    def test_a_project_showing_this_lanes_eta_moves_only_the_lane(self) -> None:
        self.write(note("10:30"), note("11:00", "P-L1"))
        self.assertEqual(["process-reset P-L1: ETA moved 11:00 -> 12:30"], eta.gate(self.LANE, "", NOW, self.folder))
        self.assertEqual([], eta.gate(self.LANE, "", NOW, self.folder))

    def test_a_project_showing_another_lanes_passed_eta_gets_its_own_and_one_line(self) -> None:
        self.write(note("10:30"), note("11:30", "P-L2"), note("11:00", "P-L1"))
        line = eta.gate(self.LANE, "", NOW, self.folder)
        self.assertEqual(
            ["process-reset: ETA moved 11:30 -> 12:30; process-reset P-L1: ETA moved 11:00 -> 12:30"], line
        )
        self.assertEqual(["", "P-L1"], [e.get("lane", "") for e in self.logged()[-2:]])

    def test_a_log_it_cannot_write_says_so_and_goes_on(self) -> None:
        self.write(note("11:00", "P-L1"))
        with mock.patch.object(events, "append", side_effect=OSError("disk full")):
            line = eta.gate(self.LANE, "", NOW, self.folder)
        self.assertEqual(
            ["process-reset P-L1: ETA 11:00 has passed and was not moved (disk full); the command goes on"], line
        )

    def test_another_lanes_passed_eta_or_no_eta_at_all_is_not_refused(self) -> None:
        self.write(note("11:00", "P-L2"), note("13:00", "P-L3"))
        self.assertEqual([], eta.gate(self.LANE, "", NOW))
        self.assertEqual([], eta.gate(("other", "O-L1"), "", NOW))
        self.assertEqual([], eta.gate(None, "", NOW))

    def test_eta_on_the_same_command_posts_it_and_nothing_moves(self) -> None:
        self.write(note("11:00"), note("11:00", "P-L1"))
        self.assertEqual(["process-reset P-L1: ETA 12:35 posted"], eta.gate(self.LANE, "+35m", NOW))
        self.assertEqual([], eta.gate(self.LANE, "", NOW + timedelta(minutes=1)))
        self.assertEqual(("P-L1", "12:35"), (self.logged()[-1]["lane"], self.logged()[-1]["eta"]))

    def test_an_eta_not_ahead_refuses_and_writes_nothing(self) -> None:
        self.write(note("11:00", "P-L1"))
        for given in ("+0m", "11:30", "09:17", "2026-12-06 11:59"):
            with self.subTest(eta=given), self.assertRaisesRegex(eta.EtaError, "nothing was done"):
                eta.gate(self.LANE, given, NOW)
        self.assertEqual(1, len(self.logged()))
        for given in ("+1m", "23:59", "Thu 09:00", "2026-12-08 09:00"):
            with self.subTest(eta=given):
                self.assertEqual(1, len(eta.gate(self.LANE, given, NOW)))
        self.assertEqual("2026-12-06 12:20", eta.resolve("+20m", NOW, dated=True))

    def test_the_gates_eta_note_keeps_a_lanes_blocker_on_the_portal(self) -> None:
        self.write({**ev("note", 30, project="process-reset", lane="P-L1", text="blocked", blocker="owner")})
        eta.gate(self.LANE, "+30m", NOW)
        (p,) = work.build_projects(self.logged(), [], {})
        self.assertEqual(("blocked", "owner", "12:30"), (p.lanes[0].status, p.lanes[0].blocker, p.lanes[0].eta))

    def test_a_bad_eta_stops_and_writes_nothing(self) -> None:
        with self.assertRaises(eta.EtaError):
            eta.gate(self.LANE, "soon", NOW)
        self.assertEqual([], self.logged())
        self.assertEqual(["ETA 12:30 not posted: the PR body has no Lane line"], eta.gate(None, "12:30", NOW))

    def test_make_ready_moves_a_passed_lane_eta_and_goes_on(self) -> None:
        req = mock.Mock(
            files=(), msg="t", title="t", body="Lane P-L1 of wiki/projects/process-reset.md\n", branch="",
            topic="p-l1", remote=False, notes=("/tmp/b.md", ""), replace_body=False, new_pr=False, pr=0, eta="",
        )  # fmt: skip
        self.write(note("11:00", "P-L1"))
        said: list[str] = []
        with mock.patch.object(events, "now", return_value=NOW):
            eta.ready_gate(req, None, said.append)
        self.assertEqual(["process-reset P-L1: ETA moved 11:00 -> 12:30"], said)
        self.assertEqual("12:30", self.logged()[-1]["eta"])

    def test_make_ready_warns_about_a_bad_eta_and_goes_on(self) -> None:
        req = mock.Mock(body="Lane P-L1 of wiki/projects/process-reset.md\n", eta="soon", replace_body=False)
        said: list[str] = []
        eta.ready_gate(req, None, said.append)
        self.assertEqual(1, len(said))
        self.assertIn("make ready warning: ETA 'soon' is not HH:MM", said[0])
        self.assertIn("make ready goes on", said[0])

    def test_the_typical_time_left_comes_from_past_land_and_ready_runs(self) -> None:
        log = self.folder / "timings.tsv"
        self.assertEqual(eta.MOVE_BY, eta.typical_left("land", log))
        rows = [
            "t\twait\tland-queue\t600\tok", "t\twait\tland-ci\t1200\tok", "t\twait\tland-ci\t1800\tok",
            "t\twait\tland-ci\t9999\tfail", "t\tready\tchecks\t1230\tok", "t\tready\tpr\t60\tok",
        ]  # fmt: skip
        log.write_text("\n".join(rows) + "\n", encoding="utf-8")
        self.assertEqual(timedelta(minutes=35), eta.typical_left("land", log))
        self.assertEqual(timedelta(minutes=57), eta.typical_left("ready", log))
        rare = [*rows, "t\tready\tchecks\t1230\tok", "t\tready\tpr\t60\tok", "t\tready\tchecks\t1230\tok"]
        log.write_text("\n".join([*rare, "t\tready\tremote\t1800\tok"]) + "\n", encoding="utf-8")
        self.assertEqual(timedelta(minutes=57), eta.typical_left("ready", log))  # why: remote ran in 1 of 3 runs
        log.write_text("t\twait\tland-ci\t20\tok\n", encoding="utf-8")
        self.assertEqual(eta.MOVE_MIN, eta.typical_left("land", log))

    def test_ready_warns_about_a_lane_line_with_no_project_and_goes_on(self) -> None:
        for body in ("Lane: P-L44\n\n## Why\n", "Lane P-L1 of the process reset\n"):
            req = mock.Mock(
                files=(), msg="t", title="t", body=body, branch="", topic="p-l1", remote=False,
                notes=("/tmp/b.md", ""), replace_body=False, new_pr=False, pr=0, eta="",
            )  # fmt: skip
            said: list[str] = []
            with self.subTest(body=body):
                eta.ready_gate(req, None, said.append)
                self.assertIn("names no project page", said[0])
                self.assertIn("make ready goes on", said[0])
        self.assertEqual([], self.logged())

    def test_a_lane_line_problem_is_only_an_unread_lane_line(self) -> None:
        for body in (
            "Lane P-L1 of wiki/projects/process-reset.md\n",
            "Lane: process-reset P-L47\n",
            "Lanes for the portal\n",
            "Fixes a bug.\n\nLane: P-L1\n",
            "",
            "Lane briefs now give each lane its own scratch folder\n",  # why: the first line of merged #1424
            "Lane-based routing fix\n",
            "Lane changes of the plan\n",
            "Lane G7 of wiki/projects/data-phase2.md\n",
        ):
            self.assertEqual("", eta.lane_line_problem(body), body)
        self.assertIn("names no project page", eta.lane_line_problem("Lane G7 tests fixed\n"))
        self.assertIn("'Lane U-fix-forward tests'", eta.lane_line_problem("Lane U-fix-forward tests\n"))
        self.assertEqual("", eta.lane_line_problem("Lane U-fix-forward of wiki/projects/unowned.md\n"))
        self.assertIn("'Lane: P-L44'", eta.lane_line_problem("  Lane: P-L44\n\nbody"))
        self.assertIn("names no project page", eta.lane_line_problem("Lane: see P-L1 for details\n"))

    def test_orient_gets_one_line_per_late_project(self) -> None:
        evs = [
            note("11:00", "P-L1"),
            note("11:30", "P-L2"),
            note("10:00", project="slim-down"),
            note("13:00", "X-L1", project="x"),
        ]
        self.assertEqual(
            [
                "warning: process-reset: ETA passed (P-L1 11:00, P-L2 11:30); make note "
                f'PROJECT=process-reset LANE="P-L1 P-L2" ETA=+30m; {MERGED_HINT}',
                'warning: slim-down: ETA passed (project 10:00); make note PROJECT=slim-down ETA=+30m TEXT="..."',
            ],
            eta.late_lines(NOW, evs),
        )


def lane_pr(number: int, lane: str, merged_ago: int | None = None, project: str = "process-reset") -> dict[str, Any]:
    gone = None if merged_ago is None else (NOW - timedelta(minutes=merged_ago)).astimezone(timezone.utc)
    return {
        "number": number,
        "state": "OPEN" if gone is None else "MERGED",
        "body": f"Lane {lane} of wiki/projects/{project}.md\n",
        "mergedAt": gone.isoformat().replace("+00:00", "Z") if gone else "",
    }


class MergedLanes(unittest.TestCase):
    # why: orient --short at 13:43 on 2026-12-06 listed these thirteen lanes; all but P-L40 had merged
    NOTES = {"P-L16": 300, "P-L21": 120, "P-L23b": 600, "P-L25": 300, "P-L27": 600, "P-L28": 600, "P-L29": 90}
    NOTES |= {"P-L35": 100, "P-L38": 50, "P-L39": 50, "P-L40": 50, "P-L42": 40, "P-L5b": 300}

    def setUp(self) -> None:
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.cache = Path(tmp.name) / "lanes" / "prs.json"
        env = mock.patch.dict(os.environ, {"HART_LANE_PRS": str(self.cache)})
        env.start()
        self.addCleanup(env.stop)
        self.evs = [note("11:00", lane, minutes_ago=ago) for lane, ago in self.NOTES.items()]
        prs = [lane_pr(1700 + i, lane, merged_ago=ago - 10) for i, (lane, ago) in enumerate(self.NOTES.items())]
        self.prs = [p for p in prs if "P-L40 " not in p["body"]] + [lane_pr(1767, "P-L40")]

    def test_only_the_lane_with_an_open_pr_is_late(self) -> None:
        self.assertEqual(
            [
                "warning: process-reset: ETA passed (P-L40 11:00); make note PROJECT=process-reset "
                f'LANE=P-L40 ETA=+30m TEXT="..."; {MERGED_HINT}'
            ],
            eta.late_lines(NOW, self.evs, lanes.lane_prs(self.prs)),
        )

    def test_with_no_pr_list_every_lane_stays_late(self) -> None:
        self.assertIn("P-L16 11:00", eta.late_lines(NOW, self.evs)[0])

    def test_a_note_after_the_lanes_last_merge_ends_with_no_pr_of_the_lane_open(self) -> None:
        evs = [*self.evs, note("11:30", "P-L38", minutes_ago=20)]
        (line,) = eta.late_lines(NOW, evs, lanes.lane_prs(self.prs))
        self.assertIn("ETA passed (P-L40 11:00)", line)
        prs = lanes.lane_prs([*self.prs, lane_pr(1791, "P-L38")])
        (line,) = eta.late_lines(NOW, evs, prs)
        self.assertIn("P-L38 11:30, P-L40 11:00", line, "a follow-up half with an open PR keeps its ETA")

    def test_a_merge_event_ends_a_pr_the_list_still_holds_as_open(self) -> None:
        evs = [*self.evs, ev("merge", 5, pr=1767, text="merged abc, main green")]
        self.assertEqual([], eta.late_lines(NOW, evs, lanes.lane_prs(self.prs)))

    def test_a_lane_with_one_pr_merged_and_one_open_stays(self) -> None:
        prs = lanes.lane_prs([*self.prs, lane_pr(1790, "P-L16")])
        self.assertIn("P-L16 11:00", eta.late_lines(NOW, self.evs, prs)[0])

    def test_the_hook_and_orient_read_the_list_lanes_py_saved(self) -> None:
        lanes.save_prs(self.prs, NOW)
        self.assertEqual(lanes.lane_prs(self.prs), lanes.cached_prs())
        (line,) = eta.late_lines(NOW, self.evs)
        self.assertNotIn("P-L16", line)
        nudge = eta.nudge_lines(
            "hart-43", eta.Coordination({"process-reset": PAGE}, self.evs, []), NOW, self.cache.parent / "n"
        )
        self.assertNotIn("P-L16", nudge[1])
        self.assertIn("P-L40 11:00", nudge[1])

    def test_a_failed_read_or_a_bad_file_saves_nothing_and_reads_as_empty(self) -> None:
        lanes.save_prs("gh pr list failed: x", NOW)
        self.assertFalse(self.cache.exists())
        self.cache.parent.mkdir(parents=True)
        for text in ("not json", "[]", '{"prs": 3}'):
            self.cache.write_text(text, encoding="utf-8")
            self.assertEqual([], lanes.cached_prs(), text)

    def test_lanes_status_saves_the_list_it_fetched_and_not_one_it_was_given(self) -> None:
        with mock.patch.object(lanes, "status_lines", return_value=[]):
            lanes.report(prs=self.prs)
            self.assertFalse(self.cache.exists())
            with mock.patch.object(lanes, "pull_requests", return_value=self.prs):
                lanes.report()
        self.assertEqual(len(self.prs), len(lanes.cached_prs()))

    def test_the_land_gate_moves_nothing_for_a_merged_lane(self) -> None:
        lane = ("process-reset", "P-L41")
        for prs, said in (
            (lanes.lane_prs([*self.prs[:-1], lane_pr(1767, "P-L40", merged_ago=5)]), []),
            (None, ["process-reset: ETA moved 11:00 -> 12:30"]),
        ):
            with tempfile.TemporaryDirectory() as tmp, self.subTest(merged=prs is not None):
                folder = Path(tmp)
                for e in self.evs:
                    fields = {k: v for k, v in e.items() if k not in ("at", "kind", "text")}
                    events.append("note", e["text"], at=datetime.fromisoformat(e["at"]), folder=folder, **fields)
                self.assertEqual(said, eta.gate(lane, "", NOW, folder, prs))


class Nudge(unittest.TestCase):
    def setUp(self) -> None:
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.folder = Path(tmp.name)

    def nudge(self, name: str, now: datetime = NOW, evs: list[dict[str, Any]] | None = None) -> list[str]:
        evs = [note("11:00", "P-L1")] if evs is None else evs
        return eta.nudge_lines(name, eta.Coordination({"process-reset": PAGE}, evs, []), now, self.folder)

    def test_a_renamed_lead_is_reminded_by_its_session_id(self) -> None:
        took = {"at": NOW.isoformat(), "kind": "coordinator", "project": "process-reset", "name": "hart-a7"}
        coord = [took | {"session": "sid-a7"}]

        def nudge(name: str, session: str) -> list[str]:
            seen = eta.Coordination({"process-reset": PAGE}, [note("11:00", "P-L1")], coord)
            return eta.nudge_lines(name, seen, NOW, self.folder / name / session, session)

        self.assertIn("ETA reminder", nudge("passkey lead", "sid-a7")[0])
        self.assertEqual([], nudge("hart-a7", "sid-other"), "a later session with the old name")

    def test_only_the_coordinator_is_reminded_and_at_most_every_half_hour(self) -> None:
        self.assertEqual([], self.nudge("hart-7"))
        first = self.nudge("hart-43")
        self.assertIn("ETA reminder", first[0])
        self.assertIn("make note PROJECT=process-reset LANE=P-L1 ETA=+30m", first[1])
        self.assertEqual([], self.nudge("hart-43", NOW + timedelta(minutes=29)))
        self.assertEqual(first, self.nudge("hart-43", NOW + timedelta(minutes=31)))

    def test_an_eta_ahead_or_a_page_not_active_gives_no_reminder(self) -> None:
        self.assertEqual([], self.nudge("hart-43", evs=[note("13:00", "P-L1")]))
        self.assertEqual([], self.nudge("hart-43", evs=[note("11:00", "S-L1", project="slim-down")]))

    def test_the_hook_never_blocks_a_prompt(self) -> None:
        hook = ROOT / ".claude/hooks/eta_nudge.py"
        env = {k: v for k, v in os.environ.items() if k != "CLAUDE_PID"}
        for project_dir in (str(ROOT), str(self.folder)):
            done = subprocess.run(
                [sys.executable, str(hook)],
                input='{"prompt": "x"}',
                capture_output=True,
                text=True,
                env={**env, "CLAUDE_PROJECT_DIR": project_dir, "HART_ETA_NUDGE_DIR": str(self.folder)},
                timeout=60,
            )
            self.assertEqual(0, done.returncode, done.stderr)
            self.assertRegex(done.stdout, r"\ANow: [A-Z][a-z]{2} \d{4}-\d{2}-\d{2} \d{2}:\d{2} \S+\n\Z")
        self.assertIn("eta_nudge: no reminder", done.stderr)

    def test_every_turn_starts_with_the_local_time(self) -> None:
        spec = importlib.util.spec_from_file_location("eta_nudge_hook_test", ROOT / ".claude/hooks/eta_nudge.py")
        assert spec is not None and spec.loader is not None
        hook = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(hook)
        at = datetime(2026, 12, 14, 7, 7, tzinfo=timezone.utc)
        self.addCleanup(time.tzset)  # why: runs after patch.dict puts TZ back, so later tests see the real zone
        with mock.patch.dict(os.environ, {"TZ": "America/New_York"}):
            time.tzset()
            self.assertEqual("Now: Mon 2026-12-14 02:07 EST", hook.clock_line(at))


if __name__ == "__main__":
    unittest.main()
