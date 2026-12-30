"""The portal's lanes from the job records and GitHub: factory/status/job_lanes.py (wiki/projects/rerail.md, W3b)."""

from __future__ import annotations

import contextlib
import io
import json
import os
import sys
import tempfile
import time
import unittest
from collections.abc import Iterable
from dataclasses import replace
from datetime import datetime, timedelta, timezone
from pathlib import Path
from typing import Any
from unittest import mock

sys.path[:0] = [
    str(p / "tools/hartlib/src") for p in Path(__file__).resolve().parents if (p / "tools/hartlib/src").is_dir()
][:1] or sys.exit(f"no tools/hartlib/src above {__file__}")
import hartlib.root  # noqa: E402

hartlib.root.use("factory/status", "factory/agent", "factory/repo")
import github_prs  # noqa: E402
import job_lanes  # noqa: E402
import job_record  # noqa: E402
import summary  # noqa: E402
import work  # noqa: E402

TZ = timezone(timedelta(hours=-5))
NOW = datetime(2026, 12, 26, 12, 0, tzinfo=TZ)
PAGE = """# Rerail

Status: active (2026-12-25)

## Lanes

| Lane | What | State |
|---|---|---|
| W9 | Last by name, first by row. | Queued |
| W3 | The job record. | Running |
| W1 | Shipping. | Done, #1 |
| W2 | Checks. | Queued |
"""

# why: the pages, the bell and Next up read these names from work.json, summary.json and up_next
KEYS = [
    set(names.split())
    for names in (
        "block_counts block_days blocks built decisions deploys doing events github last_deploy main merged merged_today"
        " merged_today_lanes open_prs project_samples projects samples schema sessions unowned up_next",
        "coordinator due_at ended eta eta_at finished goal id lanes lead_context lead_context_at merged_span"
        " merged_today page page_done"
        " questions samples_span started status timeline title total unscheduled unstarted waits wave",
        "blocker branch eta eta_at eta_cleared id prio prs started state status text updated waits what who",
        "eta eta_at lane order pr prio project start_at start_text state title url",
        "built cards decisions github handling main next_eta projects schema totals waiting",
        "blocked finished id merged_today review running status_text title total",
    )
]


def setUpModule() -> None:
    # why: ETAs are the build machine's local time (the Mac), and the CI runner is on UTC
    zone = mock.patch.dict(os.environ, {"TZ": "America/New_York"})
    zone.start()
    time.tzset()
    unittest.addModuleCleanup(time.tzset)
    unittest.addModuleCleanup(zone.stop)


def at(hour: int, minute: int = 0) -> str:
    return NOW.replace(hour=hour, minute=minute).isoformat()


def job(ident: str, lane: str = "", **more: Any) -> dict[str, Any]:
    facts = {
        "id": ident,
        "project": "rerail" if lane else "",
        "lane": lane,
        "title": f"title of {ident}",
        "who": {"session": "s-1"},
        "state": "running",
        "started": at(9),
        "due": at(12, 30),
        "branch": ident,
        "updated": at(9),
    }
    return job_record.BLANK | facts | more


def pr(number: int, state: str = "OPEN", lane: str = "", **more: Any) -> dict[str, Any]:
    facts = {
        "number": number,
        "title": f"PR {number}",
        "state": state,
        "headRefName": f"agent/claude/b{number}",
        "body": f"Lane: {lane} of rerail" if lane else "",
        "createdAt": at(10),
        "updatedAt": at(11),
        "mergedAt": at(11) if state == "MERGED" else None,
        "closedAt": at(11) if state != "OPEN" else None,
        "url": f"https://example.invalid/{number}",
    }
    return facts | more


