"""Lane U-L13 of wiki/projects/ux-eight.md: portal states that close by rule, each with its work_check count."""

from __future__ import annotations

import json
import shutil
import subprocess
import sys
import tempfile
import unittest
import unittest.mock
from datetime import date, datetime, timedelta, timezone
from pathlib import Path
from typing import Any

sys.path[:0] = [
    str(p / "tools/hartlib/src") for p in Path(__file__).resolve().parents if (p / "tools/hartlib/src").is_dir()
][:1] or sys.exit(f"no tools/hartlib/src above {__file__}")
import hartlib.root  # noqa: E402

ROOT = hartlib.root.REPO_ROOT
hartlib.root.use("tools/status", "tools/agent", "tools/audit/tests")
import build  # noqa: E402
import close_rules  # noqa: E402
import dependabot_batch  # noqa: E402
import owner_notify  # noqa: E402
import work  # noqa: E402
import work_check  # noqa: E402
from test_workflows import HARNESS  # noqa: E402

TZ = timezone(timedelta(hours=-5))
NOW = datetime(2026, 12, 7, 12, 0, tzinfo=TZ)  # why: 2026-12-07 is a Monday, the batch day
SINCE = date(2026, 11, 16)


def at(hhmm: str) -> str:
    return f"2026-12-07T{hhmm}:00-05:00"


def lane_ev(hhmm: str, lane: str, status: str, **more: Any) -> dict[str, Any]:
    return {"at": at(hhmm), "kind": "lane", "project": "p", "lane": lane, "status": status, "what": "x"} | more


def pr(number: int, branch: str, state: str = "OPEN", body: str = "", checks: str = "SUCCESS") -> dict[str, Any]:
    return {
        "number": number,
        "title": f"PR {number}",
        "state": state,
        "headRefName": branch,
        "createdAt": "2026-12-07T15:00:00Z",
        "mergedAt": "2026-12-07T16:00:00Z" if state == "MERGED" else None,
        "closedAt": None,
        "url": f"https://example.invalid/{number}",
        "isDraft": False,
        "body": body,
        "statusCheckRollup": [{"name": "check", "conclusion": checks, "status": "COMPLETED"}],
    }


def page(status: str, coordinator: str = "", rest: str = "") -> str:
    return f"# P\n\nStatus: {status}\n" + (f"Coordinator: {coordinator}\n" if coordinator else "") + rest


class ItemOneDone(unittest.TestCase):
    def test_a_done_page_drops_coordinator_and_eta_and_keeps_a_lane_with_an_open_pr(self) -> None:
        evs = [
            lane_ev("08:00", "L1", "running"),
            lane_ev("08:01", "L2", "running", branch="b2"),
            {"at": at("08:02"), "kind": "note", "project": "p", "text": "eta", "eta": "13:00"},
        ]
        (p,) = work.build_projects(evs, [pr(2, "b2")], {"p": page("done (2026-12-07)", "hart-1")}, SINCE)
        self.assertEqual((p.coordinator, p.eta, p.eta_at), ("", "", ""))
        self.assertEqual({ln.id: ln.status for ln in p.lanes}, {"L1": "closed", "L2": "review"})

    def test_the_count_falls_to_zero_once_closed(self) -> None:
        before = {"id": "p", "status": "done", "coordinator": "hart-1", "lanes": [{"id": "A", "status": "running"}]}
        self.assertEqual(work_check.gaps({"projects": [before]})["done_shows"], ["p"])
        after = {"id": "p", "status": "done", "coordinator": "", "lanes": [{"id": "A", "status": "closed"}]}
        found = work_check.gaps({"projects": [after]})
        self.assertEqual((found["done_shows"], found["what"]), ([], []))  # why: a closed lane needs no description


