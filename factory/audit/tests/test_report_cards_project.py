"""The project card and the lean counts: wiki/projects/rerail.md"""

from __future__ import annotations

import json
import os
import subprocess
import sys
import tempfile
import time
import unittest
from datetime import UTC, datetime, timedelta
from pathlib import Path
from unittest import mock

sys.path[:0] = [
    str(p / "tools/hartlib/src") for p in Path(__file__).resolve().parents if (p / "tools/hartlib/src").is_dir()
][:1] or sys.exit(f"no tools/hartlib/src above {__file__}")
import hartlib.root  # noqa: E402

hartlib.root.use("factory/agent", "factory/repo")

import job_record  # noqa: E402
import report_cards_nightly as nightly  # noqa: E402
import report_cards_project as project  # noqa: E402
from report_cards_code import MeasureError, Tree, load_rubric  # noqa: E402

ROOT = hartlib.root.REPO_ROOT
RERAIL_START = "ae9640ebf"
RUBRIC = load_rubric()
NOW = datetime(2026, 1, 8, 12, tzinfo=UTC)
FULL = {k: table[0][0] for tables in RUBRIC["project"].values() for k, table in tables.items()}


def check(conclusion: str, start: int, minutes: float, branch: str = "a", **more: object) -> project.CheckRun:
    created = NOW + timedelta(minutes=start)
    ended = created + timedelta(minutes=minutes)
    fields = {"pull_request": True, "attempt": 1, **more}
    return project.CheckRun(
        branch=branch, conclusion=conclusion, created=created, minutes=minutes, ended=ended, **fields
    )


def raw(status: str, conclusion: str | None, minutes: float) -> dict:
    start, end = NOW.isoformat(), (NOW + timedelta(minutes=minutes)).isoformat()
    times = {"created_at": start, "run_started_at": start, "updated_at": end}
    more = {"event": "pull_request", "head_branch": "a", "run_attempt": 1}
    return {**times, **more, "status": status, "conclusion": conclusion}


def git(repo: Path, *args: str) -> str:
    who = ["-c", "user.name=t", "-c", "user.email=t@example.com", "-c", "commit.gpgsign=false"]
    done = subprocess.run(["git", *who, *args], cwd=repo, capture_output=True, text=True, check=True)
    return done.stdout.strip()


def merge(repo: Path, branch: str, subject: str, files: dict[str, str]) -> None:
    git(repo, "checkout", "-q", "-b", branch)
    for rel, text in files.items():
        (repo / rel).parent.mkdir(parents=True, exist_ok=True)
        (repo / rel).write_text(text)
    git(repo, "add", ".")
    git(repo, "commit", "-q", "-m", subject)
    git(repo, "checkout", "-q", "main")
    git(repo, "merge", "-q", "--no-ff", "-m", f"Merge {branch}\n\n{subject}", branch)