def built(
    jobs: list[dict[str, Any]], prs: list[dict[str, Any]] | None = (), live: Any = ("s-1",), **more: Any
) -> dict[str, Any]:
    logs = work.Logs(
        more.get("evs", []),
        prs if prs is None else list(prs),
        {"rerail": PAGE},
        [],
        jobs=job_lanes.Jobs(jobs, live, more.get("places", ())),
        leads=more.get("leads", []),
    )
    return json.loads(json.dumps(work.build(logs, NOW, name_check=lambda _t: None)))


def projects(
    prs: Iterable[dict[str, Any]],
    pages: dict[str, str],
    jobs: Iterable[dict[str, Any]] = (),
    evs: Iterable[dict[str, Any]] = (),
    archived: dict[str, str] | None = None,
    leads: Iterable[job_record.Lead] = (),
) -> dict[str, work.Project]:
    read = (list(evs), list(prs), pages, archived or {}, list(leads), NOW)
    return {p.id: p for p in job_lanes.build_projects(*read, job_lanes.Jobs(list(jobs), ("s-1",)))}


def lanes(data: dict[str, Any], project: str = "rerail") -> dict[str, dict[str, Any]]:
    return {ln["id"]: ln for p in data["projects"] if p["id"] == project for ln in p["lanes"]}


