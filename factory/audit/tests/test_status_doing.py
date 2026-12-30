# why: the Projects page's "Who is doing what" rows (factory/status/doing.py), how the page draws them, and the Engineers' states for make capacity; made-up text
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
CE2 = "Cloud Engineer 2"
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
    }


def notes(clock: str, jobs: str = "none") -> dict[str, Any]:
    return {"body": f"Context: 5%\nOpen jobs: {jobs}\n", "updatedAt": z(clock)}


def ack(clock: str) -> dict[str, Any]:
    return said(clock, f"ACK JOB 98 (8175), {CE2}, ETA 01:30 EST. Crew report, not owner approval.")


def result(clock: str) -> dict[str, Any]:
    return said(clock, f"JOB 98 RESULT ({CE2})\n\nDraft PR #3513")


def row(comments: list[Any], note: dict[str, Any] | None) -> doing.Row:
    return next(r for r in doing.engineers((comments, {CE2: note} if note else {})) if r.name == CE2)


class Engineers(unittest.TestCase):
    def test_a_job_from_brief_to_result(self) -> None:
        old = notes("04:00")
        steps: list[tuple[list[Any], str, str]] = [
            ([], "idle", ""),
            ([said("05:00", BRIEF)], "ordered", "2026-12-29T00:00:00-05:00"),
            ([ack("05:01")], "busy", "2026-12-29T00:01:00-05:00"),
            ([ack("05:20")], "busy", "2026-12-29T00:01:00-05:00"),
            ([result("05:40")], "idle", "2026-12-29T00:40:00-05:00"),
            ([said("05:50", f"JOB 98 BRIEF: {CE2} (review fixes on draft #3513, head 43a2e8a31973)")], "ordered",
             "2026-12-29T00:50:00-05:00"),
        ]  # fmt: skip
        comments: list[Any] = []
        for more, state, since in steps:
            comments += more
            got = row(comments, old)
            self.assertEqual((got.state, got.since), (state, since), more)
        self.assertEqual([t.job for t in got.jobs], ["JOB 98"])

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

    def test_a_private_title_is_left_out(self) -> None:
        more = ("see /Volumes/Data/x", "fix /srv/www/x", "path $HOME/x", "box fe80::1", "a secret name")
        for title in ("fix /Users/x/y", "see ~/notes", "box 192.0.2.7", "mail a@b.c", "C:\\Users", *more):
            self.assertEqual(doing.plain(title, lambda text: "secret" in text), "", title)
        self.assertEqual(doing.plain("www/home/ and factory/audit, 12:30", lambda _t: False)[:9], "www/home/")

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
        filled = doing.Row(bad, "mac", bad, z("05:00"), bad, [task, task], context=9, at=z("05:00"))
        filled.result, filled.projects = doing.Result(bad, bad, [8], z("05:00")), [bad, "plan"]
        hidden, table = self.draw(doing.as_json([filled, doing.Row("Lead", "mac", projects=[bad, "plan"])]))
        self.assertFalse(hidden)
        self.assertNotIn("<img", table)
        self.assertEqual(table.count("p/plan"), 2, "a session with a job keeps its project link")
        self.assertEqual((table.count("<tr>"), table.count('rowspan="2"'), table.count("pr/7")), (4, 4, 2))

    def test_data_from_an_older_build_hides_the_table(self) -> None:
        self.assertEqual(self.draw(None), (True, ""))


if __name__ == "__main__":
    unittest.main()
