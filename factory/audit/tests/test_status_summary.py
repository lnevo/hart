import io
import json
import os
import shutil
import subprocess
import sys
import time
import unittest
import unittest.mock
from contextlib import redirect_stderr
from datetime import datetime, timedelta, timezone, UTC
from pathlib import Path

sys.path[:0] = [
    str(p / "tools/hartlib/src") for p in Path(__file__).resolve().parents if (p / "tools/hartlib/src").is_dir()
][:1] or sys.exit(f"no tools/hartlib/src above {__file__}")
import hartlib.root  # noqa: E402

hartlib.root.use("factory/status", "factory/agent")
import lane_row  # noqa: E402
import summary  # noqa: E402
import work  # noqa: E402

TZ = timezone(timedelta(hours=-5))
NOW = datetime(2026, 12, 5, 12, 0, tzinfo=TZ)
PAGE = (
    "# Process reset\n\nStatus: active\n\nThe owner asked for fewer rules. Goals: a fast factory and better code. "
    "More text follows here.\n\n## Waiting on the owner\n\n- Pick A or B for the audit prune\n- [Merge order](x.md): "
    "**strict** or not\n\n## Lanes\n\n- not a question\n"
)
DONE_PAGE = "# Old project\n\nStatus: done (2026-11-30)\n\n## Waiting on the owner\n\n- stale question\n"
SCORES = {
    "categories": [
        {
            "id": "code",
            "title": "Code",
            "scale": 4,
            "scores": [{"date": "2026-12-01", "value": 3.0}, {"date": "2026-12-02", "value": 3.3}],
        },
        {
            "id": "ux",
            "title": "UX",
            "scale": 10,
            "scores": [{"date": "2026-12-01", "value": 8.0}, {"date": "2026-12-02", "value": 7.2}],
        },
        {
            "id": "ax",
            "title": "AX",
            "scale": 10,
            "scores": [{"date": "2026-12-01", "value": 8.8}, {"date": "2026-12-02", "value": 8.8}],
        },
        {"id": "data", "title": "Data", "scale": 10, "scores": [{"date": "2026-12-02", "value": 9.4}]},
    ]
}


def utc(hhmm: str, day: str = "2026-12-05") -> str:
    return f"{day}T{hhmm}:00Z"


def at(hhmm: str, day: str = "2026-12-05") -> str:
    return datetime.fromisoformat(f"{day}T{hhmm}:00").replace(tzinfo=TZ).isoformat()


def pr(number, branch, state, body="", merged=None, checks=None, created="2026-12-05T14:00:00Z", head=""):
    return {
        "number": number,
        "title": f"PR {number}",
        "state": state,
        "headRefName": branch,
        "createdAt": created,
        "mergedAt": merged,
        "closedAt": merged,
        "url": f"https://example.invalid/{number}",
        "isDraft": False,
        "body": body,
        "statusCheckRollup": checks or [],
        "headRefOid": head,
    }


def run_check(conclusion, status="COMPLETED", name="check"):
    return {"__typename": "CheckRun", "status": status, "conclusion": conclusion, "name": name}


ORDER = "random order and changed-line coverage"


def lane_body(lane: str, page: str = "process-reset") -> str:
    return f"Lane {lane} of wiki/projects/{page}.md: the work\n\nMore."


class NewYorkClock(unittest.TestCase):
    def setUp(self):
        old = os.environ.get("TZ")
        os.environ["TZ"] = "America/New_York"
        time.tzset()

        def back():
            if old is None:
                os.environ.pop("TZ", None)
            else:
                os.environ["TZ"] = old
            time.tzset()

        self.addCleanup(back)


class PageFieldsTest(unittest.TestCase):
    def test_goal_is_the_first_prose_cut_to_whole_sentences(self):
        self.assertEqual(
            summary.page_goal(PAGE), "The owner asked for fewer rules. Goals: a fast factory and better code."
        )

    def test_a_goal_field_wins_and_links_and_bold_are_plain(self):
        text = "# P\n\nStatus: active\nGoal: **Ship** the [portal](x.md) summary.\n\nOther prose.\n"
        self.assertEqual(summary.page_goal(text), "Ship the portal summary.")

    def test_a_long_goal_is_cut_at_a_word(self):
        goal = summary.page_goal("# P\n\n" + "word " * 100)
        self.assertLessEqual(len(goal), summary.GOAL_CHARS + 1)
        self.assertTrue(goal.endswith("word…"))

    def test_no_prose_before_the_first_section_is_no_goal(self):
        self.assertEqual(summary.page_goal("# P\n\nStatus: active\n\n- **Owner:** x\n\n## A\n\nProse.\n"), "")

    def test_a_multi_sentence_goal_line_is_read_whole(self):
        goal = "Give every project its own page. Show the goal and the lanes on it. Keep the summary to one line."
        self.assertEqual(summary.page_goal(f"# P\n\nStatus: active\nGoal: {goal}\n\n## A\n"), goal)

    def test_next_eta_is_the_earliest_of_the_unfinished_lanes(self):
        def lane(status, eta_at):
            return {"status": status, "eta_at": eta_at}

        lanes = [lane("merged", "2026-12-05T08:00:00-05:00"), lane("running", "2026-12-05T15:00:00-05:00")]
        lanes += [lane("blocked", "2026-12-05T13:00:00-05:00"), lane("queued", "")]
        self.assertEqual(summary.next_eta([{"lanes": lanes}]), "2026-12-05T13:00:00-05:00")
        self.assertEqual(summary.next_eta([{"lanes": [lane("merged", "2026-12-05T08:00:00-05:00")]}]), "")

    def test_owner_questions_are_the_bullets_of_the_section(self):
        self.assertEqual(
            summary.owner_questions(PAGE), ["Pick A or B for the audit prune", "Merge order: strict or not"]
        )
        self.assertEqual(summary.owner_questions("# P\n\n## Owner decisions\n\n- taken\n"), [])