class FromRecords(unittest.TestCase):
    def test_due_gives_both_etas_and_the_page_gives_the_words(self) -> None:
        ln = lanes(built([job("a", "W3")]))["W3"]
        self.assertEqual((ln["status"], ln["eta"], ln["eta_at"]), ("running", "12:30", at(12, 30)))
        self.assertEqual((ln["what"], ln["blocker"]), ("The job record.", ""))

    def test_a_second_open_pr_keeps_the_job_and_the_last_one_ends_it(self) -> None:
        mine = [job("a", "W3", pr=5, state="review")]
        for first, second, want in (
            ("MERGED", "OPEN", "review"),
            ("CLOSED", "OPEN", "review"),
            ("MERGED", "CLOSED", "merged"),
            ("CLOSED", "CLOSED", "done"),
        ):
            with self.subTest(first=first, second=second):
                ln = lanes(built(mine, [pr(5, first, "W3"), pr(6, second, "W3")]))["W3"]
                self.assertEqual((ln["status"], ln["prs"]), (want, [5, 6]))
        ln = lanes(built([], [pr(5, lane="W3"), pr(6, "MERGED", "W3")]))["W3"]
        self.assertEqual(ln["status"], "review", "an older open PR beside a newer merged one")
        ln = lanes(built(mine, [pr(5, "CLOSED", "W3", closedAt=at(10, 30))]))["W3"]
        self.assertEqual((ln["status"], ln["updated"]), ("done", at(10, 30)), "it ends when its only PR closed")

    def test_github_unread_or_cut_off_closes_nothing(self) -> None:
        mine = [job("a", "W3", pr=5, state="review"), job("b", "W2")]
        for prs in (None, [pr(99)]):
            with self.subTest(prs=prs):
                got = lanes(built(mine, prs))
                self.assertEqual((got["W3"]["status"], got["W2"]["status"]), ("review", "running"))
        self.assertEqual(set(lanes(built(mine, None))), {"W3", "W2"}, "no row reads as queued on a failed read")

    def test_blocked_is_not_lost(self) -> None:
        stuck = job("a", "W3", blocked_on={"why": "needs a pick", "kind": "owner"})
        ln = lanes(built([stuck], live=()))["W3"]
        self.assertEqual((ln["status"], ln["blocker"], ln["waits"]), ("blocked", "needs a pick", "needs a pick"))

    def test_lost_and_no_lander(self) -> None:
        lost = lanes(built([job("a", "W3")], live=()))["W3"]
        self.assertEqual((lost["status"], lost["blocker"], lost["waits"]), ("running", "lost", "lost"))
        self.assertEqual(lanes(built([job("a", "W3")], live=(), places=("a",)))["W3"]["blocker"], "")
        ln = lanes(built([job("a", "W3", pr=5, state="review")], [pr(5)], live=()))["W3"]
        self.assertEqual((ln["status"], ln["blocker"]), ("review", "no lander"))

    def test_a_name_with_and_without_a_capital_is_one_job(self) -> None:
        old = job("a", "w3", pr=5, state="review", started=at(8))
        got = lanes(built([old, job("b", "W3")], [pr(5, "MERGED", "w3")]))
        self.assertEqual([i for i in got if i.lower() == "w3"], ["W3"])
        self.assertEqual((got["W3"]["status"], got["W3"]["prs"]), ("running", [5]))
        self.assertEqual(lanes(built([old], [pr(5, "MERGED", "W3")]))["W3"]["status"], "merged")

    def test_a_bad_record_is_skipped_and_named(self) -> None:
        with tempfile.TemporaryDirectory() as tmp, mock.patch.dict(os.environ, {"HART_JOBS_DIR": tmp}):
            (Path(tmp) / "good.json").write_text(json.dumps(job("good", "W3")))
            (Path(tmp) / "bad.json").write_text("{")
            err = io.StringIO()
            with (
                contextlib.redirect_stderr(err),
                mock.patch.object(job_record, "worktrees", return_value=set()),
                mock.patch.object(job_lanes.sessions, "names", return_value={"s-1": "hart-1"}),
            ):
                got = job_lanes.read(Path(tmp))
        self.assertEqual(([j["id"] for j in got.rows], got.names), (["good"], {"s-1": "hart-1"}))
        self.assertIn("bad.json", err.getvalue())

    def test_a_lane_with_an_open_pr_and_no_session_has_no_lander(self) -> None:
        mine = [job("a", "W3")]
        for prs in ([pr(5, lane="W3")], [pr(5, lane="W3", createdAt=at(8))]):
            ln = lanes(built(mine, prs, live=()))["W3"]
            self.assertEqual((ln["status"], ln["blocker"]), ("review", "no lander"))

    def test_a_lane_is_alive_when_any_of_its_open_jobs_is(self) -> None:
        dead = {"who": {"session": "gone"}}
        first, retry = job("a", "W3", pr=5, state="review"), job("b", "W3", started=at(10))
        for jobs, want in (([first, retry | dead], ""), ([first | dead, retry], ""), ([first | dead, retry | dead], "no lander")):  # fmt: skip
            with self.subTest(want=want):
                self.assertEqual(lanes(built(jobs, [pr(5)]))["W3"]["blocker"], want)

    def test_a_job_that_names_no_session_does_not_speak_for_the_lane(self) -> None:
        unknown = job("a", "W3", pr=5, state="review", who={})
        dead = job("b", "W3", pr=6, state="review", started=at(10))
        for jobs, want in (([unknown, dead], "no lander"), ([unknown], "")):
            with self.subTest(want=want):
                self.assertEqual(lanes(built(jobs, [pr(5)], live=()))["W3"]["blocker"], want)

    def test_a_cloud_or_windows_job_keeps_its_lane_alive_beside_a_dead_one(self) -> None:
        dead = job("a", "W3", pr=5, state="review")
        for agent in job_record.REMOTE:
            with self.subTest(agent=agent):
                away = job("b", "W3", started=at(10), who={"agent": agent})
                self.assertEqual(lanes(built([dead, away], [pr(5)], live=()))["W3"]["blocker"], "")

    def test_old_work_shows_only_when_it_ended_in_the_window(self) -> None:
        old = (NOW - timedelta(days=work.DAYS + 1)).isoformat()
        mine = job("a", "W3", pr=5, state="review", started=old, updated=old)
        got = lanes(built([mine], [pr(5, "MERGED", createdAt=old)]))
        self.assertEqual((got["W3"]["status"], got["W3"]["prs"]), ("merged", [5]))
        self.assertEqual(lanes(built([mine | {"state": "merged", "ended": old}]))["W3"]["status"], "queued")


