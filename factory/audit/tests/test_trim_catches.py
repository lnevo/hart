"""factory/audit/trim_catches.py: catches per check step from PR check runs (wiki/projects/repo-trim.md, F0)."""

from __future__ import annotations

import json
import sys
import tempfile
import unittest
from datetime import date
from pathlib import Path
from unittest import mock

sys.path[:0] = [
    str(p / "tools/hartlib/src") for p in Path(__file__).resolve().parents if (p / "tools/hartlib/src").is_dir()
][:1] or sys.exit(f"no tools/hartlib/src above {__file__}")
import hartlib.root  # noqa: E402

hartlib.root.use("factory/audit")
import trim_catches as tc  # noqa: E402

LOG = (
    "2026-12-11T12:59:12.78Z --- unit-portal FAILED (45s)\n"
    "2026-12-11T12:59:12.79Z FAILED (failures=7, skipped=4)\n"
    "2026-12-11T12:58:00.00Z EARLY FAILURE: ruff FAILED (3s), more jobs still running\n"
    "2026-12-11T12:58:01.00Z EARLY FAILURE: unit-guards test_audit_fails FAILED (5s), more jobs still running\n"
    "2026-12-11T12:59:12.85Z FAILED\n"
)


def run(i: int, branch: str, sha: str, conclusion: str) -> tc.Run:
    return tc.Run(i, branch, sha, f"2026-12-0{i}T00:00:00Z", conclusion, (100 + i,))


class LocalLog(unittest.TestCase):
    def test_local_failures_are_counted_by_step_and_where_they_ran(self) -> None:
        rows = [
            "2026-12-14T10:00:00Z\tcheck\truff\t3\tfailed\twarm\twt\tready",
            "2026-12-14T10:01:00Z\tcheck\truff\t3\tfailed\twarm\twt\tstatic",
            "2026-12-14T10:02:00Z\tcheck\truff\t3\tok\twarm\twt\tstatic",
            "2026-12-14T10:03:00Z\tcheck\tmypy\t3\tfailed\twarm\twt",
            "2026-12-14T10:04:00Z\tpanels\ttables\t3\tfailed\twarm\twt",
            "2026-11-01T10:00:00Z\tcheck\tmypy\t3\tfailed\twarm\twt\tready",
        ]
        with tempfile.TemporaryDirectory() as tmp:
            log = Path(tmp) / "t.tsv"
            log.write_text("\n".join(rows) + "\n", encoding="utf-8")
            self.assertEqual(
                tc.local_catches(log, "2026-12-01"), {"ruff": {"ready": 1, "static": 1}, "mypy": {"unknown": 1}}
            )
            self.assertEqual(tc.local_catches(Path(tmp) / "none"), {})