class ChecksStateTest(unittest.TestCase):
    def test_rollup_words(self):
        self.assertEqual(summary.checks_state([]), "")
        self.assertEqual(summary.checks_state([run_check("SUCCESS"), run_check("SKIPPED")]), "pass")
        self.assertEqual(summary.checks_state([run_check("SUCCESS"), run_check(None, "IN_PROGRESS")]), "pending")
        self.assertEqual(summary.checks_state([run_check("FAILURE"), run_check(None, "QUEUED")]), "fail")
        self.assertEqual(
            summary.checks_state([{"__typename": "StatusContext", "context": "check", "state": "ERROR"}]), "fail"
        )


class CardGradesTest(unittest.TestCase):
    def test_letters_and_trends_from_the_scores(self):
        got = {c["id"]: (c["letter"], c["trend"], c["before"]) for c in summary.card_grades(SCORES)}
        self.assertEqual(
            got,
            {
                "code": ("B-", "up", "C"),
                "ux": ("C-", "down", "B-"),
                "ax": ("B+", "flat", "B+"),
                "data": ("A", "first", ""),
            },
        )

    def test_a_second_score_the_same_day_is_compared_with_the_day_before(self):
        same_day = [{"date": "2026-12-07", "value": 9.0}, {"date": "2026-12-08", "value": 9.0},
                    {"date": "2026-12-08", "value": 9.0}]  # fmt: skip
        cats = {"categories": [{"id": "p", "title": "P", "scale": 10, "scores": same_day}]}
        self.assertEqual(summary.card_grades(cats)[0]["trend"], "flat")
        same_day[1]["value"] = 8.0
        self.assertEqual(summary.card_grades(cats)[0]["trend"], "flat")
        same_day[0]["value"] = 8.5
        self.assertEqual(summary.card_grades(cats)[0]["trend"], "up")

    def test_no_scores_is_no_cards(self):
        self.assertEqual(summary.card_grades(None), [])

    def test_the_days_measure_is_the_headline(self):
        # why: 2026-12-09: the home page chips kept the recorded score after the Work page moved to the day's measure
        daily = {
            "at": "2026-12-03T12:00:00-05:00",
            "cards": {"ux": {"value": 8.4567}, "code": {"value": 2.0, "incomplete": ["x"]}},
        }
        got = {c["id"]: (c["value"], c["trend"]) for c in summary.card_grades(SCORES, daily)}
        self.assertEqual(got["ux"], (8.457, "up"))  # why: compared with the last recorded day before the measure
        self.assertEqual(got["code"], (3.3, "up"))  # why: an incomplete measure falls back to the recorded score
        self.assertEqual(
            summary.card_now(SCORES["categories"][1], daily), {"value": 8.457, "date": "2026-12-03", "measured": True}
        )
        self.assertEqual(summary.card_now(SCORES["categories"][1], None)["measured"], False)


