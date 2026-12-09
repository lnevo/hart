"""Lane U-L13 of wiki/projects/ux-eight.md: portal states that close by rule, each with its work_check count."""

from __future__ import annotations

import json
import os
import shutil
import subprocess
import sys
import tempfile
import time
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
import summary  # noqa: E402
import unowned  # noqa: E402
import work  # noqa: E402
import work_check  # noqa: E402
from test_workflows import HARNESS  # noqa: E402

TZ = timezone(timedelta(hours=-5))
NOW = datetime(2026, 12, 7, 12, 0, tzinfo=TZ)  # why: 2026-12-07 is a Monday, the batch day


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
        (p,) = work.build_projects(evs, [pr(2, "b2")], {"p": page("done (2026-12-07)", "hart-1")})
        self.assertEqual((p.coordinator, p.eta, p.eta_at), ("", "", ""))
        self.assertEqual({ln.id: ln.status for ln in p.lanes}, {"L1": "closed", "L2": "review"})

    def test_a_blocked_lane_with_an_open_pr_keeps_its_state_on_a_done_or_paused_page(self) -> None:
        evs = [
            lane_ev("08:00", "L1", "running", branch="b1"),
            {"at": at("08:01"), "kind": "note", "project": "p", "lane": "L1", "text": "x", "blocker": "waits on CI"},
            lane_ev("08:02", "L2", "running"),
            {"at": at("08:03"), "kind": "note", "project": "p", "lane": "L2", "text": "x", "blocker": "waits on owner"},
        ]
        for status, to in (("done (2026-12-07)", "closed"), ("paused (2026-12-07)", "paused")):
            (p,) = work.build_projects(evs, [pr(1, "b1")], {"p": page(status)})
            got = {ln.id: (ln.status, ln.blocker) for ln in p.lanes}
            self.assertEqual(got["L1"], ("blocked", "waits on CI"), status)
            self.assertEqual(got["L2"][0], to, "a blocked lane with no open PR closes by the page")

    def test_work_check_skips_a_lane_its_open_pr_keeps_as_close_does(self) -> None:
        evs = [
            lane_ev("08:00", "L1", "running", branch="b1"),
            {"at": at("08:01"), "kind": "note", "project": "p", "lane": "L1", "text": "x", "blocker": "waits on CI"},
            lane_ev("08:02", "L2", "running"),
            {"at": at("08:03"), "kind": "note", "project": "p", "lane": "L2", "text": "x", "blocker": "waits on owner"},
        ]
        for status in ("done (2026-12-07)", "paused (2026-12-07)"):
            data = work.build(work.Logs(evs, [pr(1, "b1")], {"p": page(status)}, []), NOW, name_check=lambda _t: None)
            data = json.loads(json.dumps(data))
            found = work_check.gaps(data)
            self.assertEqual((found["done_shows"], found["paused_runs"]), ([], []), status)
            gone = work_check.gaps(data | {"open_prs": []})  # why: with no open PR the kept lane is a gap again
            self.assertEqual(gone["done_shows"] + gone["paused_runs"], ["p"] if status[0] == "d" else ["p/L1"])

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

    def test_a_past_sentence_under_a_later_heading_is_not_what_it_waits_on(self) -> None:
        text = page(
            "active",
            rest="\nGoal: A goal.\n\n## Lanes\n\nAn old lane was blocked on X, merged.\n\n## Next\n\n1. Do Y.\n",
        )
        self.assertEqual(close_rules.waits_on(text), "Next: Do Y.")
        real = (ROOT / "wiki/projects/remote-dispatch.md").read_text(encoding="utf-8")
        self.assertEqual(
            close_rules.waits_on(real),
            "by the owner: a plan on the to-do list, not open work; picked back up when the owner is ready",
        )

    def test_a_dated_paused_note_leaves_the_date_out(self) -> None:
        text = "Status: paused (2026-12-05, by the owner; back when ready)\n"
        self.assertEqual(close_rules.waits_on(text), "by the owner; back when ready")

    def test_a_waiting_on_the_owner_list_is_what_a_project_waits_on(self) -> None:
        text = page("active", rest="\nThe owner asked for it.\n\n## Waiting on the owner\n\n- Pick A or B\n")
        (p,) = work.build_projects([], [], {"p": text})
        self.assertEqual(p.waits, "Waits on the owner: Pick A or B")
        self.assertEqual(close_rules.waits_on("x waits on y.\n", ["Pick"]), "x waits on y.", "a sentence comes first")

    def test_a_project_with_no_lanes_carries_what_it_waits_on(self) -> None:
        text = page("active", rest="\nStage 1 waits on the radio hardware.\n")
        (p,) = work.build_projects([], [], {"p": text})
        self.assertEqual(p.waits, "Stage 1 waits on the radio hardware.")
        self.assertEqual(work_check.gaps({"projects": [json.loads(json.dumps(work.asdict(p)))]})["no_waits"], [])
        self.assertEqual(
            work_check.gaps({"projects": [{"id": "p", "status": "running", "lanes": []}]})["no_waits"], ["p"]
        )

    def test_a_paused_project_pauses_its_lanes_and_their_etas(self) -> None:
        evs = [lane_ev("08:00", "S-L0", "running"), lane_ev("08:01", "S-L1", "done")]
        evs.append({"at": at("08:02"), "kind": "note", "project": "p", "lane": "S-L0", "text": "e", "eta": "13:00"})
        (p,) = work.build_projects(evs, [], {"p": page("paused (2026-12-05)")})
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
        (p,) = work.build_projects(evs, prs, {"p": page("active")})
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


