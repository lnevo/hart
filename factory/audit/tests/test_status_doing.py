# why: the Projects page's "Who is doing what" rows (factory/status/doing.py) and how the page draws them; made-up text
import json
import os
import re
import subprocess
import sys
import tempfile
import unittest
from datetime import UTC, datetime, timedelta
from pathlib import Path
from typing import Any
from unittest import mock

sys.path[:0] = [
    str(p / "tools/hartlib/src") for p in Path(__file__).resolve().parents if (p / "tools/hartlib/src").is_dir()
][:1] or sys.exit(f"no tools/hartlib/src above {__file__}")
import hartlib.root  # noqa: E402

hartlib.root.use("factory/status", "factory/agent", "factory/repo")
import doing  # noqa: E402
import job_lanes  # noqa: E402
import job_record  # noqa: E402

ROOT = hartlib.root.REPO_ROOT
NOW = datetime(2026, 12, 29, 6, 0, tzinfo=UTC)  # why: 01:00 EST
CE2, WIN = "Cloud Engineer 2", "Windows Engineer"
URL = "https://github.com/lnevo/hart/pull/2780#issuecomment-1"
BRIEF = f"## JOB 98 BRIEF: {CE2}: speed, the `next` habit"


def z(clock: str) -> str:
    return f"2026-12-29T{clock}:00Z"


def said(clock: str, body: str, login: str = "lnevo", edited: str = "") -> dict[str, Any]:
    at = z(clock)
    return {
        "author": {"login": login},
        "body": body,
        "createdAt": at,
        "updatedAt": z(edited) if edited else at,
        "url": URL,
    }


def notes(clock: str, jobs: str = "none", latest: str = "none") -> dict[str, Any]:
    return {"body": f"Context: 5%\nOpen jobs: {jobs}\nLatest result: {latest}\n", "updatedAt": z(clock)}


def ack(clock: str, tail: str = "ETA 01:30 EST", job: int = 98) -> dict[str, Any]:
    return said(clock, f"ACK JOB {job} (8175), {CE2}, {tail}. Crew report, not owner approval.")


def result(clock: str, tail: str = "", job: int = 98) -> dict[str, Any]:
    return said(clock, f"JOB {job} RESULT ({CE2})\n\nDraft PR #3513 (head 43a2e8a31973), on top of draft PR #1.{tail}")


def row(comments: list[Any], note: dict[str, Any] | None, now: datetime = NOW, name: str = CE2) -> doing.Row:
    rows = doing.engineers((comments, {name: note} if note else {}), [], now, lambda text: "secret" in text)
    return next(r for r in rows if r.name == name)