class MainStateTest(unittest.TestCase):
    def test_green_red_running_and_unknown(self):
        self.assertEqual(summary.main_state(None)["state"], "unknown")
        red = summary.main_state(
            {"status": "in_progress", "done_conclusion": "failure", "done_at": "t", "done_url": "u"}
        )
        self.assertEqual((red["state"], red["at"], red["url"], red["running"]), ("red", "t", "u", True))
        self.assertEqual(summary.main_state({"status": "completed", "done_conclusion": "success"})["state"], "green")

    def test_main_ci_reports_the_last_completed_run(self):
        runs = [
            {"conclusion": None, "status": "in_progress", "createdAt": utc("16:20"), "updatedAt": utc("16:21")},
            {"conclusion": "failure", "status": "completed", "createdAt": utc("16:00"), "updatedAt": utc("16:09")},
        ]
        runs[1]["url"] = "u2"

        def run(cmd, **kw):
            return subprocess.CompletedProcess(cmd, 0, json.dumps(runs) if cmd[0] == "gh" else "3\n", "")

        got = work.main_ci(run, NOW)
        assert got is not None
        self.assertEqual((got["done_conclusion"], got["done_url"]), ("failure", "u2"))
        self.assertEqual(datetime.fromisoformat(got["done_at"]), datetime(2026, 12, 5, 16, 0, tzinfo=UTC))

    def test_main_ci_skips_cancelled_skipped_and_neutral_runs(self):
        runs = [
            {"conclusion": "cancelled", "status": "completed", "createdAt": utc("16:20"), "updatedAt": utc("16:21")},
            {"conclusion": "skipped", "status": "completed", "createdAt": utc("16:10"), "updatedAt": utc("16:10")},
            {"conclusion": "neutral", "status": "completed", "createdAt": utc("16:05"), "updatedAt": utc("16:05")},
            {"conclusion": "success", "status": "completed", "createdAt": utc("16:00"), "updatedAt": utc("16:09")},
        ]
        runs[3]["url"] = "u4"

        def run(cmd, **kw):
            return subprocess.CompletedProcess(cmd, 0, json.dumps(runs) if cmd[0] == "gh" else "3\n", "")

        got = work.main_ci(run, NOW)
        assert got is not None
        self.assertEqual((got["done_conclusion"], got["done_url"], got["median_min"]), ("success", "u4", 9.0))
        self.assertEqual(summary.main_state(got)["state"], "green")

    def test_nightly_ci_reads_mains_newest_nightly_run_with_a_verdict(self):
        runs = [
            {"conclusion": "cancelled", "createdAt": utc("06:50"), "url": "n1"},
            {"conclusion": "failure", "createdAt": utc("06:41"), "url": "n2"},
            {"conclusion": "success", "createdAt": utc("06:41", "2026-12-04"), "url": "n3"},
        ]
        calls = []

        def run(cmd, **kw):
            calls.append(cmd)
            return subprocess.CompletedProcess(cmd, 0, json.dumps(runs), "")

        got = work.nightly_ci(run)
        assert got is not None
        self.assertEqual((got["conclusion"], got["url"]), ("failure", "n2"))
        (cmd,) = calls
        self.assertEqual(cmd[cmd.index("--workflow") + 1], "nightly.yml")
        self.assertEqual(cmd[cmd.index("--branch") + 1], "main")

    def test_nightly_ci_sees_a_red_run_behind_a_day_of_cancelled_slots(self):
        runs = [{"conclusion": "cancelled", "createdAt": utc("06:41"), "url": f"c{i}"} for i in range(15)]
        runs.append({"conclusion": "failure", "createdAt": utc("06:41", "2026-12-04"), "url": "red"})

        def run(cmd, **kw):
            limit = int(cmd[cmd.index("--limit") + 1])
            return subprocess.CompletedProcess(cmd, 0, json.dumps(runs[:limit]), "")

        got = work.nightly_ci(run)
        assert got is not None
        self.assertEqual((got["conclusion"], got["url"]), ("failure", "red"))

    def test_nightly_ci_is_none_with_no_run_or_no_github(self):
        def empty(cmd, **kw):
            return subprocess.CompletedProcess(cmd, 0, "[]", "")

        def down(cmd, **kw):
            raise subprocess.CalledProcessError(1, cmd)

        self.assertIsNone(work.nightly_ci(empty))
        self.assertIsNone(work.nightly_ci(down))

    def test_main_ci_carries_the_nightly_run(self):
        def run(cmd, **kw):
            if cmd[0] != "gh":
                return subprocess.CompletedProcess(cmd, 0, "3\n", "")
            nightly = "nightly.yml" in cmd
            row = {
                "conclusion": "failure" if nightly else "success",
                "status": "completed",
                "url": "n" if nightly else "p",
            }
            row |= {"createdAt": utc("06:41"), "updatedAt": utc("06:50")}
            return subprocess.CompletedProcess(cmd, 0, json.dumps([row]), "")

        got = work.main_ci(run, NOW)
        assert got is not None
        self.assertEqual((got["done_conclusion"], got["nightly"]["conclusion"]), ("success", "failure"))

    def test_a_red_nightly_run_is_handled_like_a_red_main(self):
        green = {"status": "completed", "done_conclusion": "success", "done_url": "p"}
        red = summary.main_state(green | {"nightly": {"conclusion": "failure", "url": "n"}})
        self.assertEqual((red["state"], red["nightly_red"]), ("green", True))
        self.assertEqual(
            summary.handling({}, red),
            [{"kind": "main", "text": "main's nightly random-order run failed", "url": "n"}],
        )
        for nightly in (None, {"conclusion": "success", "url": "n"}):
            state = summary.main_state(green | {"nightly": nightly})
            self.assertEqual((state["nightly_red"], summary.handling({}, state)), (False, []))


class PrLaneTest(unittest.TestCase):
    def test_the_lane_line_must_open_the_body(self):
        self.assertEqual(work.pr_lane(pr(1, "b", "OPEN", lane_body("P-L32"))), ("process-reset", "P-L32"))
        self.assertEqual(
            work.pr_lane(pr(1, "b", "MERGED", "Lane P-L7 (stage 2, factory/audit) of wiki/projects/process-reset.md")),
            ("process-reset", "P-L7"),
        )
        self.assertIsNone(work.pr_lane(pr(1, "b", "OPEN", "Fixes a bug.\n\n" + lane_body("P-L32"))))
        self.assertIsNone(work.pr_lane(pr(1, "b", "OPEN", "Lane P-L1 of the process reset")))
        self.assertIsNone(work.pr_lane(pr(1, "b", "CLOSED", lane_body("P-L32"))))

    def test_the_slug_form_names_the_lane(self):
        self.assertEqual(
            work.pr_lane(pr(1, "b", "OPEN", "Lane P-L28 of process-reset\n\nOne hand-off.")), ("process-reset", "P-L28")
        )