class Ci(unittest.TestCase):
    def test_a_cancelled_run_is_red_unless_a_newer_push_replaced_it(self) -> None:
        guard = check("cancelled", 0, 1, branch="guard")
        replaced = check("cancelled", 0, 2)
        runs = [guard, replaced, check("success", 1, 4)]
        self.assertEqual([project.was_red(r, runs) for r in runs], [True, False, False])
        self.assertEqual(project.fail_share(runs), {"ci_runs_decided": 2, "ci_fail_share": 0.5})

    def test_a_replacement_that_still_runs_is_a_newer_push_and_nothing_more(self) -> None:
        runs = [check("cancelled", 0, 2), check("", 1, 9), check("success", 0, 4, branch="b")]
        self.assertEqual(project.fail_share(runs), {"ci_runs_decided": 1, "ci_fail_share": 0})
        with mock.patch.object(project, "check_runs", return_value=runs):
            self.assertEqual(project.ci_minutes(ROOT, NOW), {"ci_minutes_1_day": 6})

    def test_a_run_that_went_green_on_a_second_try_counts_as_failed(self) -> None:
        runs = [check("success", 0, 3, attempt=2), check("success", 9, 3)]
        self.assertEqual(project.fail_share(runs)["ci_fail_share"], 0.5)

    def test_ci_feedback_reads_pull_request_runs_only(self) -> None:
        runs = [check("success", 0, 6), check("success", 0, 2, pull_request=False)]
        with mock.patch.object(project, "check_runs", return_value=runs):
            got = project.ci_measures(ROOT, NOW)
        self.assertEqual((got["ci_median_green_minutes"], got["pr_only_median_green_minutes"]), (4, 6))

    def test_a_queued_run_without_a_start_time_leaves_both_ci_figures(self) -> None:
        rows = [raw("completed", "success", 6), raw("queued", None, 0) | {"run_started_at": None}]
        runs = [project.check_run(r) for r in rows]
        with mock.patch.object(project, "check_runs", return_value=runs):
            self.assertEqual(project.ci_measures(ROOT, NOW)["ci_median_green_minutes"], 6)
            self.assertEqual(project.ci_minutes(ROOT, NOW), {"ci_minutes_1_day": 6})

    def test_a_run_in_progress_that_carries_a_conclusion_has_not_failed(self) -> None:
        rows = [raw("completed", "success", 6), raw("in_progress", "failure", 9)]
        got = project.fail_share([project.check_run(r) for r in rows])
        self.assertEqual(got, {"ci_runs_decided": 1, "ci_fail_share": 0})

    def test_no_run_gives_no_figure(self) -> None:
        with mock.patch.object(project, "check_runs", return_value=[]):
            self.assertEqual(project.ci_measures(ROOT, NOW), {})
            with self.assertRaises(MeasureError):
                project.ci_minutes(ROOT, NOW)

    def test_a_day_over_the_page_cap_is_not_measured(self) -> None:
        page = json.dumps({"total_count": 1001, "workflow_runs": []})
        with mock.patch.object(project, "run", return_value=page), self.assertRaises(MeasureError):
            project.check_runs(ROOT, NOW)

    def runs_of(self, total: int) -> list[project.CheckRun]:
        def raw(number: int, at: datetime, conclusion: str | None) -> dict:
            text = at.isoformat()
            times = {"created_at": text, "run_started_at": text, "updated_at": text}
            status = "completed" if conclusion else "in_progress"
            more = {"event": "push", "head_branch": None, "status": status, "run_attempt": 1}
            return {**times, **more, "id": number, "conclusion": conclusion}

        rows = [raw(1, NOW, "success"), raw(2, NOW, None), raw(3, NOW - timedelta(days=8), "success")]
        pages = "\n".join(json.dumps({"total_count": total, "workflow_runs": [row]}) for row in rows)
        empty = json.dumps({"total_count": 0, "workflow_runs": []})
        with mock.patch.object(project, "run", side_effect=[pages, *[empty] * 7]):
            return project.check_runs(ROOT, NOW)

    def test_runs_come_from_every_page_and_only_the_window(self) -> None:
        self.assertEqual([r.conclusion for r in self.runs_of(3)], ["success", ""])

    def test_fewer_runs_than_github_counts_is_no_figure(self) -> None:
        self.assertRaises(MeasureError, self.runs_of, 4)


class Privacy(unittest.TestCase):
    def verdict(self, script: str) -> dict:
        return project.check_verdict(ROOT, "x", ["-c", script], r"^FAIL ")

    def test_a_finding_and_a_clean_check(self) -> None:
        self.assertEqual(self.verdict("print('OK')"), {"x": 0})
        self.assertEqual(self.verdict("print('FAIL a'); raise SystemExit(1)"), {"x": 1})

    def test_a_crash_or_unread_files_is_no_figure(self) -> None:
        for script in ("raise ValueError", "print('note: 3 PDFs skipped, pypdf not installed')"):
            with self.subTest(script), self.assertRaises(MeasureError):
                self.verdict(script)

    def test_codeql_levels(self) -> None:
        with mock.patch.object(project, "run", return_value="high\nnote\nerror\n"):
            self.assertEqual(project.codeql_alerts(ROOT), {"codeql_high_alerts": 2, "codeql_other_alerts": 1})