class Engineers(unittest.TestCase):
    def test_a_job_from_brief_to_result(self) -> None:
        old = notes("04:00")
        steps: list[tuple[list[Any], str, str]] = [
            ([], "idle", ""),
            ([said("05:00", BRIEF)], "ordered", "2026-12-29T00:00:00-05:00"),
            ([ack("05:01")], "busy", "2026-12-29T00:01:00-05:00"),
            ([ack("05:20", "ETA 01:40 EST")], "busy", "2026-12-29T00:01:00-05:00"),
            ([result("05:40")], "idle", "2026-12-29T00:40:00-05:00"),
            ([said("05:50", f"JOB 98 BRIEF: {CE2} (review fixes on draft #3513, head 43a2e8a31973)")], "ordered",
             "2026-12-29T00:50:00-05:00"),
        ]  # fmt: skip
        comments: list[Any] = []
        for more, state, since in steps:
            comments += more
            got = row(comments, old)
            self.assertEqual((got.state, got.since), (state, since), more)
        self.assertEqual([t.text for t in got.jobs], ["speed, the next habit (review fixes on draft #3513)"])
        assert got.result
        self.assertEqual((got.result.job, got.result.prs, got.result.url), ("JOB 98", [3513], URL))
        self.assertEqual(got.result.text, "speed, the next habit")

    def test_past_the_eta_with_no_result_is_late(self) -> None:
        comments = [said("05:00", BRIEF), ack("05:01", "ETA 00:59 EST")]
        got = row(comments, notes("05:02", "JOB 98"))
        self.assertEqual((got.state, got.jobs[0].late, got.jobs[0].eta), ("late", True, "2026-12-29T00:59:00-05:00"))
        self.assertEqual(row([*comments, result("05:58")], notes("05:59")).state, "idle")

    def test_notes_and_comments_that_differ_are_not_sure(self) -> None:
        going, over = [said("05:00", BRIEF), ack("05:01")], [said("05:00", BRIEF), ack("05:01"), result("05:30")]
        cases = [
            (going, notes("05:10"), "differ on JOB 98"),
            (over, notes("05:40", "JOB 98"), "differ on JOB 98"),
            (going, notes("05:10", "JOBS 98 and 99"), "differ on JOB 99"),
            (going, notes("05:10", "the big one"), "no clear"),
            (going, {"body": "Goal: x", "updatedAt": z("05:10")}, "no clear"),
            (going, None, "not read"),
        ]
        for comments, note, why in cases:
            got = row(comments, note)
            self.assertEqual(got.state, "not sure", why)
            self.assertIn(why, got.why)

    def test_a_comment_newer_than_the_notes_wins(self) -> None:
        comments = [said("05:00", BRIEF), ack("05:01")]
        self.assertEqual(row(comments, notes("05:00")).state, "busy")
        self.assertEqual(row([*comments, result("05:30")], notes("05:10", "JOB 98")).state, "idle")

    def test_an_answer_without_a_name_goes_to_the_engineer_of_the_brief(self) -> None:
        comments = [said("05:00", BRIEF), said("05:01", "ACK JOB 98 (audit), started 00:01, ETA 01:30 (EST)")]
        self.assertEqual(row(comments, notes("05:02", "JOB 98")).state, "busy")
        self.assertEqual(row([*comments, said("05:30", "## JOB 98 RESULT: audit")], notes("05:31")).state, "idle")

    def test_one_ack_may_name_two_jobs_and_talk_of_an_ack_is_none(self) -> None:
        briefs = [said("05:00", BRIEF), said("05:00", f"JOB 99 BRIEF: {CE2}: more")]
        both = said("05:01", f"{CE2}: ACK JOBS 98 and 99, ETA 01:30 EST")
        got = row([*briefs, both], notes("05:02", "JOB 98, 3 draft PRs; JOB 99, 2 of 3 parts"))
        self.assertEqual((got.state, [t.job for t in got.jobs], got.why), ("busy", ["JOB 98", "JOB 99"], ""))
        talk = said("05:01", f"{CE2}: no ACK JOB 98 seen yet")
        self.assertEqual(row([briefs[0], talk], notes("04:00")).state, "ordered")

    def test_an_edit_of_an_old_result_ends_no_newer_round(self) -> None:
        first = said("05:05", f"JOB 98 RESULT ({CE2})", edited="05:30")
        again = said("05:10", f"JOB 98 BRIEF: {CE2} (review fixes)")
        self.assertEqual(
            row([said("05:00", BRIEF), first, again, ack("05:11")], notes("05:12", "JOB 98")).state, "busy"
        )
        second = [said("05:00", BRIEF), first, said("05:06", f"JOB 98 second pass ACK ({CE2})")]
        self.assertEqual(row(second, notes("05:31")).state, "idle")

    def test_only_the_owners_comments_are_read(self) -> None:
        forged = [said("05:00", BRIEF, "someone"), {"author": None, "body": BRIEF, "createdAt": z("05:00")}, None]
        got = row(forged, notes("04:00"))
        self.assertEqual((got.state, got.jobs), ("idle", []))

    def test_the_eta_is_the_last_time_the_ack_gives(self) -> None:
        at = datetime(2026, 12, 29, 3, 30, tzinfo=UTC)  # why: 22:30 EST the day before
        cases = [
            ("started 22:30, ETA 23:45 EST for all.", "2026-12-28T23:45:00-05:00"),
            ("ETA 2026-12-29 01:30 EST (I clear first).", "2026-12-29T01:30:00-05:00"),
            ("ETA per PR: 1 pictures 00:30; 2 guards 23:40 (all EST).", "2026-12-29T00:30:00-05:00"),
            ("review fixes, push by 01:15 EST. Crew report", "2026-12-29T01:15:00-05:00"),
            ("ETA 01:30 EST; started 22:25 EST", "2026-12-29T01:30:00-05:00"),
            ("ETA about 1 hour 30 minutes", "2026-12-29T00:00:00-05:00"),
            ("ETA 05:15 UTC", "2026-12-29T00:15:00-05:00"),
            ("ETAs: (1) list, about 40 minutes; (2) draft PR, about 2.5 hours.", "2026-12-29T01:00:00-05:00"),
            ("ETA 23:45. Crew report, posted 00:50", "2026-12-28T23:45:00-05:00"),
            ("22:20 EST. Holding. No ETA from me.", ""),
            ("started 22:30, back at 23:00", ""),
            ("ETA 00:30. The nightly run at 08:29 comes after.", "2026-12-29T00:30:00-05:00"),
            ("No ETA yet, the deploy at 23:00 is first.", ""),
            ("ETA 2026-13-45 01:30", ""),
        ]
        for text, want in cases:
            self.assertEqual(doing.shown(doing.eta(text, at)), want, text)

    def test_the_result_takes_its_prs_from_notes_that_name_the_same_job(self) -> None:
        comments = [said("05:00", BRIEF), ack("05:01"), result("05:30")]
        latest = "JOB 98, draft PRs #3509 (head b0d0203eb) and #3511; JOB 97, #3507. Other drafts: #3400"
        for text, prs, why in (
            (latest, [3509, 3511], ""),
            ("JOB 98 pushed, on #2780. Others: #3400", [3513], ""),
            ("JOB 97, draft PR #3507", [3513], "not sure: its notes name JOB 97 as the latest"),
        ):
            got = row(comments, notes("05:40", latest=text)).result
            assert got
            self.assertEqual((got.prs, got.why), (prs, why), text)
        alone = row([], notes("05:40", latest=latest)).result
        assert alone
        self.assertEqual((alone.job, alone.prs, alone.why), ("JOB 98", [3509, 3511], "from its notes only"))

    def test_a_private_title_or_a_strange_link_is_left_out(self) -> None:
        more = ("see /Volumes/Data/x", "fix /srv/www/x", "path $HOME/x", "box fe80::1")
        for title in (
            "fix /Users/x/y",
            "see ~/notes",
            "box 192.0.2.7",
            "mail a@b.c",
            "C:\\Users",
            "a secret name",
            *more,
        ):
            got = row([said("05:00", f"JOB 98 BRIEF: {CE2}: {title}")], notes("04:00"))
            self.assertEqual([(t.job, t.text) for t in got.jobs], [("JOB 98", "")], title)
        self.assertEqual(doing.plain("www/home/ and factory/audit, 12:30", lambda _t: False)[:9], "www/home/")
        odd = result("05:30") | {"url": "javascript:alert(1)"}
        got_result = row([odd], notes("05:31")).result
        assert got_result
        self.assertEqual(got_result.url, "")

    def test_idle_engineers_are_first_and_an_unread_github_is_not_sure(self) -> None:
        told = ([said("05:00", BRIEF), ack("05:01")], {CE2: notes("05:02", "JOB 98"), WIN: notes("05:02")})
        crew = [{"name": WIN, "context": 12, "at": "2026-12-29T00:12:00-05:00"}]
        rows = doing.engineers(told, crew, NOW, lambda _t: False)
        self.assertEqual((rows[0].name, rows[0].state, rows[0].context), (WIN, "idle", 12))
        self.assertEqual({r.state for r in doing.engineers(None, [], NOW, lambda _t: False)}, {"not sure"})