class CoordinatorTest(NewYorkClock):
    def test_a_takeover_event_newer_than_the_page_line_names_the_coordinator(self):
        page = PAGE.replace("Status: active\n", "Status: active\nLead: hart-43, since 2026-12-05 08:00\n")
        evs = [{"at": at("09:00"), "kind": "coordinator", "project": "process-reset", "name": "hart-a7"}]
        (p,) = work.build_projects(evs, [], {"process-reset": page})
        self.assertEqual(p.coordinator, "hart-a7, since 2026-12-05 09:00")
        (p,) = work.build_projects([], [], {"process-reset": page})
        self.assertEqual(p.coordinator, "hart-43, since 2026-12-05 08:00")


class PrLanesInProjectsTest(NewYorkClock):
    def test_lanes_come_from_the_prs_that_name_them(self):
        prs = [
            pr(10, "agent/claude/a1", "OPEN", lane_body("P-L32")),
            pr(11, "agent/claude/a2", "MERGED", lane_body("P-L7"), merged=utc("15:00")),
            pr(12, "agent/claude/a3", "OPEN", lane_body("P-L7")),
            pr(13, "agent/claude/a4", "MERGED", lane_body("P-L9"), merged=utc("15:30")),
            pr(14, "agent/claude/a5", "OPEN", lane_body("X-L1", "no-such-page")),
        ]
        projects = work.build_projects([], prs, {"process-reset": PAGE})
        (p,) = projects
        lanes = {ln.id: (ln.status, ln.prs) for ln in p.lanes}
        self.assertEqual(lanes, {"P-L32": ("review", [10]), "P-L7": ("review", [11, 12]), "P-L9": ("merged", [13])})
        self.assertEqual((p.goal, p.questions[0]), (summary.page_goal(PAGE), "Pick A or B for the audit prune"))
        self.assertEqual(next(ln for ln in p.lanes if ln.id == "P-L32").text, "PR 10")

    def test_a_lane_tag_from_make_wt_wins_over_the_pr_line(self):
        evs = [
            {
                "at": at("09:00"),
                "kind": "worktree",
                "branch": "b1",
                "topic": "t",
                "project": "process-reset",
                "lane": "P-L3",
            }
        ]
        (p,) = work.build_projects(evs, [pr(1, "b1", "OPEN", lane_body("P-L99"))], {"process-reset": PAGE})
        self.assertEqual([ln.id for ln in p.lanes], ["P-L3"])

    def test_a_worktree_started_after_the_last_merge_keeps_the_lane_running(self):
        # why: 2026-12-10: W3's next PR had a worktree but no PR yet, and the portal showed the lane merged
        def wt(t: str, branch: str) -> dict:
            return {
                "at": at(t),
                "kind": "worktree",
                "branch": branch,
                "topic": branch,
                "project": "process-reset",
                "lane": "P-L3",
            }

        merged = pr(1, "b1", "MERGED", merged=utc("14:30"))
        (p,) = work.build_projects([wt("09:00", "b1"), wt("10:00", "b2")], [merged], {"process-reset": PAGE})
        self.assertEqual(p.lanes[0].status, "running")
        (p,) = work.build_projects([wt("09:00", "b1")], [merged], {"process-reset": PAGE})
        self.assertEqual(p.lanes[0].status, "merged", "the merged branch is the lane's latest: merged")


class LandsStoppedTest(unittest.TestCase):
    def test_a_stopped_land_counts_while_its_pr_is_open_and_not_landed_since(self):
        evs = [
            {"at": at("09:00"), "kind": "land", "text": "STOP: check failed", "pr": 1, "exit": 1},
            {"at": at("09:00"), "kind": "land", "text": "STOP: conflicts", "pr": 2, "exit": 1},
            {"at": at("09:30"), "kind": "merge", "text": "merged", "pr": 2},
            {"at": at("09:00"), "kind": "land", "text": "STOP: x", "pr": 3, "exit": 1},
        ]
        prs = [pr(1, "b1", "OPEN"), pr(2, "b2", "OPEN"), pr(3, "b3", "MERGED", merged=utc("15:00"))]
        self.assertEqual(
            work.lands_stopped(evs, prs),
            [{"pr": 1, "at": at("09:00"), "text": "STOP: check failed", "url": "https://example.invalid/1"}],
        )

    def test_a_stop_on_an_old_head_is_dropped(self):
        evs = [
            {"at": at("09:00"), "kind": "land", "text": "STOP: `check` on 0d37da4dd38c ended failure", "pr": 1},
            {"at": at("09:00"), "kind": "land", "text": "STOP: `check` on aaaaaaaaaaaa ended failure", "pr": 2},
        ]
        prs = [pr(1, "b1", "OPEN", head="ffff" + "0" * 36), pr(2, "b2", "OPEN", head="aaaaaaaaaaaa" + "0" * 28)]
        self.assertEqual([s["pr"] for s in work.lands_stopped(evs, prs)], [2])

    def test_only_the_latest_land_event_counts_and_a_closed_pr_drops(self):
        evs = [
            {"at": at("09:00"), "kind": "land", "text": "STOP: a", "pr": 1},
            {"at": at("09:10"), "kind": "land", "text": "STOP: b", "pr": 1},
            {"at": at("09:00"), "kind": "land", "text": "STOP: c", "pr": 2},
        ]
        got = work.lands_stopped(evs, [pr(1, "b1", "OPEN"), pr(2, "b2", "CLOSED")])
        self.assertEqual([(s["pr"], s["text"]) for s in got], [(1, "STOP: b")])