class ItemTwoWaitsAndPaused(unittest.TestCase):
    def test_waits_on_reads_the_sentence_then_the_status_note_then_the_next_item(self) -> None:
        text = "# R\n\nStatus: active\nGoal: A goal.\n\nOpened 2026-12-03. Stage 1 waits on the radio; the rest goes.\n"
        self.assertEqual(close_rules.waits_on(text), "Stage 1 waits on the radio; the rest goes.")
        self.assertEqual(
            close_rules.waits_on("Status: paused (by the owner; back when ready)\n"), "by the owner; back when ready"
        )
        self.assertEqual(
            close_rules.waits_on("Status: active\n\n## Next\n\n1. The phone test.\n"), "Next: The phone test."
        )
        self.assertEqual(close_rules.waits_on("| a waits on b. |\n"), "")

    def test_a_project_with_no_lanes_carries_what_it_waits_on(self) -> None:
        text = page("active", rest="\nStage 1 waits on the radio hardware.\n")
        (p,) = work.build_projects([], [], {"p": text}, SINCE)
        self.assertEqual(p.waits, "Stage 1 waits on the radio hardware.")
        self.assertEqual(work_check.gaps({"projects": [json.loads(json.dumps(work.asdict(p)))]})["no_waits"], [])
        self.assertEqual(
            work_check.gaps({"projects": [{"id": "p", "status": "running", "lanes": []}]})["no_waits"], ["p"]
        )

    def test_a_paused_project_pauses_its_lanes_and_their_etas(self) -> None:
        evs = [lane_ev("08:00", "S-L0", "running"), lane_ev("08:01", "S-L1", "done")]
        evs.append({"at": at("08:02"), "kind": "note", "project": "p", "lane": "S-L0", "text": "e", "eta": "13:00"})
        (p,) = work.build_projects(evs, [], {"p": page("paused (2026-12-05)")}, SINCE)
        self.assertEqual({ln.id: (ln.status, ln.eta) for ln in p.lanes}, {"S-L0": ("paused", ""), "S-L1": ("done", "")})
        running = {"id": "p", "status": "paused", "lanes": [{"id": "S-L0", "status": "running"}]}
        self.assertEqual(work_check.gaps({"projects": [running]})["paused_runs"], ["p/S-L0"])


class ItemThreeEventLanes(unittest.TestCase):
    def test_a_takeover_and_a_topic_only_worktree_are_no_lane_rows_but_a_pr_lane_line_still_is(self) -> None:
        evs = [
            {"at": at("08:00"), "kind": "worktree", "branch": "b-done", "topic": "p-done", "project": "p"},
            {"at": at("08:01"), "kind": "worktree", "branch": "b-38", "topic": "x", "project": "p"},
            {"at": at("08:05"), "kind": "merge", "pr": 7, "project": "p", "lane": "Takeover-20261207093233"},
        ]
        prs = [
            pr(5, "b-done", "MERGED"),
            pr(6, "b-38", "MERGED", body="Lane P-L38a of wiki/projects/p.md"),
            pr(7, "b-take", "MERGED", body="Lane Takeover-20261207093233 of wiki/projects/p.md"),
        ]
        (p,) = work.build_projects(evs, prs, {"p": page("active")}, SINCE)
        self.assertEqual([ln.id for ln in p.lanes], ["P-L38a"])
        self.assertEqual(len(p.timeline), 3, "the events stay on the timeline")

    def test_the_count_names_takeover_and_topic_lanes(self) -> None:
        timeline = [{"kind": "worktree", "topic": "p-done"}]
        p = {
            "id": "p",
            "status": "done",
            "timeline": timeline,
            "lanes": [{"id": "Takeover-20261207093233"}, {"id": "p-done"}],
        }
        self.assertEqual(work_check.gaps({"projects": [p]})["event_lane"], ["p/Takeover-20261207093233", "p/p-done"])


class ItemFourDependabotAndUnowned(unittest.TestCase):
    def test_dependabot_prs_go_to_the_weekly_lane_and_the_rest_to_unowned(self) -> None:
        prs = [pr(1, "dependabot/pip/x"), pr(2, "someone/else"), pr(3, "dependabot/pip/y", "MERGED")]
        data = work.build([], prs, {}, [], NOW, name_check=lambda _t: None)
        (dep,) = [p for p in data["projects"] if p["id"] == "dependabot"]
        (lane,) = dep["lanes"]
        self.assertEqual((lane["id"], lane["status"], lane["prs"]), ("weekly", "queued", [1]))
        self.assertEqual(lane["eta_at"], "2026-12-14T09:00:00-05:00")  # why: Monday noon is past this Monday's 09:00
        self.assertEqual(data["unowned"], [2])
        self.assertEqual(work_check.gaps(data)["unowned"], [])
        self.assertEqual(work_check.gaps(data | {"unowned": []})["unowned"], ["#2"])

    def test_a_running_batch_with_no_eta_note_ends_by_the_next_batch(self) -> None:
        evs = [{"at": at("08:00"), "kind": "lane", "project": "dependabot", "lane": "weekly", "status": "running"}]
        data = work.build(evs, [pr(1, "dependabot/pip/x")], {}, [], NOW, name_check=lambda _t: None)
        (dep,) = [p for p in data["projects"] if p["id"] == "dependabot"]
        self.assertEqual((dep["lanes"][0]["status"], dep["lanes"][0]["eta"]), ("running", "Mon 09:00"))

    def test_next_batch_is_this_monday_when_still_ahead(self) -> None:
        self.assertEqual(close_rules.next_batch(NOW.replace(hour=8)), NOW.replace(hour=9))
        self.assertEqual(close_rules.next_batch(NOW.replace(day=9)).date(), date(2026, 12, 14))

    def test_the_batch_lists_green_prs_to_land_and_reports_the_rest(self) -> None:
        listed = [pr(1, "dependabot/a"), pr(2, "dependabot/b", checks="FAILURE"), pr(3, "agent/claude/x")]
        done = subprocess.CompletedProcess([], 0, json.dumps(listed), "")
        prs = dependabot_batch.open_prs(lambda args, **kw: done)
        self.assertEqual([p["number"] for p in prs], [1, 2])
        lines = dependabot_batch.lines(dependabot_batch.plan(prs))
        self.assertEqual([ln.split(":")[0] for ln in lines], ["land #1", "report #2"])
        self.assertIn("make land PR=1", lines[0])
        failed = subprocess.CompletedProcess([], 1, "", "no network")
        with self.assertRaises(RuntimeError):
            dependabot_batch.open_prs(lambda args, **kw: failed)