class WhosePr(unittest.TestCase):
    def test_a_job_keeps_its_own_pr_by_number(self) -> None:
        got = lanes(built([job("a", "W3", pr=5, state="review")], [pr(5, createdAt=at(8))]))
        self.assertEqual((got["W3"]["status"], got["W3"]["prs"]), ("review", [5]))
        self.assertNotIn("unowned", {p["id"] for p in built([job("a", "W3", pr=5)], [pr(5)])["projects"]})

    def test_a_pr_that_names_another_lane_is_not_the_branchs(self) -> None:
        for lane in ("W2", "w2", "W2 of nowhere"):
            with self.subTest(lane=lane):
                body = f"Lane: {lane}" if " of " in lane else f"Lane: {lane} of rerail"
                got = lanes(built([job("a", "W3")], [pr(5, "CLOSED", headRefName="a", body=body)]))
                self.assertEqual((got["W3"]["status"], got["W3"]["prs"]), ("running", []))

    def test_a_branch_gives_a_job_only_the_prs_of_its_time(self) -> None:
        ended = {"state": "merged", "pr": 5, "started": at(6), "ended": at(7)}
        for mine, made in ((job("a", "W3", **ended), at(10)), (job("a", "W3"), at(8))):
            with self.subTest(made=made):
                data = built([mine], [pr(6, headRefName="a", createdAt=made)])
                self.assertNotIn(6, lanes(data)["W3"]["prs"])
                self.assertEqual(lanes(data, "unowned")["U-6"]["prs"], [6])
        both = [job("a", "W3", **ended), job("b", "W2", branch="a")]
        self.assertEqual(lanes(built(both, [pr(4, headRefName="a", createdAt=at(6, 30))]))["W3"]["prs"], [4, 5])

    def test_an_old_pr_and_a_new_job_on_its_branch_are_two_rows_in_other(self) -> None:
        got = lanes(built([job("a")], [pr(6, headRefName="a", createdAt=at(7))]), "unowned")
        self.assertEqual({k: (v["status"], v["eta"], v["prs"]) for k, v in got.items()}, {"U-a": ("running", "12:30", []), "U-6": ("review", "", [6])})  # fmt: skip

    def test_every_form_of_the_lane_line_keeps_a_pr_off_another_lanes_branch(self) -> None:
        mine = [job("a", "W3", pr=5, state="review")]
        for line in ("Lane: rerail W2", "Lane: W2 of rerail, the checks", "Lane: W2 (part 1) of rerail"):
            with self.subTest(line=line):
                closed = pr(6, "CLOSED", headRefName="a", body=line)
                self.assertEqual(lanes(built(mine, [pr(5), closed]))["W3"]["prs"], [5])
                self.assertEqual(lanes(built([job("a", "W3")], [closed]))["W3"]["status"], "running")

    def test_a_lane_line_finds_its_project_whatever_the_capitals(self) -> None:
        got = lanes(built([job("a", "W3")], [pr(5, body="Lane: W3 of Rerail")]))
        self.assertEqual((got["W3"]["status"], got["W3"]["prs"]), ("review", [5]))

    def test_an_old_prs_row_is_no_branch_of_that_name(self) -> None:
        jobs = [job("a", "W3"), job("x", branch="agent/claude/#6")]
        got = lanes(built(jobs, [pr(6, headRefName="a", createdAt=at(7))]), "unowned")
        self.assertEqual({k: (v["eta"], v["prs"]) for k, v in got.items()}, {"U-6": ("", [6]), "U-#6": ("12:30", [])})

    def test_a_project_name_with_and_without_a_capital_is_one_project(self) -> None:
        data = built([job("a", "W3", project="Rerail")], [pr(5, lane="W3")])
        self.assertEqual([p["id"] for p in data["projects"]], ["rerail"])
        self.assertEqual(lanes(data)["W3"]["prs"], [5])