class AttentionChecksTest(NewYorkClock):
    def test_failed_checks_list_only_open_prs_with_a_failing_current_head(self):
        prs = [
            pr(1, "b1", "OPEN", checks=[run_check("FAILURE")]),
            pr(2, "b2", "MERGED", checks=[run_check("FAILURE")], merged=utc("15:00")),
            pr(3, "b3", "CLOSED", checks=[run_check("FAILURE")]),
            pr(4, "b4", "OPEN", checks=[run_check("SUCCESS")]),
        ]
        w = work.build(work.Logs([], prs, {}, [], main=None, archived={}), NOW)
        got = summary.build(w, None, NOW)
        self.assertEqual([a["text"][:2] for a in got["handling"]], ["#1"])
        self.assertEqual(got["attention"], [])

    def test_a_failed_warn_only_job_is_a_row_note_not_a_handling_item(self):
        prs = [
            pr(5, "dependabot/pip/x", "OPEN", checks=[run_check("SUCCESS"), run_check("FAILURE", name=ORDER)]),
            pr(6, "b6", "OPEN", checks=[run_check("FAILURE"), run_check("FAILURE", name=ORDER)]),
        ]
        w = work.build(work.Logs([], prs, {}, [], main=None, archived={}), NOW)
        rows = {p["number"]: (p["checks"], p["warned"]) for p in w["open_prs"]}
        self.assertEqual(rows, {5: ("pass", [ORDER]), 6: ("fail", [ORDER])})
        self.assertEqual([a["url"][-2:] for a in summary.build(w, None, NOW)["handling"]], ["/6"])

    def test_only_the_required_check_sets_the_state(self):
        self.assertEqual(summary.checks_state([run_check("FAILURE", name=ORDER)]), "pending")
        self.assertEqual(summary.checks_state([run_check("SUCCESS"), run_check(None, "QUEUED", ORDER)]), "pass")
        self.assertEqual(summary.checks_state([run_check("CANCELLED"), run_check("SUCCESS", name="guards")]), "fail")
        self.assertEqual(summary.checks_warned([run_check("FAILURE"), run_check("SUCCESS", name=ORDER)]), [])


class LaneNotesTest(NewYorkClock):
    BRANCH = "agent/claude/l1"

    def lane_status(self, notes, prs=()):
        start = {"at": at("07:00"), "kind": "worktree", "project": "process-reset", "lane": "L1", "branch": self.BRANCH}
        evs = [start] + [{"at": at(t), "kind": "note", "project": "process-reset", "lane": "L1", **n} for t, n in notes]
        (p,) = [x for x in work.build_projects(evs, list(prs), {"process-reset": PAGE}) if x.id == "process-reset"]
        return next(ln for ln in p.lanes if ln.id == "L1")

    def merged_pr(self, number=5):
        return {
            "number": number,
            "state": "MERGED",
            "headRefName": self.BRANCH,
            "title": "x",
            "body": "",
            "createdAt": at("07:30"),
            "mergedAt": at("08:30"),
        }

    def test_a_blocker_stays_until_a_later_note_or_a_merge(self):
        self.assertEqual(self.lane_status([("08:00", {"text": "q", "blocker": "x"})]).status, "blocked")
        later = self.lane_status(
            [("08:00", {"text": "q", "blocker": "x"}), ("09:00", {"text": "going", "eta": "10:00"})]
        )
        self.assertEqual((later.status, later.blocker), ("running", ""))
        notes = [("08:00", {"text": "q", "blocker": "x"}), ("09:00", {"text": "merged #5"})]
        self.assertEqual(self.lane_status(notes, [self.merged_pr()]).status, "merged")
        both = self.lane_status([("09:00", {"text": "merged #5; waiting", "blocker": "owner"})], [self.merged_pr()])
        self.assertEqual((both.status, both.blocker), ("merged", ""))

    def test_a_merged_note_without_its_own_merged_pr_does_not_merge_the_lane(self):
        notes = [("09:00", {"text": "part 1 merged #5"})]
        self.assertEqual(self.lane_status(notes).status, "running", "GitHub lists no PR of the lane")
        still_open = {**self.merged_pr(), "state": "OPEN", "mergedAt": None}
        self.assertEqual(self.lane_status(notes, [still_open]).status, "review", "#5 is still open")
        other = {**self.merged_pr(6), "headRefName": "agent/claude/other"}
        self.assertEqual(self.lane_status(notes, [other]).status, "running", "#6 merged on another lane's branch")