@unittest.skipUnless(shutil.which("node"), "node is not installed")
class ItemFiveLaneEtaSteps(unittest.TestCase):
    def test_review_start_and_each_fix_round_post_the_lane_eta(self) -> None:
        finding = {"file": "tools/agent/x.py", "line": 3, "severity": "important", "summary": "bad", "scenario": "s"}
        built = {"pr": 5, "head": "abc", "files": ["tools/agent/x.py"], "summary": "s", "left": ""}
        answers = {"build": built, "review": {"findings": [finding]}, "verify": {"verdict": "CONFIRMED", "evidence": "e"},
                   "fix": built, "re-review": {"findings": []}}  # fmt: skip
        lane = {"id": "P-L99", "title": "t", "brief": "Do it.", "agentType": "tool-fixer"}
        args = {"project": "wiki/projects/process-reset.md", "lanes": [lane]}
        done = subprocess.run(
            ["node", "-e", HARNESS, str(ROOT / ".claude/workflows/lane.js"), json.dumps(answers), json.dumps(args)],
            capture_output=True,
            text=True,
            timeout=60,
        )
        self.assertEqual(done.returncode, 0, done.stderr)
        prompts = {c["label"]: c["prompt"] for c in json.loads(done.stdout)["calls"]}
        note = 'make note PROJECT=process-reset LANE=P-L99 ETA=+{}m TEXT="{}"'
        self.assertTrue(prompts["review P-L99"].startswith("First run " + note.format(50, "review started")))
        self.assertTrue(prompts["re-review P-L99"].startswith("First run " + note.format(50, "review started")))
        self.assertIn(note.format(85, "fix round: 1 finding(s)"), prompts["fix P-L99"].splitlines()[1])