class MacSessions(unittest.TestCase):
    def job(self, ident: str, **values: Any) -> dict[str, Any]:
        base = {"id": ident, "title": ident, "who": {"session": "old"}, "state": "running", "branch": ident}
        times = {"started": "2026-12-29T04:00:00+00:00", "due": "2026-12-29T05:30:00+00:00", "updated": z("04:00")}
        return job_record.BLANK | base | times | values

    def test_status_helpers_and_last_result(self) -> None:
        jobs = [
            self.job("here"),
            self.job("gone"),
            self.job("ancient", due="2026-12-28T20:00:00+00:00"),
            self.job("asked", due="2026-12-28T20:00:00+00:00", blocked_on={"why": "colour", "kind": "owner"}),
            self.job("theirs", who={"session": "other"}),
            self.job("shipped", pr=7, state="review", project="plan", lane="L1", due="2026-12-29T07:00:00+00:00"),
            self.job("landed", pr=6, state="merged", ended=z("05:10")),
        ]
        live = {"s": 1, "old": 1, "t": 2, "u": 3}
        read = job_lanes.Jobs(jobs, live, {"here", "ancient", "asked", "theirs"}, {"s": "Lead"})
        entries = [
            {"pid": 1, "session": "s", "status": "busy", "since": NOW - timedelta(minutes=5)},
            {"pid": 2, "session": "t", "status": "waiting", "since": NOW},
            {"pid": 3, "session": "u", "status": None, "since": None},
        ]
        prs = [{"number": 7, "title": "A <b>PR</b>", "state": "OPEN", "headRefName": "shipped", "body": ""}]
        context = [{"session": "s", "name": "Lead", "projects": ["plan"], "context": 40, "at": z("05:50")}]
        lead, *rest = doing.mac(entries, context, read, prs, NOW, lambda _t: False)
        self.assertEqual((lead.name, lead.state, lead.since), ("Lead", "busy", "2026-12-29T00:55:00-05:00"))
        self.assertEqual((lead.context, lead.projects), (40, ["plan"]))
        self.assertEqual(
            [(t.job, t.text, t.late, t.blocked, t.prs) for t in lead.jobs],
            [
                ("", "here", True, "", []),
                ("", "asked", False, "owner", []),
                ("plan L1", "A <b>PR</b>", False, "", [7]),
            ],
        )
        assert lead.result
        self.assertEqual((lead.result.text, lead.result.prs), ("landed", [6]))
        self.assertEqual([(r.name, r.state) for r in rest], [("untitled", "waiting"), ("untitled", "not sure")])
        running = [{"pid": 4, "session": "v", "status": "shell", "since": NOW}]
        self.assertEqual(doing.mac(running, [], read, [], NOW, lambda _t: False)[0].state, "busy")

    def test_a_helper_with_an_open_pr_shows_where_the_pr_stands_and_is_never_late(self) -> None:
        def check(status: str, conclusion: str) -> list[dict[str, Any]]:
            return [{"name": "check", "status": status, "conclusion": conclusion}]

        passed, reviewed = check("COMPLETED", "SUCCESS"), "Text.\n\nReviewed: high, 3 findings, all fixed"
        cases: list[tuple[dict[str, Any], str]] = [
            ({"statusCheckRollup": check("IN_PROGRESS", ""), "body": reviewed}, "checks running"),
            ({"statusCheckRollup": check("COMPLETED", "FAILURE"), "body": reviewed}, "checks failed"),
            ({"statusCheckRollup": [], "body": reviewed}, "checks not started"),
            ({"statusCheckRollup": passed, "body": "Not Reviewed: yet"}, "checks passed"),
            ({"statusCheckRollup": passed, "body": "Reviewed: pending, findings to come"}, "checks passed"),
            ({"statusCheckRollup": passed, "body": f"```\n{reviewed}\n```\n<!-- {reviewed} -->"}, "checks passed"),
            ({"statusCheckRollup": passed, "body": reviewed, "labels": [{"name": "hold"}]}, "on hold"),
            ({"statusCheckRollup": passed, "body": reviewed, "mergeable": "CONFLICTING"}, "conflicts with main"),
            ({"statusCheckRollup": passed, "body": reviewed, "mergeable": "UNKNOWN"}, "waiting to land"),
            ({"statusCheckRollup": passed, "body": reviewed}, "waiting to land"),
        ]
        job = self.job("shipped", pr=7, state="review")
        for facts, want in cases:
            got = doing.helper(job, {7: {"number": 7, "title": "T"} | facts}, NOW, lambda _t: False)
            self.assertEqual((got.stage, got.late), (want, False))
        unread = doing.helper(job, {}, NOW, lambda _t: False)
        self.assertEqual((unread.stage, unread.late), ("PR not read", False))
        asked = doing.helper(job | {"blocked_on": {"kind": "owner"}}, {}, NOW, lambda _t: False)
        self.assertEqual((asked.stage, asked.blocked, asked.late), ("", "owner", False))
        working = doing.helper(self.job("here"), {}, NOW, lambda _t: False)
        self.assertEqual((working.stage, working.late), ("", True))

    def test_the_registry_gives_only_live_sessions_and_skips_bad_files(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            good = {"pid": os.getpid(), "sessionId": "s", "status": "idle", "statusUpdatedAt": 1798520000000}
            for name, data in (("a", good), ("b", good | {"pid": 99999999}), ("c", {"pid": 1}), ("d", [])):
                Path(tmp, f"{name}.json").write_text(json.dumps(data), encoding="utf-8")
            Path(tmp, "e.json").write_text("{", encoding="utf-8")
            (got,) = doing.registry(Path(tmp))
        self.assertEqual((got["session"], got["status"]), ("s", "idle"))
        with mock.patch.dict(os.environ, {"HART_SESSIONS_DIR": "/nowhere"}):
            self.assertEqual(doing.registry(), [])


HARNESS = """
const fs=require('fs'), vm=require('vm'), [page,data]=JSON.parse(fs.readFileSync(0,'utf8')), el={};
const esc=s=>String(s).replace(/[&<>"']/g,c=>'&#'+c.charCodeAt(0)+';');
const env={esc,when:t=>t,$:id=>el[id]??={},prLink:n=>`<a href="pr/${Number(n)}">#${Number(n)}</a>`,
  projectLink:p=>'p/'+p.id,Portal:{out:()=>''},Work:{contextGauge:()=>''}};
vm.runInNewContext(page+';doingTable(data)',{...env,data});
process.stdout.write(JSON.stringify([el['#sessions'].hidden,el['#sesstable']?.innerHTML??'']));
"""


class Page(unittest.TestCase):
    def draw(self, rows: list[dict[str, Any]] | None) -> tuple[bool, str]:
        text = (ROOT / "factory/status/site/work/index.html").read_text(encoding="utf-8")
        found = re.search(r"const DOING=.*?\n}\n", text, re.S)
        assert found
        data = {"projects": [{"id": "plan", "title": "Plan"}], "built": z("06:00")} | (
            {} if rows is None else {"doing": rows}
        )
        done = subprocess.run(
            ["node", "-e", HARNESS], input=json.dumps([found[0], data]), capture_output=True, text=True, check=True
        )
        hidden, table = json.loads(done.stdout)
        return hidden, table

    def test_every_text_is_escaped_and_a_second_job_gets_its_own_line(self) -> None:
        bad = "<img src=x onerror=1>"
        task = doing.Task(bad, bad, z("05:00"), True, bad, bad, [7])
        filled = doing.Row(bad, "engineer", bad, z("05:00"), bad, [task, task], context=9, at=z("05:00"))
        filled.result, filled.projects = doing.Result(bad, bad, [8], URL, z("05:00"), bad), [bad, "plan"]
        hidden, table = self.draw(doing.as_json([filled, doing.Row("Lead", "mac", projects=[bad, "plan"])]))
        self.assertFalse(hidden)
        self.assertNotIn("<img", table)
        self.assertEqual(table.count("p/plan"), 2, "a session with a job keeps its project link")
        self.assertEqual((table.count("<tr>"), table.count('rowspan="2"'), table.count("pr/7")), (4, 4, 2))

    def test_data_from_an_older_build_hides_the_table(self) -> None:
        self.assertEqual(self.draw(None), (True, ""))


if __name__ == "__main__":
    unittest.main()