class SummaryTest(NewYorkClock):
    def test_counts_handling_and_waiting_from_prs_scores_and_events(self):
        evs = [
            {
                "at": at("08:00"),
                "kind": "worktree",
                "branch": "w1",
                "topic": "w",
                "project": "process-reset",
                "lane": "P-L40",
            },
            {"at": at("10:00"), "kind": "land", "text": "STOP: check failed", "pr": 21, "exit": 1},
        ]
        fail = [run_check("FAILURE")]
        prs = [
            pr(20, "a1", "MERGED", lane_body("P-L1"), merged=utc("15:00")),
            pr(21, "a2", "OPEN", lane_body("P-L2"), checks=fail),
            pr(22, "a3", "MERGED", lane_body("P-L3"), merged=utc("15:00", "2026-12-03")),
            pr(23, "a4", "OPEN", lane_body("P-L4")),
        ]
        pages = {"process-reset": PAGE, "old": DONE_PAGE}
        main = {"status": "completed", "done_conclusion": "failure", "done_at": at("11:00"), "done_url": "run-url"}
        data = json.loads(json.dumps(work.build(work.Logs(evs, prs, pages, [], main=main), NOW)))
        got = summary.build(data, SCORES, NOW)
        (line,) = got["projects"]
        self.assertEqual(line["lanes"], {"running": ["P-L40"], "review": ["P-L4", "P-L2"], "merged": ["P-L1", "P-L3"]})
        self.assertEqual(got["totals"], {"running": 1, "review": 2, "blocked": 0, "merged_today": 1})
        self.assertEqual(line["merged_today"], ["P-L1"])
        self.assertEqual(got["main"]["state"], "red")
        self.assertEqual(
            [(a["kind"], a["url"]) for a in got["handling"]],
            [
                ("main", "run-url"),
                ("checks", "https://example.invalid/21"),
                ("land", "https://example.invalid/21"),
                ("data", ""),  # why: PAGE has no Lanes table, so no lane has a description
            ],
        )
        self.assertEqual(got["attention"], [])
        self.assertEqual([q["text"] for q in got["waiting"]], summary.owner_questions(PAGE))
        self.assertEqual([c["id"] for c in got["cards"]], ["code", "ux", "ax", "data"])

    def test_nothing_needs_attention_on_a_quiet_day(self):
        main = {"status": "completed", "done_conclusion": "success", "done_at": at("11:00"), "done_url": "u"}
        data = json.loads(json.dumps(work.build(work.Logs([], [], {"process-reset": PAGE}, [], main=main), NOW)))
        got = summary.build(data, None, NOW)
        self.assertEqual((got["attention"], got["handling"], got["main"]["state"], got["cards"]), ([], [], "green", []))
        self.assertEqual(got["totals"], {"running": 0, "review": 0, "blocked": 0, "merged_today": 0})

    def test_needs_attention_lists_only_decisions_waiting_for_the_owner(self):
        waiting = {
            "id": "D1206-ab12",
            "at": at("09:00"),
            "project": "process-reset",
            "lane": "P-L27",
            "session": "hart-01",
            "text": "Keep the old desk?",
            "options": ["Yes", "No"],
        }
        data = {
            "projects": [
                # why: work.build gives a project with no lanes its waits line and lists an open PR in no lane as unowned
                {
                    "id": "process-reset",
                    "title": "Process reset",
                    "page": "p",
                    "status": "running",
                    "lanes": [],
                    "waits": "Waits on the owner: Keep the old desk?",
                }  # fmt: skip
            ],
            "open_prs": [{"number": 7, "title": "t", "url": "u7", "checks": "fail"}],
            "unowned": [7],
            "lands_stopped": [{"pr": 8, "text": "no review line", "url": "u8"}],
            "decisions": [waiting, waiting | {"id": "D1206-cd34", "project": "gone", "lane": ""}],
        }
        got = summary.build(data, None, NOW)
        self.assertEqual(
            got["attention"],
            [
                {"kind": "decision", "text": "Process reset P-L27: Keep the old desk?", "url": "#decision-D1206-ab12"},
                {"kind": "decision", "text": "gone: Keep the old desk?", "url": "#decision-D1206-cd34"},
            ],
        )
        self.assertEqual([d["id"] for d in got["decisions"]], ["D1206-ab12", "D1206-cd34"])
        self.assertEqual(
            got["handling"],
            [
                {"kind": "checks", "text": "#7 check failed: t", "url": "u7"},
                {"kind": "land", "text": "land of #8 stopped: no review line", "url": "u8"},
            ],
        )


