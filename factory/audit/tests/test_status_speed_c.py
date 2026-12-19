"""Portal speed part C: wiki/decisions/ADR-040-site-deploys-recorded-current-one-at-a-time.md"""

from __future__ import annotations

import json
import subprocess
import sys
import tempfile
import unittest
from datetime import UTC, date, datetime, timedelta
from pathlib import Path
from typing import Any

sys.path[:0] = [
    str(p / "tools/hartlib/src") for p in Path(__file__).resolve().parents if (p / "tools/hartlib/src").is_dir()
][:1] or sys.exit(f"no tools/hartlib/src above {__file__}")
import hartlib.root  # noqa: E402

hartlib.root.use("factory/status", "factory/agent")
import git_batch  # noqa: E402
import github_prs  # noqa: E402
import merge_flow  # noqa: E402
import merge_local  # noqa: E402
import news  # noqa: E402
import work_github  # noqa: E402

GIT = ["git", "-c", "user.name=t", "-c", "user.email=t@example.invalid"]


def git(repo: Path, *args: str, env: dict[str, str] | None = None) -> str:
    return subprocess.run(
        [*GIT, "-C", str(repo), *args], check=True, capture_output=True, text=True, env=env
    ).stdout.strip()


def make_repo(root: Path) -> Path:
    repo = root / "repo"
    repo.mkdir()
    git(repo, "init", "-q", "-b", "main")
    (repo / "wiki/projects").mkdir(parents=True)
    (repo / "wiki/projects/a.md").write_bytes(b"# A\r\nline\r\n")
    (repo / "wiki/projects/b.md").write_text("# B\n", encoding="utf-8")
    (repo / "wiki/projects/skip.txt").write_text("x", encoding="utf-8")
    git(repo, "add", "-A")
    git(repo, "commit", "-q", "-m", "base")
    return repo


class Batch(unittest.TestCase):
    def setUp(self) -> None:
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.root = Path(self.tmp.name)
        self.repo = make_repo(self.root)
        self.cache = self.root / "cache"

    def reader(self) -> git_batch.Reader:
        return git_batch.Reader(self.repo, "main", self.cache)

    def test_reads_match_git_show_and_ls_tree(self) -> None:
        r = self.reader()
        self.addCleanup(r.close)
        self.assertEqual(r.read("wiki/projects/a.md"), git(self.repo, "show", "main:wiki/projects/a.md") + "\n")
        self.assertEqual(r.read("wiki/projects/a.md"), "# A\nline\n")
        self.assertEqual(
            r.names("wiki/projects/"), git(self.repo, "ls-tree", "--name-only", "main", "wiki/projects/").split()
        )
        self.assertTrue(r.exists("wiki/projects") and r.exists("wiki/projects/b.md"))
        self.assertFalse(r.exists("wiki/nothing"))
        self.assertEqual(r.names("wiki/nothing/"), [])
        with self.assertRaises(subprocess.CalledProcessError):
            r.read("wiki/nothing.md")

    def test_pages_are_the_md_files_of_the_folder_and_only_filters(self) -> None:
        r = self.reader()
        self.addCleanup(r.close)
        self.assertEqual(work_github.batch_pages(r, "wiki/projects/", None), {"a": "# A\nline\n", "b": "# B\n"})
        self.assertEqual(work_github.batch_pages(r, "wiki/projects/", {"b"}), {"b": "# B\n"})

    def test_the_next_run_at_the_same_sha_answers_from_the_cache_without_git(self) -> None:
        first = self.reader()
        first.read("wiki/projects/b.md")
        first.names("wiki/projects/")
        first.close()
        again = self.reader()
        self.assertEqual(again.read("wiki/projects/b.md"), "# B\n")
        self.assertEqual(len(again.names("wiki/projects/")), 3)
        self.assertIsNone(again.proc, "no cat-file process was started")

    def test_a_new_commit_starts_a_new_cache_file_and_old_ones_are_dropped(self) -> None:
        for i in range(git_batch.KEPT + 2):
            (self.repo / "n.txt").write_text(str(i), encoding="utf-8")
            git(self.repo, "add", "-A")
            git(self.repo, "commit", "-q", "-m", f"c{i}")
            r = self.reader()
            r.read("n.txt")
            r.close()
        self.assertEqual(len(list(self.cache.glob("*.json"))), git_batch.KEPT)

    def test_memo_runs_once_per_sha(self) -> None:
        r = self.reader()
        calls: list[int] = []

        def once() -> int:
            calls.append(1)
            return 7

        self.assertEqual([r.memo("k", once) for _ in range(2)], [7, 7])
        self.assertEqual(calls, [1])