class Logs(unittest.TestCase):
    def test_the_failed_jobs_are_read_from_check_sh_lines(self) -> None:
        self.assertEqual(tc.failed_steps(LOG), {"unit-portal", "ruff", "unit-guards"})

    def test_an_older_log_names_the_section_that_holds_a_failure_line(self) -> None:
        old = (
            "T1Z --- phase02\nT2Z PASS all\nT3Z --- agent-docs\nT4Z FAIL AGENTS.md: missing path x\nT5Z --- unit-jmri\n"
        )
        old += "T6Z OK\nT7Z --- tracked\nT8Z Traceback (most recent call last):\nT9Z FAILED\n"
        self.assertEqual(tc.failed_steps(old), {"agent-docs", "tracked"})

    def test_a_sharded_run_reads_the_shards_and_an_older_run_its_check_job(self) -> None:
        sharded = [
            {"name": "check shard 1/3", "conclusion": "failure", "id": 1},
            {"name": "check", "conclusion": "failure", "id": 2},
            {"name": "guards", "conclusion": "failure", "id": 3},
            {"name": "check shard 2/3", "conclusion": "success", "id": 4},
        ]
        self.assertEqual([j["id"] for j in tc.log_jobs(sharded)], [1])
        self.assertEqual([j["id"] for j in tc.log_jobs([{"name": "check", "conclusion": "failure", "id": 9}])], [9])

    def test_run_failures_names_the_guards_and_the_logged_jobs(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            cache = Path(tmp)
            (cache / "jobs").mkdir()
            (cache / "logs").mkdir()
            self.assertIsNone(tc.run_failures(cache, 5))
            jobs = [
                {"name": "guards", "conclusion": "failure", "id": 7},
                {"name": "check shard 1/3", "conclusion": "failure", "id": 8},
                {"name": "report-cards", "conclusion": "failure", "id": 6},
            ]
            (cache / "jobs/5.json").write_text(json.dumps({"jobs": jobs}), encoding="utf-8")
            (cache / "logs/8.txt").write_text(LOG, encoding="utf-8")
            self.assertEqual(
                tc.run_failures(cache, 5), {"guards", "report-cards", "unit-portal", "ruff", "unit-guards"}
            )


class Fetch(unittest.TestCase):
    def test_runs_come_from_pull_requests_and_pushes_to_main(self) -> None:
        asked: list[str] = []

        def answer(path: str, _root: Path, raw: bool = False) -> str:
            asked.append(path)
            main = "event=push&branch=main" in path
            row = {"id": 2 if main else 1, "name": "check", "head_branch": "main" if main else "b", "head_sha": "s"}
            return json.dumps({"workflow_runs": [row | {"created_at": f"2026-12-0{row['id']}T00:00:00Z"}]})

        with mock.patch.object(tc, "gh", answer), mock.patch.object(tc, "date", FixedDate):
            got = tc.fetch_runs(Path("."), 3)
        self.assertEqual([(r["id"], r["branch"]) for r in got], [(1, "b"), (2, "main")])
        self.assertEqual(len(asked), 2)
        self.assertIn("event=pull_request&created=2026-12-08..2026-12-11", asked[0])
        self.assertIn("event=push&branch=main&created=2026-12-08..2026-12-11", asked[1])

    def test_a_red_run_on_main_fixed_by_the_next_push_is_a_catch(self) -> None:
        runs = [
            tc.Run(1, "main", "m1", "2026-12-01T00:00:00Z", "failure", ()),
            tc.Run(2, "main", "m2", "2026-12-02T00:00:00Z", "success", ()),
        ]
        got = tc.catches(runs, {1: {"ruff"}}.get, {"ruff": ["ruff.toml"]}, lambda a, b: ["ruff.toml"], {})
        self.assertEqual(got["steps"]["ruff"], {"failures": 1, "catches": 1, "prs": ["main"]})


class MainRuns(unittest.TestCase):
    def test_on_main_a_step_reads_its_script_inputs_and_outputs_not_its_quiet_inputs(self) -> None:
        step = {"cmd": ["python3", "factory/audit/scan.py"], "outputs": ["www/x.html"], "quiet_inputs": ["**/*.py"]}
        steps = {"scan": tc.step_reads(step)}
        on_main = {"scan": tc.step_reads(step, quiet=False)}
        self.assertNotIn("**/*.py", on_main["scan"])
        self.assertIn("www/x.html", on_main["scan"])

        def count(branch: str, files: list[str]) -> int:
            runs = [
                tc.Run(1, branch, "a1", "2026-12-01T00:00:00Z", "failure", ()),
                tc.Run(2, branch, "a2", "2026-12-02T00:00:00Z", "success", ()),
            ]
            got = tc.catches(runs, {1: {"scan"}}.get, tc.Steps(steps, on_main), lambda a, b: files, {})
            return got["steps"]["scan"]["catches"]

        self.assertEqual(count("main", ["ops/other.py"]), 0)
        self.assertEqual(count("agent/claude/x", ["ops/other.py"]), 1)
        self.assertEqual(count("main", ["www/x.html"]), 1)


class FixedDate(date):
    @classmethod
    def today(cls) -> FixedDate:
        return cls(2026, 12, 11)


class Windows(unittest.TestCase):
    def test_the_window_is_cut_into_weeks_that_cover_every_day(self) -> None:
        got = tc.windows(date(2026, 12, 11), 10)
        self.assertEqual(got, [("2026-12-05", "2026-12-11"), ("2026-12-01", "2026-12-04")])


class Reads(unittest.TestCase):
    STEP = {
        "cmd": ["python3", "factory/audit/x.py", "--check"],
        "inputs": ["a/b.csv", {"path": "c/", "label": "l"}],
        "outputs": ["www/x.html"],
        "quiet_inputs": ["d/**/*.py"],
        "programs": {"ruff": ["ruff.toml"]},
    }

    def test_script_inputs_outputs_quiet_inputs_and_programs_are_read(self) -> None:
        want = ["factory/audit/x.py", "factory/audit/*", "a/b.csv", "c/", "www/x.html", "d/**/*.py", "ruff.toml"]
        self.assertEqual(tc.step_reads(self.STEP), want)

    def test_a_glob_or_a_folder_matches_the_files_under_it(self) -> None:
        reads = tc.step_reads(self.STEP)
        self.assertTrue(tc.reads(reads, "d/e/f.py"))
        self.assertTrue(tc.reads(reads, "c/x.txt"))
        self.assertFalse(tc.reads(reads, "a/other.csv"))
        self.assertTrue(tc.reads(reads, "factory/audit/beside.py"))
        self.assertFalse(tc.reads(reads, "factory/audit/tests/test_x.py"))


class Catch(unittest.TestCase):
    STEPS = {"ruff": ["ruff.toml"], "lint": ["x.py"]}

    def count(self, runs: list[tc.Run], fails: dict[int, set[str]], files: list[str]) -> dict:
        return tc.catches(runs, fails.get, self.STEPS, lambda a, b: files, {"old.toml": "ruff.toml"})

    def test_a_failure_then_a_push_that_changes_what_the_step_reads_is_a_catch(self) -> None:
        runs = [run(1, "b", "s1", "failure"), run(2, "b", "s2", "success")]
        got = self.count(runs, {1: {"ruff", "lint"}}, ["old.toml"])
        self.assertEqual(got["steps"]["ruff"], {"failures": 1, "catches": 1, "prs": [101]})
        self.assertEqual(got["steps"]["lint"], {"failures": 1, "catches": 0, "prs": []})

    def test_no_next_push_a_rerun_of_one_head_or_an_unread_run_is_no_catch(self) -> None:
        runs = [run(1, "b", "s1", "failure"), run(2, "b", "s1", "failure"), run(3, "c", "t1", "failure")]
        got = self.count(runs, {1: {"ruff"}, 2: {"ruff"}}, ["ruff.toml"])
        self.assertEqual(got["steps"]["ruff"], {"failures": 1, "catches": 0, "prs": []})
        self.assertEqual(got["unread_runs"], [3])


if __name__ == "__main__":
    unittest.main()