LANES_PAGE = (
    "# Process reset\n\nStatus: active\n\n## Lanes\n\n| Lane | What | Who |\n|------|------|-----|\n"
    "| P-L5 | One quality bar in CI. Lint, types and tests. | tool-fixer |\n"
    "| P-L5b | Bug-candidate rules ([ruff](https://x.invalid/r)) on `tools/` | tool-fixer |\n"
    "| **P-L16** | Review where risk is: " + "word " * 40 + "| tool-fixer |\n"
    "| P-L23 | Pipes \\| kept | x |\n"
    "\nA paragraph.\n\n| Name | What |\n|---|---|\n| P-L9 | not a lane row |\n"
)


def worktree_ev(hhmm: str, lane: str, branch: str) -> dict[str, str]:
    return {
        "at": at(hhmm),
        "kind": "worktree",
        "text": f"worktree {lane.lower()}",
        "branch": branch,
        "project": "process-reset",
        "lane": lane,
    }


class LaneWhatTest(NewYorkClock):
    def test_the_lanes_table_gives_each_lane_its_first_sentence_plain_and_cut_at_a_word(self):
        got = work.lane_whats(LANES_PAGE)
        self.assertEqual(set(got), {"P-L5", "P-L5b", "P-L16", "P-L23"})
        self.assertEqual(got["P-L5"], "One quality bar in CI.")
        self.assertEqual(got["P-L5b"], "Bug-candidate rules (ruff) on tools/")
        self.assertEqual(got["P-L23"], "Pipes | kept")
        self.assertTrue(got["P-L16"].startswith("Review where risk is: word") and got["P-L16"].endswith("word…"))
        self.assertLessEqual(len(got["P-L16"]), work.WHAT_CHARS + 1)
        self.assertEqual(work.lane_whats("# No table\n\n| Lane | Who |\n|--|--|\n| P-L1 | x |\n"), {})

    def test_a_work_column_is_read_and_a_later_table_without_one_adds_nothing(self):
        page = (
            "| Lane | Work | Agent |\n|---|---|---|\n| S-L1 | Scripted scoring. More. | x |\n\n"
            "| Lane | PR | Change |\n|---|---|---|\n| S-L1 | #5 | not it |\n| S-L2 | #6 | not it either |\n\n"
            "| Lane | Agent | What |\n|---|---|---|\n| S-L3 | x | Third column. |\n| S-L1 | x | Second row. |\n"
        )
        self.assertEqual(work.lane_whats(page), {"S-L1": "Scripted scoring.", "S-L3": "Third column."})

    def test_a_column_named_work_and_files_is_read_but_not_other_work_columns(self):
        page = "| Lane | Work and files | Agent |\n|---|---|---|\n| W3 | Move the modules. Files: x. | y |\n"
        self.assertEqual(work.lane_whats(page), {"W3": "Move the modules."})
        self.assertEqual(work.lane_whats("| Lane | Workflow |\n|---|---|\n| W3 | lane.js |\n"), {})
        self.assertEqual(work.lane_whats("| Lane | Work remaining |\n|---|---|\n| W3 | two PRs |\n"), {})

    def test_the_page_row_comes_before_a_logged_what_and_the_first_logged_one_stays_for_a_lane_with_no_row(self):
        def note(hhmm: str, lane: str, what: str) -> dict[str, str]:
            return {"at": at(hhmm), "kind": "note", "text": "x", "project": "process-reset", "lane": lane, "what": what}

        evs = [
            worktree_ev("12:00", "P-L5", "b5") | {"what": "check_habits: a side branch's one-liner."},
            note("12:01", "P-L23b", "Part note."),
            worktree_ev("12:02", "P-L99", "b99") | {"what": "Logged `first`. Then more."},
            note("12:03", "P-L99", "later"),
            worktree_ev("12:04", "P-L16", "b16"),
        ]
        (p,) = work.build_projects(evs, [], {"process-reset": LANES_PAGE})
        got = {ln.id: ln.what for ln in p.lanes}
        self.assertEqual(
            (got["P-L5"], got["P-L23b"], got["P-L99"]), ("One quality bar in CI.", "Pipes | kept", "Logged first.")
        )
        self.assertTrue(got["P-L16"].startswith("Review where risk is"))

    def test_a_lane_part_takes_its_parents_row_unless_it_has_its_own(self):
        whats = work.lane_whats(LANES_PAGE)
        self.assertEqual(work.lane_what(whats, "P-L23b"), "Pipes | kept")
        self.assertEqual(work.lane_what(whats, "P-L23b-docs"), "Pipes | kept")
        self.assertEqual(work.lane_what(whats, "P-L5b"), "Bug-candidate rules (ruff) on tools/")
        self.assertEqual((work.lane_what(whats, "P-L99"), work.lane_what(whats, "P-L99b")), ("", ""))

    def test_a_worktree_event_names_the_branch_and_gives_text_only_until_a_lane_event_and_the_page_gives_what(self):
        evs = [
            worktree_ev("12:00", "P-L16", "b16"),
            worktree_ev("12:00", "P-L23b", "b23"),
            {
                "at": at("12:05"),
                "kind": "lane",
                "text": "remote run green",
                "project": "process-reset",
                "lane": "P-L23b",
                "status": "review",
            },
            worktree_ev("12:06", "P-L23b", "b23"),
            worktree_ev("12:10", "X-1", "bx"),
        ]
        (p,) = work.build_projects(evs, [], {"process-reset": LANES_PAGE})
        got = {ln.id: (ln.what, ln.text, ln.branch) for ln in p.lanes}
        self.assertEqual(got["P-L16"][1:], ("worktree p-l16", "b16"))
        self.assertTrue(got["P-L16"][0].startswith("Review where risk is"))
        self.assertEqual(got["P-L23b"], ("Pipes | kept", "remote run green", "b23"))
        self.assertEqual(got["X-1"], ("", "worktree x-1", "bx"))  # why: no Lanes row, so the What cell is not empty

    def test_the_first_sentence_keeps_a_whole_last_word_and_runs_past_e_g_and_i_e(self):
        self.assertEqual(
            work.first_sentence("Use e.g. the foo, i.e. a bar. Then more."), "Use e.g. the foo, i.e. a bar."
        )
        self.assertEqual(work.first_sentence("aaaa bbbb cccc", limit=9), "aaaa bbbb…")
        self.assertEqual(work.first_sentence("aaaa bbbb cccc", limit=8), "aaaa…")
        self.assertEqual(work.first_sentence("aaaa bbbb", limit=9), "aaaa bbbb")

    @unittest.skipUnless(shutil.which("node"), "node not installed")
    def test_the_page_shows_what_then_a_different_note_muted(self):
        js = (hartlib.root.REPO_ROOT / "factory/status/site/work/projects.js").read_text()
        lanes = [
            {"what": "Fix it.", "text": "remote green"},
            {"what": "Fix it.", "text": "Fix it."},
            {"what": "Fix it.", "text": "worktree p-l16"},
            {"what": "", "text": "<b>note</b>"},
            {"what": "", "text": "worktree x-1"},
        ]
        script = (
            "global.window={};global.Portal={esc:s=>String(s).replace(/</g,'&lt;'),short:String,hm:String,"
            "ms:Date.parse,when:String,REPO:'',out:()=>''};"
            + js
            + f";console.log(JSON.stringify({json.dumps(lanes)}.map(window.Work.laneWhat)))"
        )
        got = json.loads(subprocess.run(["node", "-e", script], capture_output=True, text=True, check=True).stdout)
        self.assertEqual(
            got,
            [
                'Fix it.<br><span class="mute">remote green</span>',
                "Fix it.",
                "Fix it.",
                "&lt;b>note&lt;/b>",
                "worktree x-1",
            ],
        )

    def test_make_wt_stops_when_the_lane_has_no_row_and_no_what(self):
        pages = {"process-reset": LANES_PAGE}
        self.assertEqual(lane_row.problem("process-reset", "P-L16", pages), "")
        self.assertEqual(lane_row.problem("process-reset", "P-L23b", pages), "")
        self.assertIn("has no row for P-L99", lane_row.problem("process-reset", "P-L99", pages))
        self.assertEqual(lane_row.problem("process-reset", "P-L99", pages, what="Does a thing."), "")
        self.assertIn("is not on origin/main", lane_row.problem("gone", "G-1", pages))
        self.assertEqual(lane_row.problem("process-reset", "", pages), "")
        unowned_lane = lane_row.problem("unowned", "U-1", pages)  # why: lane HK-L5: one-off work has no page to name
        self.assertIn('LANE=U-1 WHAT="..."', unowned_lane)
        self.assertNotIn("wiki/projects/unowned.md", unowned_lane)
        self.assertEqual(lane_row.problem("unowned", "U-1", pages, what="One line."), "")
        err = io.StringIO()
        with unittest.mock.patch.object(work, "read_pages", return_value=pages), redirect_stderr(err):
            self.assertEqual(lane_row.main(["process-reset", "P-L99"]), 1)
            self.assertEqual(lane_row.main(["process-reset", "P-L99", "--what=Does a thing."]), 0)
            self.assertEqual(lane_row.main(["process-reset", "P-L16"]), 0)
        self.assertIn("stopped, no worktree made: wiki/projects/process-reset.md has no row for P-L99", err.getvalue())
        self.assertIn('WHAT="<what it does>"', err.getvalue())

    def test_make_wt_stops_when_git_could_not_read_the_page_and_says_so(self):
        err = io.StringIO()
        broken = subprocess.CalledProcessError(128, ["git", "ls-tree"])
        with unittest.mock.patch.object(work, "read_pages", side_effect=broken), redirect_stderr(err):
            self.assertEqual(lane_row.main(["process-reset", "P-L99"]), 1)
            self.assertEqual(lane_row.main(["process-reset", "P-L99", "--what", "Given."]), 0)
        self.assertIn("git could not read wiki/projects/process-reset.md", err.getvalue())
        self.assertNotIn("is not on origin/main", err.getvalue())


if __name__ == "__main__":
    unittest.main()