class Merges(unittest.TestCase):
    def test_merge_commits_become_the_records_gh_gave(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            repo = make_repo(Path(tmp))
            git(repo, "checkout", "-q", "-b", "agent/claude/x")
            (repo / "f.txt").write_text("f", encoding="utf-8")
            git(repo, "add", "-A")
            git(repo, "commit", "-q", "-m", "work")
            git(repo, "checkout", "-q", "main")
            git(
                repo,
                "merge",
                "--no-ff",
                "-q",
                "agent/claude/x",
                "-m",
                "Merge pull request #12 from lnevo/agent/claude/x",
                "-m",
                "The PR title",
            )
            got = merge_local.merged(repo, "main", date.today() - timedelta(days=1))
            git_batch.close_all()
        assert got is not None
        self.assertEqual(len(got), 1)
        rec = got[0]
        self.assertEqual(
            (rec["number"], rec["title"], rec["headRefName"], rec["url"]),
            (12, "The PR title", "agent/claude/x", "https://github.com/lnevo/hart/pull/12"),
        )
        self.assertRegex(rec["mergedAt"], r"^\d{4}-\d\d-\d\dT\d\d:\d\d:\d\dZ$")
        self.assertEqual(len(rec["mergeCommit"]["oid"]), 40)

    def test_a_subject_that_is_not_a_pr_merge_is_skipped(self) -> None:
        sep, end = merge_local.SEP, merge_local.END
        log = f"{'a' * 40}{sep}1766000000{sep}Merge branch 'x'{sep}{end}"
        self.assertEqual(merge_local.parse(log), [])

    def test_adopt_takes_the_prs_own_title_and_time_when_it_was_read(self) -> None:
        local = [{"number": 1, "title": "from commit", "mergedAt": "2026-12-10T10:00:00Z"}, {"number": 2, "title": "t"}]
        prs = [{"number": 1, "state": "MERGED", "title": "from PR", "mergedAt": "2026-12-10T10:00:01Z"}]
        got = merge_local.adopt(local, prs)
        self.assertEqual((got[0]["title"], got[0]["mergedAt"], got[1]), ("from PR", "2026-12-10T10:00:01Z", local[1]))
        self.assertEqual(merge_local.adopt(local, None), local)

    def test_remote_moved_compares_ls_remote_with_the_tracking_ref(self) -> None:
        def run_with(remote: str, ours: str):
            def run(argv: list[str], **_kw: Any) -> subprocess.CompletedProcess[str]:
                out = f"{remote}\trefs/heads/main\n" if "ls-remote" in argv else f"{ours}\n"
                return subprocess.CompletedProcess(argv, 0, out, "")

            return run

        self.assertFalse(merge_local.remote_moved("/r", run=run_with("a" * 40, "a" * 40)))
        self.assertTrue(merge_local.remote_moved("/r", run=run_with("b" * 40, "a" * 40)))

        def fails(argv: list[str], **_kw: Any) -> Any:
            raise subprocess.CalledProcessError(128, argv)

        self.assertFalse(merge_local.remote_moved("/r", run=fails))


class Runs(unittest.TestCase):
    def test_warm_read_with_local_merges_asks_for_runs_since_the_last_read_only(self) -> None:
        calls: list[list[str]] = []

        def gh(cmd: list[str], **_kw: Any) -> subprocess.CompletedProcess[str]:
            calls.append(cmd)
            return subprocess.CompletedProcess(cmd, 0, "[]", "")

        today = date(2026, 12, 10)
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / "c.json"
            local = [{"number": 5, "mergedAt": "2026-12-10T08:00:00Z"}]
            merge_flow.github_with(gh, (today, 3), local, path, 100000.0)
            self.assertEqual(len([c for c in calls if c[1] == "pr"]), 0, "no merged-PR search")
            self.assertEqual(len(calls), 4, "cold: a call per day")
            calls.clear()
            merged, _runs, ok = merge_flow.github_with(gh, (today, 3), local, path, 100000.0 + merge_flow.TTL)
            self.assertTrue(ok)
            self.assertEqual(merged, local)
            self.assertEqual(len(calls), 1)
            self.assertEqual(calls[0][calls[0].index("--created") + 1], ">=1970-01-01T00:00:00Z")

    def test_a_cached_run_still_running_pulls_the_start_back(self) -> None:
        cache = {"read_at": 1000000.0, "runs": [{"status": "in_progress", "createdAt": "1970-01-05T00:10:00Z"}]}
        self.assertEqual(merge_flow.runs_from(cache), "1970-01-05T00:10:00Z")
        cache["runs"] = []
        self.assertEqual(merge_flow.runs_from(cache), "1970-01-11T00:00:00Z")

    def test_the_start_is_midnight_of_the_previous_day(self) -> None:
        # why: a finished run that is re-run keeps its createdAt, so it must stay inside the window
        cache = {"read_at": 86400.0 * 10 + 3600.0, "runs": []}
        self.assertEqual(merge_flow.runs_from(cache), "1970-01-10T00:00:00Z")


def pr_row(number: int, updated: str, state: str = "OPEN", checks: str = "COMPLETED") -> dict[str, Any]:
    return {
        "number": number,
        "state": state,
        "updatedAt": updated,
        "statusCheckRollup": [{"name": "check", "status": checks, "conclusion": "SUCCESS"}],
    }


class OpenPrs(unittest.TestCase):
    NOW = datetime(2026, 12, 10, 12, 0, tzinfo=UTC)

    def run_read(self, cache: Path, prs: list[dict[str, Any]], views: dict[int, dict[str, Any]], now: datetime):
        calls: list[list[str]] = []

        def gh(cmd: list[str], **_kw: Any) -> subprocess.CompletedProcess[str]:
            calls.append(cmd)
            if cmd[2] == "view":
                return subprocess.CompletedProcess(cmd, 0, json.dumps(views[int(cmd[3])]), "")
            if "--search" in cmd:
                found = [p for p in prs if p["updatedAt"] >= cmd[cmd.index("--search") + 1][len("updated:>=") :]]
            else:
                found = [p for p in prs if p["state"] == "OPEN"]
            return subprocess.CompletedProcess(cmd, 0, json.dumps(found or []), "")

        return github_prs.read(gh, now, 14, "/repo", cache), calls

    def test_open_prs_come_from_the_cache_and_only_the_running_ones_are_read_again(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            cache = Path(tmp) / "c.json"
            first = [
                pr_row(1, "2026-12-10T10:00:00Z", checks="COMPLETED"),
                pr_row(2, "2026-12-10T10:01:00Z", checks="IN_PROGRESS"),
            ]
            self.run_read(cache, first, {}, self.NOW)
            done = {
                **first[1],
                "statusCheckRollup": [{"name": "check", "status": "COMPLETED", "conclusion": "SUCCESS"}],
            }
            got, calls = self.run_read(cache, first, {2: done}, self.NOW + timedelta(minutes=1))
            assert got is not None
            self.assertEqual([c[2] for c in calls if c[1] == "pr"], ["list", "view"], "one search, one view of #2")
            self.assertNotIn(["--state", "open"], [c[5:7] for c in calls])
            self.assertEqual(
                {p["number"]: p["statusCheckRollup"][0]["status"] for p in got}, {1: "COMPLETED", 2: "COMPLETED"}
            )

    def test_a_pr_the_search_returns_closed_leaves_the_open_list(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            cache = Path(tmp) / "c.json"
            self.run_read(cache, [pr_row(1, "2026-12-10T10:00:00Z")], {}, self.NOW)
            merged = pr_row(1, "2026-12-10T12:00:30Z", state="MERGED")
            got, _calls = self.run_read(cache, [merged], {}, self.NOW + timedelta(minutes=1))
            assert got is not None
            self.assertEqual([(p["number"], p["state"]) for p in got], [(1, "MERGED")])

    def test_a_full_open_list_is_read_again_after_half_an_hour(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            cache = Path(tmp) / "c.json"
            self.run_read(cache, [pr_row(1, "2026-12-10T10:00:00Z")], {}, self.NOW)
            _got, calls = self.run_read(
                cache, [pr_row(1, "2026-12-10T10:00:00Z")], {}, self.NOW + github_prs.FULL_OPEN_EVERY
            )
            self.assertIn(["--state", "open"], [c[5:7] for c in calls])


class Tags(unittest.TestCase):
    NOW = datetime(2026, 12, 10, 12, 0, tzinfo=UTC)

    @staticmethod
    def record(text: str, at: str, url: str, pr: bool = False) -> dict[str, Any]:
        return {"body": f"Brief: {text}", "html_url": url, "created_at": at, "user": "u", "pr": pr}

    def test_a_second_read_asks_since_the_last_one_and_keeps_the_earlier_lines(self) -> None:
        asked: list[str] = []

        def gh_with(rec: dict[str, Any]):
            def gh(args: list[str]) -> str:
                asked.append(args[2])
                return json.dumps(rec) if "/issues?" in args[2] else ""

            return gh

        with tempfile.TemporaryDirectory() as tmp:
            cache = Path(tmp) / "t.json"
            news.fetch_tags(self.NOW, cache, gh_with(self.record("old line", "2026-12-09T10:00:00Z", "u1", True)))
            later = self.NOW + timedelta(minutes=11)
            got, warn = news.fetch_tags(later, cache, gh_with(self.record("new line", "2026-12-10T12:05:00Z", "u2")))
        self.assertEqual(warn, [])
        self.assertIn("since=2026-12-10T11:50:00Z", asked[2])
        self.assertEqual(sorted(t["text"] for t in got["lines"]), ["new line", "old line"])
        self.assertEqual(len(got["opened"]), 1)

    def test_a_full_read_comes_after_six_hours(self) -> None:
        asked: list[str] = []

        def gh(args: list[str]) -> str:
            asked.append(args[2])
            return ""

        with tempfile.TemporaryDirectory() as tmp:
            cache = Path(tmp) / "t.json"
            news.fetch_tags(self.NOW, cache, gh)
            news.fetch_tags(self.NOW + news.FULL_EVERY, cache, gh)
        self.assertIn("since=2026-12-03T18:00:00Z", asked[-2])


if __name__ == "__main__":
    unittest.main()