class Housekeeping(unittest.TestCase):
    def test_live_work_is_no_leftover_and_a_worktree_the_sweep_missed_is(self) -> None:
        old = (NOW - timedelta(days=2)).isoformat()
        entries = [
            {"action": "kept", "reason": "open-pr", "since": old, "path": "/w/a"},
            {"action": "kept", "reason": "busy", "since": None, "path": "/w/b"},
            {"action": "waiting", "reason": "grace", "since": old, "path": "/w/c"},
            {"action": "waiting", "reason": "grace", "since": NOW.isoformat(), "path": "/w/d"},
            {"action": "kept", "reason": "reused", "since": old, "path": "/w/e"},
        ]
        held = str(Path.home() / ".cache/hart/held-worktrees/x-1/tree")
        listed = "".join(
            f"worktree {p}\n\n" for p in ("/main", "/w/a", "/w/b", "/w/c", "/w/d", "/w/e", "/w/missed", held)
        )
        for whole in (True, False):
            report = json.dumps({"complete": whole, "entries": entries})
            trees = mock.patch.object(project.worktree_list, "git", return_value=listed)
            with trees, mock.patch.object(project, "run", return_value=report) as run:
                if whole:
                    self.assertEqual(project.worktree_leftovers(ROOT, NOW), {"worktree_leftovers": 3})
                    command = [sys.executable, "factory/ship.py", "sweep", "--dry-run", "--json", "--budget", "480"]
                    self.assertEqual(run.call_args.args[0], command)
                else:
                    self.assertRaises(MeasureError, project.worktree_leftovers, ROOT, NOW)

    def test_an_absent_source_is_no_figure(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            env = {"HART_EVENTS_DIR": f"{tmp}/events", "HART_DECISIONS_FILE": f"{tmp}/decisions/answers.jsonl"}
            env["HART_JOBS_DIR"] = f"{tmp}/jobs"
            listed = mock.patch.object(project, "run", return_value=f"worktree {tmp}\n")
            with mock.patch.dict(os.environ, env), listed:
                self.assertRaises(MeasureError, project.job_counts, ROOT, NOW)
                Path(tmp, "jobs").mkdir()
                self.assertRaisesRegex(MeasureError, "no job records", project.job_counts, ROOT, NOW)
                Path(tmp, "events").mkdir()
                Path(tmp, "events/2026-01-08.jsonl").write_text("")
                self.assertRaises(MeasureError, project.questions_unprompted, NOW)
                Path(tmp, "decisions/shown").mkdir(parents=True)
                self.assertRaises(MeasureError, project.questions_unprompted, NOW)

    def job(self, folder: Path, name: str, due: int = 60, **more: object) -> None:
        at = {
            k: (NOW + timedelta(minutes=m)).isoformat() for k, m in (("started", -300), ("updated", -5), ("due", due))
        }
        row = job_record.BLANK | at | {"id": name, "state": "running", "branch": f"agent/claude/{name}"} | more
        (folder / f"{name}.json").write_text(json.dumps(row))

    def test_the_job_records_give_the_lost_and_the_late_jobs(self) -> None:
        ended = {"number": 5, "state": "MERGED", "headRefName": "agent/claude/landed", "body": "", "mergedAt": None}
        ended |= {"createdAt": (NOW - timedelta(hours=1)).isoformat(), "closedAt": NOW.isoformat()}
        with tempfile.TemporaryDirectory() as tmp, mock.patch.dict(os.environ, {"HART_JOBS_DIR": tmp}):
            at = Path(tmp)
            self.job(at, "ahead", who={"session": "s"})
            self.job(at, "late", -1, who={"session": "s"})
            self.job(at, "lost", who={"session": "gone"})
            self.job(at, "landed", -90, who={"session": "gone"})
            self.job(at, "stuck", -90, who={"session": "s"}, blocked_on={"kind": "owner", "why": "x"})
            self.job(at, "waits", -90, who={"session": "gone"}, state="review", pr=9)
            self.job(at, "old", -90, state="ended", ended=NOW.isoformat())
            unstarted = {"started": "", "queued": NOW.isoformat(), "branch": ""}
            self.job(at, "queued", -90, state="queued", order=1, **unstarted)
            self.job(at, "dropped", -90, state="ended", ended=NOW.isoformat(), **unstarted)
            here = mock.patch.object(project.job_record, "worktrees", return_value={"agent/claude/late"})
            live = mock.patch.object(project.session_registry, "running_sessions", return_value={"s": 1})
            with here, live, mock.patch.object(project, "run", return_value=json.dumps([ended])):
                self.assertEqual(project.job_counts(ROOT, NOW), {"lost_jobs": 1, "late_jobs": 1})
                late = json.loads((at / "late.json").read_text())
                self.addCleanup(time.tzset)
                with mock.patch.dict(os.environ, {"TZ": "Asia/Tokyo"}):  # why: east of UTC, so a wrong zone shows
                    time.tzset()
                    naive = (NOW - timedelta(minutes=1)).astimezone().replace(tzinfo=None).isoformat()
                    (at / "late.json").write_text(json.dumps(late | {"due": naive}))
                    self.assertEqual(project.job_counts(ROOT, NOW)["late_jobs"], 1, "a time with no zone is the host's")
                time.tzset()
            many = json.dumps([ended] * 1000)
            for gone in ({"side_effect": MeasureError("502")}, *({"return_value": x} for x in (many, "{}", '""'))):
                with here, live, mock.patch.object(project, "run", **gone):
                    self.assertRaises(MeasureError, project.job_counts, ROOT, NOW)
            unknown = mock.patch.object(project.session_registry, "running_sessions", return_value=None)
            with here, unknown, mock.patch.object(project, "run", return_value="[]"):
                self.assertRaises(MeasureError, project.job_counts, ROOT, NOW)
            (at / "ahead.json").write_text("{")
            with here, live, mock.patch.object(project, "run", return_value="[]"):
                self.assertRaises(MeasureError, project.job_counts, ROOT, NOW)

    def test_a_session_file_that_cannot_be_read_gives_no_figure(self) -> None:
        with tempfile.TemporaryDirectory() as jobs, tempfile.TemporaryDirectory() as tmp:
            self.job(Path(jobs), "a", who={"session": "s"})
            file = Path(tmp, "1.json")
            file.write_text(json.dumps({"pid": os.getpid(), "sessionId": "s"}))
            here = mock.patch.object(project.job_record, "worktrees", return_value=set())
            env = mock.patch.dict(os.environ, {"HART_JOBS_DIR": jobs, "HART_SESSIONS_DIR": tmp})
            with env, here, mock.patch.object(project, "run", return_value="[]"):
                self.assertEqual(project.job_counts(ROOT, NOW), {"lost_jobs": 0, "late_jobs": 0})
                file.write_text("{")
                self.assertRaises(MeasureError, project.job_counts, ROOT, NOW)

    def test_a_question_never_printed_counts_after_an_hour_also_when_a_prompt_marked_it(self) -> None:
        asked = [{"id": n, "at": (NOW - timedelta(hours=h)).isoformat()} for n, h in (("a", 2), ("b", 2), ("c", 0))]
        with tempfile.TemporaryDirectory() as tmp:
            Path(tmp, "shown").mkdir()
            Path(tmp, "shown/session").write_text("a\nb\n")
            Path(tmp, "printed.txt").write_text("a\n")
            Path(tmp, "2026-01-08.jsonl").write_text("")
            env = {"HART_EVENTS_DIR": tmp, "HART_DECISIONS_FILE": f"{tmp}/answers.jsonl"}
            asks = mock.patch.object(project.decisions, "recent_questions", return_value=asked)
            with mock.patch.dict(os.environ, env), asks:
                self.assertEqual(project.questions_unprompted(NOW), {"questions_unprompted": 1})


class Counts(unittest.TestCase):
    def test_lines_merges_and_reverts_of_a_small_repo(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            repo = Path(tmp)
            git(repo, "init", "-q", "-b", "main")
            git(repo, "commit", "-q", "--allow-empty", "-m", "start")
            factory = {
                "factory/a.py": "1\n2\n",
                "factory/tests/t.py": "1\n2\n3\n",
                "factory/é.md": "",
                ".claude/hooks/h.sh": "1\n",
            }
            merge(repo, "one", "factory only", factory)
            merge(repo, "two", 'Revert "x"', {"www/a.js": "1\n" * 6, "www/a.md": "1\n", "www/tests/b.js": "1\n"})
            tree = Tree(repo, repo, git(repo, "rev-parse", "HEAD"))
            now = datetime.now(UTC)
            lines = project.line_shares(tree)
            self.assertEqual((lines["factory_lines_per_railroad_line"], lines["test_lines_per_code_line"]), (0.5, 1))
            self.assertEqual(project.factory_only_share(tree, now), {"factory_only_merge_share": 0.5})
            self.assertEqual(project.reverts(tree, now), {"merges": 2, "reverts_per_100_merges": 50})
            self.assertRaises(MeasureError, project.reverts, tree, now + timedelta(days=30))

    def test_the_lines_of_the_rerail_page(self) -> None:
        known = subprocess.run(["git", "cat-file", "-e", RERAIL_START], cwd=ROOT, capture_output=True, check=False)
        if known.returncode:
            self.skipTest("a shallow clone without the start of rerail")
        got = project.line_shares(Tree(ROOT, ROOT, RERAIL_START))
        self.assertEqual((got["factory_lines"], got["factory_test_lines"]), (46125, 59536))

    def test_the_median_hours_to_merge(self) -> None:
        rows = [{"createdAt": "2026-01-01T00:00:00Z", "mergedAt": f"2026-01-01T0{h}:00:00Z"} for h in (1, 2, 6)]
        with mock.patch.object(project, "run", return_value=json.dumps(rows)):
            self.assertEqual(project.hours_to_merge(ROOT, NOW), {"median_hours_to_merge": 2})


class Cards(unittest.TestCase):
    def score(self, card: str, collect: object) -> dict:
        with mock.patch.dict(nightly.COLLECT, {card: collect}):
            return nightly.score_card(card, Tree(ROOT, ROOT, "c" * 40), RUBRIC)

    def test_the_project_card_has_a_new_label_and_the_four_areas(self) -> None:
        got = self.score("project", lambda t, r: (FULL, {}))
        self.assertEqual((got["value"], got["label"], len(got["breakdown"]["areas"])), (10.0, "v6", 4))
        parts = {"worktree_leftovers", "lost_jobs", "late_jobs", "questions_unprompted"}
        self.assertEqual(set(RUBRIC["project"]["Housekeeping"]), parts)

    def test_without_a_login_the_alerts_have_no_value_and_the_others_stay(self) -> None:
        with tempfile.TemporaryDirectory() as tmp, mock.patch.dict(os.environ, {"HART_EVENTS_DIR": f"{tmp}/none"}):
            no_login = mock.patch.object(project, "run", side_effect=MeasureError("HTTP 403"))
            clean = mock.patch.object(project, "check_verdict", side_effect=lambda root, name, *_: {name: 0})
            with no_login, clean:
                got = self.score("project", project.project_measures)
        self.assertIsNone(got["value"])
        self.assertEqual(got["measures"], {"private_text_fails": 0, "private_hosts_fails": 0})
        self.assertIn("secret_scanning_open_alerts", got["breakdown"]["areas"][2]["not_measured"])
        self.assertEqual(got["breakdown"]["errors"]["secret_scanning_open_alerts"], "MeasureError")
        self.assertNotIn("403", json.dumps(got))

    def test_the_lean_counts_are_shown_and_not_scored(self) -> None:
        got = self.score("lean", lambda t, r: ({"ci_minutes_1_day": 12.0}, {}))
        self.assertEqual((got["value"], got["breakdown"]["areas"]), (None, []))
        self.assertEqual(nightly.shown("lean", got), "ci_minutes_1_day 12.0")
        self.assertTrue(nightly.complete("lean", got))


if __name__ == "__main__":
    unittest.main()