def local_zone(case: unittest.TestCase, zone: str) -> None:
    case.addCleanup(time.tzset)  # why: next_batch reads the local clock; NOW is New York's, CI is UTC
    case.enterContext(unittest.mock.patch.dict(os.environ, {"TZ": zone}))
    time.tzset()


class ItemFourDependabotAndUnowned(unittest.TestCase):
    def setUp(self) -> None:
        local_zone(self, "America/New_York")

    def test_next_batch_keeps_9_local_across_a_dst_change(self) -> None:
        local_zone(self, "America/Chicago")
        due = close_rules.next_batch(datetime(2027, 3, 10, 12).astimezone()).astimezone()  # why: DST from 03-14
        self.assertEqual((due.date(), due.hour), (date(2027, 3, 15), 9))

    def test_dependabot_prs_go_to_the_weekly_lane_and_the_rest_to_unowned(self) -> None:
        prs = [pr(1, "dependabot/pip/x"), pr(2, "someone/else"), pr(3, "dependabot/pip/y", "MERGED")]
        data = work.build(work.Logs([], prs, {}, []), NOW, name_check=lambda _t: None)
        (dep,) = [p for p in data["projects"] if p["id"] == "dependabot"]
        (lane,) = dep["lanes"]
        self.assertEqual((lane["id"], lane["status"], lane["prs"]), ("weekly", "queued", [1]))
        self.assertEqual(lane["eta_at"], "2026-12-14T09:00:00-05:00")  # why: Monday noon is past this Monday's 09:00
        self.assertEqual(data["unowned"], [2])
        self.assertEqual(work_check.gaps(data)["unowned"], [])
        self.assertEqual(work_check.gaps(data | {"unowned": []})["unowned"], ["#2"])

    def test_no_dependabot_pr_and_no_batch_run_shows_no_batch_project(self) -> None:
        data = work.build(work.Logs([], [pr(2, "someone/else")], {}, []), NOW, name_check=lambda _t: None)
        self.assertEqual([p["id"] for p in data["projects"]], [])
        self.assertEqual(data["unowned"], [2])

    def test_a_running_batch_with_no_eta_note_ends_by_the_next_batch(self) -> None:
        evs = [{"at": at("08:00"), "kind": "lane", "project": "dependabot", "lane": "weekly", "status": "running"}]
        data = work.build(work.Logs(evs, [pr(1, "dependabot/pip/x")], {}, []), NOW, name_check=lambda _t: None)
        (dep,) = [p for p in data["projects"] if p["id"] == "dependabot"]
        self.assertEqual((dep["lanes"][0]["status"], dep["lanes"][0]["eta"]), ("running", "Mon 09:00"))

    def test_a_running_batch_ends_once_no_dependabot_pr_is_open(self) -> None:
        evs = [{"at": at("08:00"), "kind": "lane", "project": "dependabot", "lane": "weekly", "status": "running"}]
        data = work.build(
            work.Logs(evs, [pr(1, "dependabot/pip/x", "MERGED")], {}, []), NOW, name_check=lambda _t: None
        )
        (dep,) = [p for p in data["projects"] if p["id"] == "dependabot"]
        self.assertEqual((dep["lanes"][0]["status"], dep["lanes"][0]["eta"]), ("done", ""))
        self.assertEqual(dep["status"], "done", "every lane finished with no PR open closes the batch project")
        found = work_check.gaps(data)
        self.assertEqual((found["all_merged"], found["done_shows"]), ([], []))

    def test_with_no_dependabot_pr_the_batch_keeps_its_own_status(self) -> None:
        evs = [{"at": at("08:00"), "kind": "lane", "project": "dependabot", "lane": "weekly", "status": "blocked"}]
        data = work.build(work.Logs(evs, [], {}, []), NOW, name_check=lambda _t: None)
        (dep,) = [p for p in data["projects"] if p["id"] == "dependabot"]
        self.assertEqual((dep["status"], dep["lanes"][0]["status"]), ("running", "blocked"))
        evs.append({"at": at("08:01"), "kind": "project", "project": "dependabot", "status": "done"})
        data = work.build(work.Logs(evs, [], {}, []), NOW, name_check=lambda _t: None)
        (dep,) = [p for p in data["projects"] if p["id"] == "dependabot"]
        self.assertEqual((dep["status"], dep["lanes"][0]["status"]), ("done", "closed"))
        self.assertEqual(work_check.gaps(data)["done_shows"], [])
        data = work.build(work.Logs(evs, [pr(4, "dependabot/pip/z")], {}, []), NOW, name_check=lambda _t: None)
        (dep,) = [p for p in data["projects"] if p["id"] == "dependabot"]
        self.assertEqual(
            (dep["status"], dep["lanes"][0]["status"]), ("running", "queued"), "a new PR opens the next batch"
        )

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
    KEY = "portal-github:2026-12-07"

    def setUp(self) -> None:
        self.dir = Path(tempfile.mkdtemp())
        self.addCleanup(shutil.rmtree, self.dir)
        self.stamp = self.dir / "last-build.json"
        self.shown: list[str] = []
        self.fail_show = False

    def show(self, n: owner_notify.Notice) -> None:
        if self.fail_show:
            raise OSError("disk full")
        self.shown.append(n.key)

    def after(self, github: bool, now: datetime, evs: list[dict[str, Any]]) -> list[str]:
        gh_broken = unittest.mock.Mock(side_effect=AssertionError("the portal notice never calls gh"))
        with (
            unittest.mock.patch.object(owner_notify, "recent_events", return_value=evs),
            unittest.mock.patch.object(owner_notify, "run_cmd", gh_broken),
            unittest.mock.patch.object(owner_notify.events, "append") as append,
        ):
            lines = owner_notify.after_build(github, now, self.show, self.stamp)
        evs += [{"kind": "notice", "at": now.isoformat(), **c.kwargs} for c in append.call_args_list]
        return lines

    def test_github_unreachable_is_shown_on_the_portal_without_gh_once_a_day(self) -> None:
        evs: list[dict[str, Any]] = []
        lines = self.after(False, NOW, evs)
        self.assertEqual([(e["key"], e["portal"]) for e in evs], [(self.KEY, "shown")])
        self.assertEqual(self.shown, [self.KEY])
        self.assertEqual(lines, ["notice: portal-github: on the portal's Needs attention"])
        self.after(False, NOW + timedelta(minutes=1), evs)
        self.after(False, NOW + timedelta(hours=3), evs)
        self.assertEqual((len(evs), self.shown), (1, [self.KEY]), "one delivered notice per outage day")
        self.assertEqual(work.github_notice(evs, NOW), self.KEY)

    def test_a_failed_delivery_is_not_raised_and_is_retried_after_fifteen_minutes(self) -> None:
        evs: list[dict[str, Any]] = []
        self.fail_show = True
        lines = self.after(False, NOW, evs)
        self.assertEqual([e["portal"] for e in evs], ["failed"])
        self.assertIn("disk full", lines[0])
        self.assertEqual(work.github_notice(evs, NOW), "", "a failed notice counts as not raised")
        self.after(False, NOW + timedelta(minutes=5), evs)
        self.assertEqual(len(evs), 1, "no retry inside RETRY_AFTER")
        self.fail_show = False
        self.after(False, NOW + timedelta(minutes=15), evs)
        self.assertEqual([e["portal"] for e in evs], ["failed", "shown"])
        self.after(False, NOW + timedelta(minutes=40), evs)
        self.assertEqual(len(evs), 2, "delivered: no more tries that day")
        self.assertEqual(work.github_notice(evs, NOW), self.KEY)

    def test_a_notice_logged_as_failed_on_github_is_tried_again_on_the_portal(self) -> None:
        evs: list[dict[str, Any]] = [
            {"kind": "notice", "at": NOW.isoformat(), "trigger": "portal-github", "key": self.KEY, "github": "failed"}
        ]
        self.assertEqual(work.github_notice(evs, NOW), "")
        self.after(False, NOW + timedelta(minutes=20), evs)
        self.assertEqual(self.shown, [self.KEY])

    def test_the_first_build_after_a_mac_sleep_raises_no_stale_notice(self) -> None:
        evs: list[dict[str, Any]] = []
        self.after(True, NOW, evs)
        self.after(True, NOW + timedelta(minutes=1), evs)
        self.after(True, NOW + timedelta(minutes=30), evs)
        self.after(True, NOW + timedelta(hours=9), evs)
        self.assertEqual(evs, [], "a gap the build itself ends is a sleep; only the hourly check raises portal-stale")
        self.assertEqual(self.shown, [])
        self.assertEqual(json.loads(self.stamp.read_text())["built"], (NOW + timedelta(hours=9)).isoformat())

    def check_stale(self, now: datetime) -> list[str]:
        return [n.key for n in owner_notify.stale_reading(now, self.stamp, self.dir / "seen.json")]

    def test_the_hourly_check_sees_a_build_that_stopped_on_its_second_reading(self) -> None:
        self.stamp.write_text(json.dumps({"built": NOW.isoformat()}))
        self.assertEqual(self.check_stale(NOW + timedelta(minutes=5)), [])
        self.assertEqual(self.check_stale(NOW + timedelta(hours=1)), [], "one stale reading can be a wake before cron")
        self.assertEqual(self.check_stale(NOW + timedelta(hours=1, minutes=5)), [], "a second reading inside ten min")
        self.assertEqual(self.check_stale(NOW + timedelta(hours=2)), [f"portal-stale:{NOW.isoformat()}"])
        self.assertIsNone(owner_notify.read_stamp(self.dir / "missing.json"))

    def test_a_dry_run_writes_no_reading(self) -> None:
        self.stamp.write_text(json.dumps({"built": NOW.isoformat()}))
        seen = self.dir / "seen.json"
        found = owner_notify.stale_reading(NOW + timedelta(hours=1), self.stamp, seen, dry_run=True)
        self.assertEqual((found, seen.exists()), ([], False), "make notify DRY=1 changes nothing")
        self.assertEqual(self.check_stale(NOW + timedelta(hours=1, minutes=11)), [], "the real first reading")

    def test_a_check_after_a_wake_that_cron_then_answers_raises_nothing(self) -> None:
        self.stamp.write_text(json.dumps({"built": NOW.isoformat()}))
        self.assertEqual(self.check_stale(NOW + timedelta(hours=9)), [], "launchd ran before cron's first build")
        self.stamp.write_text(json.dumps({"built": (NOW + timedelta(hours=9, minutes=1)).isoformat()}))
        self.assertEqual(self.check_stale(NOW + timedelta(hours=10)), [])
        self.assertEqual(self.check_stale(NOW + timedelta(hours=10, minutes=1)), [])
        (self.dir / "seen.json").write_text("not json")
        self.assertEqual(self.check_stale(NOW + timedelta(days=2)), [], "an unreadable record counts as no reading")

    def test_the_build_raises_it_only_when_it_samples_and_never_fails_on_it(self) -> None:
        work_json = self.dir / "work.json"
        work_json.write_text(json.dumps({"github": False}))
        with unittest.mock.patch.object(owner_notify, "after_build", side_effect=RuntimeError("boom")):
            self.assertEqual(build.portal_notice(work_json), ["owner notice not checked: boom"])
        with unittest.mock.patch.object(owner_notify, "after_build", return_value=["notice: x"]) as after:
            self.assertEqual(build.portal_notice(work_json), ["notice: x"])
        self.assertIs(after.call_args.args[0], False)

    def test_the_build_writes_the_notice_into_work_json_and_the_summary_shows_it(self) -> None:
        work_json = self.dir / "work.json"
        work_json.write_text(json.dumps({"github": False, "github_notice": "", "projects": []}))
        before = json.loads(work_json.read_text())
        self.assertEqual(work_check.gaps(before)["github_notice"], ["work.json"])
        self.assertEqual(summary.notices(before), [])
        with (
            unittest.mock.patch.object(owner_notify, "PORTAL_STAMP", self.stamp),
            unittest.mock.patch.object(owner_notify, "recent_events", return_value=[]),
            unittest.mock.patch.object(owner_notify.events, "append") as append,
            unittest.mock.patch.object(work.events, "now", return_value=NOW),
        ):
            lines = build.portal_notice(work_json)
        self.assertEqual(lines, ["notice: portal-github: on the portal's Needs attention"])
        self.assertEqual(append.call_args.kwargs["portal"], "shown")
        data = json.loads(work_json.read_text())
        self.assertEqual(data["github_notice"], self.KEY)
        self.assertEqual(work_check.gaps(data)["github_notice"], [], "the same build's summary sees the notice")
        (note,) = summary.notices(data)
        self.assertEqual((note["kind"], note["text"]), ("notice", summary.GITHUB_NOTICE_TEXT))

    def test_the_count_reads_every_event_not_the_shown_window(self) -> None:
        notice = {"kind": "notice", "at": at("08:00"), "trigger": "portal-github", "key": self.KEY, "portal": "shown"}
        later = [{"kind": "note", "at": at("09:00"), "text": f"n{i}"} for i in range(work.EVENTS_SHOWN + 50)]
        data = work.build(work.Logs([notice, *later], None, {}, []), NOW, name_check=lambda _t: None)
        self.assertNotIn("notice", [e["kind"] for e in data["events"]], "the morning notice left the shown window")
        self.assertEqual(data["github_notice"], self.KEY)
        self.assertEqual(work_check.gaps(data)["github_notice"], [])
        yesterday = dict(notice, key="portal-github:2026-12-06")
        self.assertEqual(
            work.build(work.Logs([yesterday], None, {}, []), NOW, name_check=lambda _t: None)["github_notice"], ""
        )

    def test_the_count_reads_only_a_delivered_notice(self) -> None:
        base = {"kind": "notice", "at": at("08:00"), "trigger": "portal-github", "key": self.KEY}
        for field, value, want in (("github", "failed", ""), ("portal", "failed", ""), ("github", "sent", self.KEY),
                                   ("portal", "shown", self.KEY)):  # fmt: skip
            data = work.build(work.Logs([base | {field: value}], None, {}, []), NOW, name_check=lambda _t: None)
            self.assertEqual(data["github_notice"], want, f"{field}={value}")
            self.assertEqual(work_check.gaps(data)["github_notice"], [] if want else ["work.json"])
        self.assertEqual(
            work.build(work.Logs([base], None, {}, []), NOW, name_check=lambda _t: None)["github_notice"], ""
        )

    def test_the_count_flags_github_down_with_no_notice(self) -> None:
        self.assertEqual(work_check.gaps({"github": False, "github_notice": ""})["github_notice"], ["work.json"])
        self.assertEqual(work_check.gaps({"github": False, "github_notice": self.KEY})["github_notice"], [])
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