class FromGithub(unittest.TestCase):
    def test_a_pr_with_no_record_shows_in_its_lane_or_in_other(self) -> None:
        data = built([], [pr(5, lane="W3"), pr(6), pr(7, "MERGED"), pr(8, headRefName="dependabot/pip/x")])
        self.assertEqual((lanes(data)["W3"]["status"], lanes(data)["W3"]["eta"]), ("review", ""))
        loose = lanes(data, "unowned")
        self.assertEqual({k: v["status"] for k, v in loose.items()}, {"U-6": "review", "U-7": "merged"})
        self.assertEqual(data["unowned"], [])
        self.assertEqual({p["title"] for p in data["projects"] if p["wave"] == "unowned"}, {"Other"})
        self.assertIn("dependabot", {p["wave"] for p in data["projects"]})

    def test_other_runs_from_its_first_start_until_its_last_lane_ends(self) -> None:
        merged = pr(7, "MERGED", createdAt=at(8), mergedAt=at(11, 30))
        for first, want in ((pr(6), ("running", at(8), "")), (pr(6, "CLOSED"), ("done", at(8), at(11, 30)))):
            with self.subTest(first=first["state"]):
                (p,) = (p for p in built([], [first, merged])["projects"] if p["id"] == "unowned")
                self.assertEqual((p["status"], p["started"], p["ended"]), want)

    def test_other_takes_no_eta_from_an_old_note(self) -> None:
        note = {"kind": "note", "project": "unowned", "eta": "09:30", "at": at(9)}
        by_id = {p["id"]: p for p in built([], [pr(6)], evs=[note, note | {"project": "rerail"}])["projects"]}
        self.assertEqual((by_id["unowned"]["eta"], by_id["unowned"]["eta_at"]), ("", ""))
        self.assertEqual(by_id["rerail"]["eta_at"], at(9, 30), "a lead's own project ETA stays")

    def test_a_forks_pr_neither_shows_on_a_lane_nor_ends_one(self) -> None:
        fork = pr(5, "CLOSED", "W3", headRefName="a", isCrossRepository=True)
        data = built([job("a", "W3")], [fork])
        self.assertEqual((lanes(data)["W3"]["status"], lanes(data)["W3"]["prs"]), ("running", []))
        self.assertIn("U-5", lanes(data, "unowned"))

    def test_a_list_cached_before_the_fork_flag_is_still_read(self) -> None:
        self.assertIn("isCrossRepository", github_prs.FIELDS)
        with tempfile.TemporaryDirectory() as tmp:
            path, stamp = Path(tmp) / "prs.json", NOW.isoformat()
            kept = {
                "since": "2026-12-01T00:00:00Z",
                "at": stamp,
                "open_at": stamp,
                "prs": [],
                "open": [pr(5, lane="W3")],
            }
            path.write_text(json.dumps(kept))
            with (
                mock.patch.object(github_prs, "gh_list", return_value=[]),
                mock.patch.object(github_prs, "view", return_value=None),
            ):
                prs = github_prs.read(mock.Mock(), NOW, 14, tmp, path)
        self.assertEqual(lanes(built([], prs))["W3"]["prs"], [5])


def line_today(data: dict[str, Any]) -> int:
    return summary.build(data, None, NOW)["totals"]["merged_today"]


