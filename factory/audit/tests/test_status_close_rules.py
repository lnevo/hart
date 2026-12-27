"""Lane U-L13 of wiki/projects/ux-eight.md: portal states that close by rule, each with its work_check count."""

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
hartlib.root.use("factory/status", "factory/agent", "factory/audit/tests")
import build  # noqa: E402
import close_rules  # noqa: E402
import job_lanes  # noqa: E402
import owner_notify  # noqa: E402
import summary  # noqa: E402
import unowned  # noqa: E402
import work  # noqa: E402
import work_check  # noqa: E402
from test_status_job_lanes import job, projects  # noqa: E402
from test_workflows import HARNESS  # noqa: E402

TZ = timezone(timedelta(hours=-5))
NOW = datetime(2026, 12, 7, 12, 0, tzinfo=TZ)  # why: 2026-12-07 is a Monday, the batch day


def at(hhmm: str) -> str:
    return f"2026-12-07T{hhmm}:00-05:00"


def waves(data: dict[str, Any], kind: str = unowned.ID) -> list[dict[str, Any]]:
    return sorted((p for p in data["projects"] if p.get("wave") == kind), key=lambda p: p["started"])


def record(lane: str, **more: Any) -> dict[str, Any]:
    return job(lane.lower(), lane, project="p", **more)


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
    return f"# P\n\nStatus: {status}\n" + (f"Lead: {coordinator}\n" if coordinator else "") + rest