PORCELAIN = """worktree /repo
HEAD 1111
branch refs/heads/main

worktree /repo/.claude/worktrees/agent-a1
HEAD 2222
branch refs/heads/worktree-agent-a1
locked

worktree /repo/.claude/worktrees/odd
HEAD 3333
detached
"""


class UnownedProject(unittest.TestCase):
    def built(self, logs: work.Logs) -> dict[str, Any]:
        return work.build(logs, NOW, name_check=lambda _t: None)

    def unowned(self, data: dict[str, Any]) -> dict[str, Any]:
        (p,) = [p for p in data["projects"] if p["id"] == unowned.ID]
        return p

    def test_an_open_agent_pr_with_no_lane_line_is_an_unowned_lane_and_others_stay_out(self) -> None:
        prs = [pr(5, "agent/claude/audit"), pr(6, "lnevo/mine"), pr(7, "dependabot/pip/x")]
        data = self.built(work.Logs([], prs, {}, []))
        p = self.unowned(data)
        self.assertEqual((p["title"], p["status"], p["page"]), ("Unowned", "running", ""))
        self.assertEqual([(ln["id"], ln["status"], ln["prs"], ln["what"]) for ln in p["lanes"]],
                         [("U-5", "review", [5], "PR 5")])  # fmt: skip
        self.assertEqual(data["unowned"], [6])  # why: the owner's own branch is not agent work
        self.assertFalse(any(work_check.gaps(data).values()), work_check.gaps(data))

    def test_with_no_open_unowned_work_the_project_is_absent_not_done(self) -> None:
        evs = [{"at": at("08:00"), "kind": "worktree", "branch": "agent/claude/gone", "topic": "gone", "text": "w"}]
        prs = [pr(5, "agent/claude/old", "MERGED"), pr(8, "agent/claude/gone", "MERGED")]
        data = self.built(work.Logs(evs, prs, {}, [], trees=[]))
        self.assertNotIn(unowned.ID, [p["id"] for p in data["projects"]])

    def test_a_live_agent_worktree_no_project_names_is_a_running_lane(self) -> None:
        trees = [
            unowned.Tree("agent-a1", "worktree-agent-a1"),
            unowned.Tree("wf_r-1", "worktree-wf_r-1"),  # why: its build note names a project, so it is that lane's
            unowned.Tree("p-l1", "agent/claude/p-l1"),  # why: make wt PROJECT= LANE= named it
            unowned.Tree("owner", "lnevo/sts-line"),
        ]
        evs = [
            {"at": at("08:00"), "kind": "worktree", "branch": "agent/claude/p-l1", "project": "p", "lane": "P-L1"},
            {"at": at("08:01"), "kind": "note", "project": "p", "lane": "P-L2", "eta": "13:00", "worktree": "wf_r-1"},
        ]
        data = self.built(work.Logs(evs, [], {"p": page("active")}, [], trees=trees))
        (ln,) = self.unowned(data)["lanes"]
        self.assertEqual((ln["id"], ln["status"], ln["branch"]), ("U-agent-a1", "running", "worktree-agent-a1"))
        self.assertEqual(ln["what"], "worktree agent-a1, no PR yet")
        self.assertEqual(work_check.gaps(data)["eta"], ["p/P-L1"])  # why: one-off work posts no ETA of its own

    def test_a_lane_run_of_unowned_takes_its_notes_and_keeps_merged_lanes_in_history(self) -> None:
        evs = [{"at": at("08:00"), "kind": "note", "project": "unowned", "lane": "U-9", "eta": "13:00", "text": "r"}]
        prs = [
            pr(9, "agent/claude/x", body="Lane U-9 of unowned\n\nx"),
            pr(4, "agent/claude/y", "MERGED", "Lane U-4 of unowned"),
        ]
        p = self.unowned(self.built(work.Logs(evs, prs, {}, [])))
        got = {ln["id"]: (ln["status"], ln["eta"]) for ln in p["lanes"]}
        self.assertEqual(got, {"U-9": ("review", "13:00"), "U-4": ("merged", "")})

    def test_a_reviewed_one_off_pr_that_merged_ends_its_lane_and_the_project(self) -> None:
        # why: review agents note from the main checkout, so no worktree ties U-<pr> to the PR's branch
        evs = [{"at": at("08:00"), "kind": "note", "project": "unowned", "lane": "U-9", "eta": "13:00", "text": "r"}]
        prs = [pr(9, "agent/claude/x"), pr(5, "agent/claude/old", "MERGED")]
        lanes = [
            (ln["id"], ln["status"], ln["prs"]) for ln in self.unowned(self.built(work.Logs(evs, prs, {}, [])))["lanes"]
        ]
        self.assertEqual(lanes, [("U-9", "review", [9])])  # why: an un-noted merged PR is no lane
        for state in ("MERGED", "CLOSED"):
            with self.subTest(state=state):
                data = self.built(work.Logs(evs, [pr(9, "agent/claude/x", state)], {}, []))
                self.assertNotIn(unowned.ID, [p["id"] for p in data["projects"]])

    def test_a_project_lane_pr_stays_in_its_project(self) -> None:
        prs = [pr(3, "agent/claude/p-l1", body="Lane P-L1 of p\n\nx")]
        data = self.built(
            work.Logs([], prs, {"p": page("active")}, [], trees=[unowned.Tree("p-l1", "agent/claude/p-l1")])
        )
        self.assertNotIn(unowned.ID, [p["id"] for p in data["projects"]])
        (p,) = data["projects"]
        self.assertEqual([(ln.get("id"), ln.get("prs")) for ln in p["lanes"]], [("P-L1", [3])])

    def test_the_worktree_list_skips_the_main_checkout_detached_and_prunable_trees(self) -> None:
        self.assertEqual(unowned.parse_trees(PORCELAIN), [unowned.Tree("agent-a1", "worktree-agent-a1")])
        gone = "\nworktree /repo/.claude/worktrees/gone\nHEAD 4444\nbranch refs/heads/agent/claude/gone\n"
        gone += "prunable gitdir file points to non-existent location\n"
        self.assertEqual(unowned.parse_trees(PORCELAIN + gone), [unowned.Tree("agent-a1", "worktree-agent-a1")])
        ok = unittest.mock.Mock(return_value=subprocess.CompletedProcess([], 0, PORCELAIN, ""))
        self.assertEqual(len(unowned.live_trees(Path("/repo"), ok) or []), 1)
        failed = unittest.mock.Mock(side_effect=subprocess.CalledProcessError(128, ["git"]))
        self.assertIsNone(unowned.live_trees(Path("/repo"), failed))


if __name__ == "__main__":
    unittest.main()