class EventsToProjects(unittest.TestCase):
    PAGES = {pid: f"# {pid}\n\nStatus: active\n" for pid in ("rerail", "other-page")}
    TAKEOVER = "Takeover-20261226093000"

    def eta(self, *evs: dict[str, Any]) -> str:
        return projects([], self.PAGES, evs=[{"at": at(9)} | ev for ev in evs])["rerail"].eta

    def test_only_a_note_with_no_lane_sets_the_projects_eta(self) -> None:
        note = {"kind": "note", "project": "rerail", "eta": "13:00"}
        self.assertEqual(self.eta(note, note | {"lane": "W3", "eta": "14:00"}), "13:00")

    def test_a_note_with_an_old_lane_name_is_project_work(self) -> None:
        for lane in ("S1b 2", self.TAKEOVER):
            made = {"kind": "worktree", "project": "rerail", "lane": lane, "branch": "b"}
            with self.subTest("the note names the lane", lane=lane):
                self.assertEqual(self.eta({"kind": "note", "project": "rerail", "lane": lane, "eta": "13:00"}), "13:00")
            with self.subTest("the worktree of its branch names the lane", lane=lane):
                self.assertEqual(self.eta(made, {"kind": "note", "branch": "b", "eta": "13:00"}), "13:00")

    def test_an_event_with_no_project_goes_by_its_branch(self) -> None:
        made = {"at": at(9), "kind": "worktree", "project": "rerail", "lane": "W3", "branch": "b"}
        merge = {"at": at(11), "kind": "merge", "pr": 5}
        cases = {
            "a stored lane beats the Lane line": ([made], "Lane: W2 of other-page", "rerail"),
            "a Lane line of an unknown page counts for nothing": ([], "Lane: W2 of nowhere", "unowned"),
            "a Takeover line is its project's work": ([], f"Lane: {self.TAKEOVER} of rerail", "rerail"),
        }
        for name, (before, body, want) in cases.items():
            with self.subTest(name):
                got = projects([pr(5, headRefName="b", body=body)], self.PAGES, evs=[*before, merge])
                self.assertEqual([pid for pid, p in got.items() if merge in p.timeline], [want])


class PageWords(unittest.TestCase):
    def test_each_lane_has_one_state_word(self) -> None:
        checks = {"IN_PROGRESS": "in checks", "FAILURE": "in checks", "SUCCESS": "in review"}
        for check, want in checks.items():
            with self.subTest(check=check):
                done = "IN_PROGRESS" if check == "IN_PROGRESS" else "COMPLETED"
                roll = [{"__typename": "CheckRun", "name": "check", "status": done, "conclusion": check}]
                self.assertEqual(lanes(built([], [pr(5, lane="W3", statusCheckRollup=roll)]))["W3"]["state"], want)
        for kind, want in (("owner", "waiting on you"), ("ci", "blocked"), ("other", "blocked")):
            with self.subTest(kind=kind):
                self.assertEqual(lanes(built([job("a", "W3", blocked_on={"kind": kind})]))["W3"]["state"], want)
        got = lanes(built([job("a", "W3")], [pr(5, "MERGED", "W1"), pr(6, lane="W2")]))
        self.assertEqual({k: v["state"] for k, v in got.items()}, {"W3": "running", "W2": "in checks", "W1": "merged", "W9": "queued"})  # fmt: skip

    def test_who_is_the_agent_type_or_the_sessions_public_name(self) -> None:
        for who, want in (({"agent": "tool-fixer"}, "tool-fixer"), ({}, "hart-1"), ({"session": "s-2"}, "")):
            with self.subTest(who=who):
                mine = job("a", "W3", who={"session": "s-1", "name": "a private summary"} | who)
                ln = job_lanes.Lane("W3")
                group = job_lanes.Group("W3", [mine])
                job_lanes.fill(ln, group, job_lanes.Jobs([mine], names={"s-1": "hart-1"}), NOW)
                self.assertEqual(ln.who, want)

    def test_a_project_is_due_with_its_last_started_lane(self) -> None:
        old = job("c", "W1", state="merged", ended=at(11), due=at(23))
        p = built([job("a", "W3"), job("b", "W2", due=at(14)), old])["projects"][0]
        self.assertEqual((p["due_at"], p["unscheduled"]), (at(14), 1))
        self.assertEqual([p["due_at"] for p in built([], [pr(5, lane="W3")])["projects"]], [""])