class ItemOneDone(unittest.TestCase):
    def test_a_done_page_drops_coordinator_and_eta_and_keeps_a_lane_with_an_open_pr(self) -> None:
        eta = {"at": at("08:02"), "kind": "note", "project": "p", "text": "eta", "eta": "13:00"}
        jobs = [record("L1"), record("L2", pr=2, state="review")]
        p = projects([pr(2, "b2")], {"p": page("done (2026-12-07)", "hart-1")}, jobs, [eta])["p"]
        self.assertEqual((p.coordinator, p.eta, p.eta_at), ("", "", ""))
        self.assertEqual({ln.id: ln.status for ln in p.lanes}, {"L1": "closed", "L2": "review"})

    BLOCKED = [
        record("L1", pr=1, state="review", blocked_on={"kind": "ci", "why": "waits on CI"}),
        record("L2", blocked_on={"kind": "owner", "why": "waits on owner"}),
    ]

    def test_a_blocked_lane_with_an_open_pr_keeps_its_state_on_a_done_or_paused_page(self) -> None:
        for status, to in (("done (2026-12-07)", "closed"), ("paused (2026-12-07)", "paused")):
            p = projects([pr(1, "b1")], {"p": page(status)}, self.BLOCKED)["p"]
            got = {ln.id: (ln.status, ln.blocker) for ln in p.lanes}
            self.assertEqual(got["L1"], ("blocked", "waits on CI"), status)
            self.assertEqual(got["L2"][0], to, "a blocked lane with no open PR closes by the page")

    def test_work_check_skips_a_lane_its_open_pr_keeps_as_close_does(self) -> None:
        for status in ("done (2026-12-07)", "paused (2026-12-07)"):
            logs = work.Logs([], [pr(1, "b1")], {"p": page(status)}, [], jobs=job_lanes.Jobs(self.BLOCKED))
            data = json.loads(json.dumps(work.build(logs, NOW, name_check=lambda _t: None)))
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
        p = projects([], {"p": text})["p"]
        self.assertEqual(p.waits, "Waits on the owner: Pick A or B")
        self.assertEqual(close_rules.waits_on("x waits on y.\n", ["Pick"]), "x waits on y.", "a sentence comes first")

    def test_a_project_with_no_lanes_carries_what_it_waits_on(self) -> None:
        text = page("active", rest="\nStage 1 waits on the radio hardware.\n")
        p = projects([], {"p": text})["p"]
        self.assertEqual(p.waits, "Stage 1 waits on the radio hardware.")
        self.assertEqual(work_check.gaps({"projects": [json.loads(json.dumps(work.asdict(p)))]})["no_waits"], [])
        self.assertEqual(
            work_check.gaps({"projects": [{"id": "p", "status": "running", "lanes": []}]})["no_waits"], ["p"]
        )

    def test_a_paused_project_pauses_its_lanes_and_their_etas(self) -> None:
        p = projects([], {"p": page("paused (2026-12-05)")}, [record("S-L0"), record("S-L1", state="ended")])["p"]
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
        p = projects(prs, {"p": page("active")}, evs=evs)["p"]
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
    def test_the_lane_text_names_the_automerge_and_a_leads_land_and_no_monday_batch(self) -> None:
        what = close_rules.DEPENDABOT_WHAT
        self.assertIn("dependabot-automerge", what)
        self.assertIn("make land", what)
        self.assertNotIn("Monday", what)
        self.assertNotIn("dependabot-batch", what)

    def test_dependabot_prs_go_to_the_weekly_lane_and_the_rest_to_unowned(self) -> None:
        prs = [pr(1, "dependabot/pip/x"), pr(2, "someone/else"), pr(3, "dependabot/pip/y", "MERGED")]
        data = work.build(work.Logs([], prs, {}, []), NOW, name_check=lambda _t: None)
        (dep,) = waves(data, "dependabot")
        (lane,) = dep["lanes"]
        self.assertEqual(
            (lane["id"], lane["status"], lane["prs"]), ("weekly", "queued", [1, 3]), "one wave: they overlap"
        )
        self.assertEqual((lane["eta"], lane["eta_at"]), ("", ""), "no batch runs, so no ETA")
        self.assertEqual([ln["prs"] for p in waves(data) for ln in p["lanes"]], [[2]])
        self.assertEqual(work_check.gaps(data)["unowned"], [])
        self.assertEqual(work_check.gaps(data | {"projects": [dep]})["unowned"], ["#2"])

    def test_no_dependabot_pr_and_no_batch_run_shows_no_batch_project(self) -> None:
        data = work.build(work.Logs([], [pr(2, "someone/else")], {}, []), NOW, name_check=lambda _t: None)
        self.assertEqual([p["id"] for p in data["projects"]], [unowned.ID])

    def test_an_old_batch_event_does_not_set_the_open_wave_lane_or_an_eta(self) -> None:
        evs = [{"at": at("10:30"), "kind": "lane", "project": "dependabot", "lane": "weekly", "status": "running"}]
        data = work.build(work.Logs(evs, [pr(1, "dependabot/pip/x")], {}, []), NOW, name_check=lambda _t: None)
        (dep,) = waves(data, "dependabot")
        self.assertEqual((dep["lanes"][0]["status"], dep["lanes"][0]["eta"]), ("queued", ""))
        self.assertEqual(work_check.gaps(data)["eta"], [])

    def test_a_running_batch_ends_once_no_dependabot_pr_is_open(self) -> None:
        evs = [{"at": at("08:00"), "kind": "lane", "project": "dependabot", "lane": "weekly", "status": "running"}]
        data = work.build(
            work.Logs(evs, [pr(1, "dependabot/pip/x", "MERGED")], {}, []), NOW, name_check=lambda _t: None
        )
        (dep,) = waves(data, "dependabot")
        self.assertEqual((dep["lanes"][0]["status"], dep["lanes"][0]["eta"]), ("merged", ""))
        self.assertEqual(dep["status"], "done", "no Dependabot PR left open closes the wave")
        found = work_check.gaps(data)
        self.assertEqual((found["all_merged"], found["done_shows"]), ([], []))

    def test_with_no_dependabot_pr_a_batch_event_opens_no_wave(self) -> None:
        evs = [{"at": at("08:00"), "kind": "lane", "project": "dependabot", "lane": "weekly", "status": "blocked"}]
        data = work.build(work.Logs(evs, [], {}, []), NOW, name_check=lambda _t: None)
        self.assertEqual(waves(data, "dependabot"), [])
        data = work.build(work.Logs(evs, [pr(4, "dependabot/pip/z")], {}, []), NOW, name_check=lambda _t: None)
        (dep,) = waves(data, "dependabot")
        self.assertEqual(
            (dep["status"], dep["lanes"][0]["status"]), ("running", "queued"), "a new PR opens the next wave"
        )