class ItemSixPortalNotice(unittest.TestCase):
    def setUp(self) -> None:
        self.dir = Path(tempfile.mkdtemp())
        self.addCleanup(shutil.rmtree, self.dir)
        self.stamp = self.dir / "last-build.json"
        self.sent: list[list[str]] = []

    def run_gh(self, args: list[str], **kw: Any) -> subprocess.CompletedProcess[str]:
        self.sent.append(args)
        return subprocess.CompletedProcess(args, 0, "", "")

    def after(self, github: bool, now: datetime, evs: list[dict[str, Any]]) -> list[str]:
        with (
            unittest.mock.patch.object(owner_notify, "recent_events", return_value=evs),
            unittest.mock.patch.object(owner_notify.events, "append") as append,
        ):
            lines = owner_notify.after_build(github, now, self.stamp, self.run_gh)
        evs += [{"kind": "notice", **c.kwargs} for c in append.call_args_list]
        return lines

    def test_github_unreachable_raises_one_notice_a_day_even_when_it_was_not_delivered(self) -> None:
        evs: list[dict[str, Any]] = []
        self.after(False, NOW, evs)
        self.assertEqual([e["key"] for e in evs], ["portal-github:2026-12-07"])
        evs[0]["github"] = "failed"
        self.after(False, NOW + timedelta(minutes=1), evs)
        self.assertEqual(len(evs), 1, "one notice per outage day, never one a minute")
        self.assertEqual(len(self.sent), 1)

    def test_the_first_build_after_a_mac_sleep_raises_no_stale_notice(self) -> None:
        evs: list[dict[str, Any]] = []
        self.after(True, NOW, evs)
        self.after(True, NOW + timedelta(minutes=1), evs)
        self.after(True, NOW + timedelta(minutes=30), evs)
        self.after(True, NOW + timedelta(hours=9), evs)
        self.assertEqual(evs, [], "a gap the build itself ends is a sleep; only the hourly check raises portal-stale")
        self.assertEqual(self.sent, [])
        self.assertEqual(json.loads(self.stamp.read_text())["built"], (NOW + timedelta(hours=9)).isoformat())

    def test_the_hourly_check_sees_a_build_that_stopped(self) -> None:
        stamp = {"built": NOW.isoformat()}
        self.assertEqual(owner_notify.portal_stale(stamp, NOW + timedelta(minutes=5)), [])
        (n,) = owner_notify.portal_stale(stamp, NOW + timedelta(hours=1))
        self.assertEqual(n.key, f"portal-stale:{NOW.isoformat()}")
        self.assertIsNone(owner_notify.read_stamp(self.dir / "missing.json"))

    def test_the_build_raises_it_only_when_it_samples_and_never_fails_on_it(self) -> None:
        work_json = self.dir / "work.json"
        work_json.write_text(json.dumps({"github": False}))
        with unittest.mock.patch.object(owner_notify, "after_build", side_effect=RuntimeError("boom")):
            self.assertEqual(build.portal_notice(work_json), ["owner notice not checked: boom"])
        with unittest.mock.patch.object(owner_notify, "after_build", return_value=["notice: x"]) as after:
            self.assertEqual(build.portal_notice(work_json), ["notice: x"])
        self.assertIs(after.call_args.args[0], False)

    def test_the_build_marks_work_json_once_its_notice_is_raised(self) -> None:
        work_json = self.dir / "work.json"
        work_json.write_text(json.dumps({"github": False, "github_notice": "", "events": []}))
        raised = [{"kind": "notice", "trigger": "portal-github", "key": "portal-github:2026-12-07"}]
        with (
            unittest.mock.patch.object(owner_notify, "after_build", return_value=["notice: x"]),
            unittest.mock.patch.object(work.events, "now", return_value=NOW),
            unittest.mock.patch.object(work.events, "read", return_value=iter(raised)) as read,
        ):
            build.portal_notice(work_json)
        self.assertEqual(read.call_args.args[0], NOW.date())
        data = json.loads(work_json.read_text())
        self.assertEqual(data["github_notice"], "portal-github:2026-12-07")
        self.assertEqual(work_check.gaps(data)["github_notice"], [], "the same build's summary sees the notice")

    def test_the_count_reads_every_event_not_the_shown_window(self) -> None:
        notice = {"kind": "notice", "at": at("08:00"), "trigger": "portal-github", "key": "portal-github:2026-12-07"}
        later = [{"kind": "note", "at": at("09:00"), "text": f"n{i}"} for i in range(work.EVENTS_SHOWN + 50)]
        data = work.build([notice, *later], None, {}, [], NOW, name_check=lambda _t: None)
        self.assertNotIn("notice", [e["kind"] for e in data["events"]], "the morning notice left the shown window")
        self.assertEqual(data["github_notice"], "portal-github:2026-12-07")
        self.assertEqual(work_check.gaps(data)["github_notice"], [])
        yesterday = dict(notice, key="portal-github:2026-12-06")
        self.assertEqual(work.build([yesterday], None, {}, [], NOW, name_check=lambda _t: None)["github_notice"], "")

    def test_the_count_flags_github_down_with_no_notice(self) -> None:
        self.assertEqual(work_check.gaps({"github": False, "github_notice": ""})["github_notice"], ["work.json"])
        self.assertEqual(
            work_check.gaps({"github": False, "github_notice": "portal-github:2026-12-07"})["github_notice"], []
        )
        self.assertEqual(work_check.gaps({"github": True})["github_notice"], [])


@unittest.skipUnless(shutil.which("node"), "node is not installed")
class OnThePage(unittest.TestCase):
    def test_a_paused_lane_is_not_open_and_a_project_with_no_lanes_shows_what_it_waits_on(self) -> None:
        js = (ROOT / "tools/status/site/work/projects.js").read_text()
        paused = {
            "status": "paused",
            "eta_at": "",
            "timeline": [],
            "lanes": [{"id": "A", "status": "paused", "eta_at": ""}],
        }
        waiting = {
            "status": "running",
            "eta_at": "",
            "timeline": [],
            "lanes": [],
            "waits": "Stage 1 waits on the radio.",
        }
        script = (
            "global.window={};global.Portal={esc:String,short:String,hm:String,ms:Date.parse,when:String,REPO:'',out:()=>''};"
            + js
            + f";const b='2026-12-07T15:00:00-05:00';console.log(JSON.stringify([window.Work.runSummary({json.dumps(paused)},b).open,"
            f"window.Work.statusLine({json.dumps(waiting)},b)]))"
        )
        got = json.loads(subprocess.run(["node", "-e", script], capture_output=True, text=True, check=True).stdout)
        self.assertEqual(got, [0, "Running · waits: Stage 1 waits on the radio."])


if __name__ == "__main__":
    unittest.main()