class Public(unittest.TestCase):
    def test_a_block_gives_its_rule_id_and_count_and_no_words(self) -> None:
        words = "push from box.example at /Users/someone"
        rows = [
            {"at": NOW - timedelta(days=days), "hook": "main_guard", "rule": rule, "why": words, "command": words, "session": words}
            for days, rule in ((0, "force-push"), (0, words), (2, "force-push"), (2, "gh-write"), (8, "gh-write"))
        ]  # fmt: skip
        stuck = job("a", "W3", who={"session": words, "name": words})
        with tempfile.TemporaryDirectory() as tmp:
            Path(tmp, "blocks.jsonl").write_text("\n".join(json.dumps(r, default=datetime.isoformat) for r in rows))
            found = work.hook_blocks(Path(tmp), NOW - timedelta(days=work.BLOCK_DAYS))
        logs = work.Logs([], [], {"rerail": PAGE}, found, jobs=job_lanes.Jobs([stuck]))
        data = work.build(logs, NOW, name_check=lambda _t: None)
        self.assertEqual([b["rule"] for b in data["blocks"]], ["force-push"])
        self.assertEqual(data["block_counts"], [{"rule": "force-push", "count": 2}, {"rule": "gh-write", "count": 1}])
        self.assertNotIn(words, json.dumps(data))
        many = work.build(replace(logs, blocks=found[:1] * 31), NOW, name_check=lambda _t: None)
        self.assertEqual((len(many["blocks"]), many["block_counts"][0]["count"]), (30, 31))

    def test_an_unread_guards_file_shows_no_block_and_the_build_goes_on(self) -> None:
        with contextlib.redirect_stderr(io.StringIO()):
            self.assertEqual(work.guard_ids(Path("/nonexistent/guards.json")), set())


class Shape(unittest.TestCase):
    def test_lanes_go_by_start_and_those_with_none_come_last(self) -> None:
        prs = [pr(5, lane="W1", createdAt=None), pr(6, lane="W2", createdAt=at(8))]
        got = projects(prs, {"rerail": "# R\n\nStatus: active\n"}, [job("a", "W3")])
        self.assertEqual([ln.id for ln in got["rerail"].lanes], ["W2", "W3", "W1"])

    def test_queued_rows_come_from_the_page_in_its_order(self) -> None:
        data = built([job("a", "W3")])
        self.assertEqual(list(lanes(data)), ["W3", "W9", "W2"])
        self.assertEqual(lanes(data)["W9"]["what"], "Last by name, first by row.")
        line = summary.build(data, None, NOW)["projects"][0]
        self.assertEqual((line["finished"], line["total"]), (1, 4))
        project = data["projects"][0]  # the same two numbers for the pages that read work.json
        self.assertEqual((project["finished"], project["total"]), (1, 4))
        self.assertEqual(data["merged_today_lanes"], line_today(data))

    def test_an_old_event_adds_no_lane(self) -> None:
        note = {"kind": "lane", "project": "rerail", "lane": "W5", "branch": "x", "at": at(9), "status": "running"}
        self.assertNotIn("W5", lanes(built([job("a", "W3")], evs=[note])))

    def test_the_page_names_each_lead_and_an_earlier_leads_context_does_not_count(self) -> None:
        lead = job_record.Lead("rerail", "hart-1", at(10), part="rules")
        notes = [{"kind": "note", "project": "rerail", "at": at(h), "context": 5 * h} for h in (9, 11)]
        for evs, context in ((notes[:1], None), (notes, 55)):
            project = built([], evs=evs, leads=[lead, lead._replace(name="hart-2", part="data")])["projects"][0]
            self.assertEqual(
                project["coordinator"], "hart-1 (rules), since 2026-12-26 10:00; hart-2 (data), since 2026-12-26 10:00"
            )
            self.assertEqual(project["lead_context"], context)

    def test_the_keys_are_those_the_pages_read(self) -> None:
        data = built([job("a", "W3")])
        short = summary.build(data, None, NOW)
        rows = (data, data["projects"][0], lanes(data)["W3"], data["up_next"][0], short, short["projects"][0])
        self.assertEqual([set(r) for r in rows], KEYS)


if __name__ == "__main__":
    unittest.main()