@unittest.skipUnless(shutil.which("node"), "node is not installed")
class ItemFiveLaneEtaSteps(unittest.TestCase):
    def test_review_start_and_each_fix_round_post_the_lane_eta(self) -> None:
        finding = {"file": "factory/agent/x.py", "line": 3, "severity": "important", "summary": "bad", "scenario": "s"}
        built = {"pr": 5, "head": "a" * 40, "files": ["factory/agent/x.py"], "summary": "s", "left": ""}
        answers = {"build": built, "review": {"findings": [finding]}, "verify": {"verdict": "CONFIRMED", "evidence": "e"},
                   "fix": {**built, "head": "b" * 40}, "re-review": {"findings": [], "head": "b" * 40}}  # fmt: skip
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
    # why: lane HK-L5: no portal-github notice; GitHub unread is a handling line (decision 4 of housekeeping-rest)

    def setUp(self) -> None:
        self.dir = Path(tempfile.mkdtemp())
        self.addCleanup(shutil.rmtree, self.dir)
        self.stamp = self.dir / "last-build.json"

    def after(self, github: bool, now: datetime) -> list[str]:
        gh_broken = unittest.mock.Mock(side_effect=AssertionError("the build's stamp never calls gh"))
        with (
            unittest.mock.patch.object(owner_notify, "run_cmd", gh_broken),
            unittest.mock.patch.object(owner_notify.events, "append") as append,
        ):
            lines = owner_notify.after_build(github, now, self.stamp)
        self.assertEqual(append.call_args_list, [], "the minute build raises no notice")
        return lines

    def test_github_unreachable_writes_only_the_stamp(self) -> None:
        self.assertEqual(self.after(False, NOW), [])
        self.assertEqual(json.loads(self.stamp.read_text()), {"built": NOW.isoformat(), "github": False})

    def test_the_first_build_after_a_mac_sleep_raises_no_stale_notice(self) -> None:
        for later in (timedelta(0), timedelta(minutes=1), timedelta(minutes=30), timedelta(hours=9)):
            self.assertEqual(self.after(True, NOW + later), [])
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
        self.assertEqual((found, seen.exists()), ([], False), "owner_notify.py check --dry-run changes nothing")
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

    def test_needs_attention_holds_only_waiting_questions(self) -> None:
        down = {"github": False, "projects": []}
        data = summary.build(down, None, NOW)
        self.assertEqual(data["attention"], [], "GitHub unread is not a question for the owner")
        self.assertIn(summary.GITHUB_NOTICE_TEXT, [h["text"] for h in data["handling"]])
        self.assertNotIn("github_notice", work_check.gaps(down))
        self.assertNotIn("github_notice", work.build(work.Logs([], None, {}, []), NOW, name_check=lambda _t: None))


@unittest.skipUnless(shutil.which("node"), "node is not installed")
class OnThePage(unittest.TestCase):
    def test_a_paused_lane_is_not_open_and_a_project_with_no_lanes_shows_what_it_waits_on(self) -> None:
        js = (ROOT / "factory/status/site/work/projects.js").read_text()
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


class OtherProject(unittest.TestCase):
    def test_a_pr_that_names_no_lane_shows_in_other_which_is_done_once_none_is_open(self) -> None:
        prs = [pr(5, "agent/claude/audit"), pr(6, "lnevo/mine"), pr(7, "dependabot/pip/x")]
        data = work.build(work.Logs([], prs, {}, []), NOW, name_check=lambda _t: None)
        (p,) = waves(data)
        self.assertEqual((p["status"], p["page"], p["ended"]), ("running", "", ""))
        got = [(ln["id"], ln["status"], ln["prs"], ln["what"]) for ln in p["lanes"]]
        self.assertEqual(got, [("U-5", "review", [5], "PR 5"), ("U-6", "review", [6], "PR 6")])
        self.assertFalse(any(work_check.gaps(data).values()), work_check.gaps(data))
        p = projects([pr(5, "agent/claude/old", "MERGED"), pr(8, "agent/claude/gone", "MERGED")], {})[unowned.ID]
        self.assertEqual((p.status, bool(p.ended), len(p.lanes)), ("done", True, 2))

    def test_a_takeover_worktree_is_its_projects_work_and_no_lane_of_it(self) -> None:
        # why: W5 of archive/history/wiki/projects/platform-modularity.md; make takeover's job runs make wt with no PROJECT=
        branch = "agent/claude/takeover-p-20261207-093233"
        made = {"at": at("09:32"), "kind": "worktree", "branch": branch, "text": "w"}
        body = "Lane Takeover-20261207093233 of wiki/projects/p.md: hart-b1 takes over as coordinator."
        cases = {
            "worktree, no PR yet": ([made], []),
            "worktree and its PR": ([made], [pr(7, branch, body=body)]),
            "its PR, no worktree event": ([], [pr(7, branch, body=body)]),
        }
        for name, (evs, prs) in cases.items():
            with self.subTest(name):
                p = projects(prs, {"p": page("active")}, evs=evs)["p"]
                self.assertEqual((p.lanes, p.timeline), ([], evs), "a takeover is no lane row")

    def test_the_takeover_branch_rule_reads_the_slug_of_a_takeover_branch(self) -> None:
        for slug in ("p", "platform-modularity"):
            branch = f"agent/claude/takeover-{slug}-20261207-093233"
            self.assertEqual(close_rules.takeover_project(branch, {slug}), slug)
            self.assertEqual(close_rules.takeover_project(branch, {"other"}), "", "a project with no page")
        self.assertEqual(close_rules.takeover_project("agent/claude/takeover-p", {"p"}), "")


if __name__ == "__main__":
    unittest.main()
