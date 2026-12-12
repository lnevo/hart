"""make land's Reviewed: warning (P-L16, P-L35) and mixing rule (P-L35, process-reset.md); land_case.py's fake GitHub."""

from __future__ import annotations

import contextlib
import importlib.util
import io
import json
import re
import sys
import tempfile
import unittest
from pathlib import Path
from types import ModuleType
from typing import Any

sys.path[:0] = [
    str(p / "tools/hartlib/src") for p in Path(__file__).resolve().parents if (p / "tools/hartlib/src").is_dir()
][:1] or sys.exit(f"no tools/hartlib/src above {__file__}")
import hartlib.root  # noqa: E402

ROOT = hartlib.root.REPO_ROOT


def load(path: Path, name: str) -> ModuleType:
    spec = importlib.util.spec_from_file_location(name, path)
    assert spec and spec.loader
    module = importlib.util.module_from_spec(spec)
    sys.modules[name] = module
    spec.loader.exec_module(module)
    return module


BASE = load(ROOT / "factory/audit/tests/land_case.py", "hart_land_review_base")
LAND = BASE.LAND
REVIEWED = "Reviewed: /code-review high, 4 findings, 3 fixed after finding-verifier"
CLEAN, MERGED = BASE.CLEAN, BASE.MERGED


def setUpModule() -> None:
    BASE.setUpModule()


def tearDownModule() -> None:
    BASE.tearDownModule()


def fake(paths: list[Any], body: str = "", login: str = "lnevo-agent", **pr: Any) -> Any:
    gh = BASE.FakeGitHub()
    files = [p if isinstance(p, dict) else {"path": p} for p in paths]
    gh.pr.update(files=files, body=body, author={"login": login}, **pr)
    return gh


def land(gh: Any) -> tuple[int, str]:
    buf = io.StringIO()
    with contextlib.redirect_stdout(buf):
        code = BASE.lander(gh).land(12, watch_main=False)
    return code, buf.getvalue()


class FlakyFiles:
    def __init__(self, gh: Any, fail_on: int) -> None:
        self.gh, self.calls, self.fail_on, self.reads = gh, gh.calls, fail_on, 0

    def __call__(self, args: list[str]) -> str:
        if args[:2] == ["api", "--paginate"]:
            self.reads += 1
            if self.reads == self.fail_on:
                raise LAND.LandError("gh api failed (exit 1): HTTP 502")
        return str(self.gh(args))

    def merge_call(self) -> list[str] | None:
        return self.gh.merge_call()  # type: ignore[no-any-return]


class FailingFiles:
    def __init__(self, gh: Any) -> None:
        self.gh, self.calls = gh, gh.calls

    def __call__(self, args: list[str]) -> str:
        if args[:2] == ["api", "--paginate"]:
            raise LAND.LandError("gh api failed (exit 1): HTTP 502")
        return str(self.gh(args))

    def merge_call(self) -> list[str] | None:
        return self.gh.merge_call()  # type: ignore[no-any-return]


class Hooked:
    def __init__(self, gh: Any, answer: Any) -> None:
        self.gh, self.calls, self.answer = gh, gh.calls, answer

    def __call__(self, args: list[str]) -> str:
        return str(self.answer(args))

    def merge_call(self) -> list[str] | None:
        return self.gh.merge_call()  # type: ignore[no-any-return]


class Refused(unittest.TestCase):
    def assert_refused(self, gh: Any, *words: str) -> str:
        code, out = land(gh)
        self.assertEqual(code, 1, out)
        for w in words:
            self.assertIn(w, out)
        self.assertIn("Nothing was merged", out)
        self.assertIsNone(gh.merge_call(), "auto-merge is never armed")
        main_reads = [c for c in gh.calls if c[:1] == ["api"] and c[1:2] not in (["--paginate"], ["graphql"])]
        self.assertEqual(main_reads, [], "refused before main is read")
        return out

    def test_a_failed_file_list_is_refused(self) -> None:
        gh = FailingFiles(fake(["www/index.html"]))
        self.assert_refused(gh, "the review rule cannot be checked on PR #12", "HTTP 502")

    def test_an_empty_file_list_is_refused(self) -> None:
        self.assert_refused(fake([]), "gh listed no changed file for PR #12")

    def test_a_commit_also_on_another_open_pr_is_refused_naming_that_pr(self) -> None:
        gh = fake(["www/index.html"])
        shared = {"oid": "e" * 40, "messageHeadline": "P-L21: other lane's work"}
        gh.pr["commits"] = [shared, {"oid": "f" * 40, "messageHeadline": "fix: this lane"}]
        gh.others = [{"number": 9, "author": {"login": "lnevo"}, "commits": [shared]}]
        self.assert_refused(gh, "PR #12 carries 1 commit(s) of another open PR", "eeeeeeeeeeee P-L21", "PR #9")

    def test_an_unreadable_pr_list_is_refused(self) -> None:
        for listing in ("not json", "[]", '[{"number": 12, "commits": ["oid"]}]'):
            with self.subTest(listing=listing):
                gh = fake(["www/index.html"])

                def answer(args: list[str], gh: Any = gh, listing: str = listing) -> str:
                    return listing if args[:2] == ["api", "graphql"] else str(gh(args))

                self.assert_refused(Hooked(gh, answer), "the mixing rule cannot be checked on PR #12")


class Mixing(unittest.TestCase):
    def test_merges_from_main_dependabot_and_the_prs_own_commits_are_not_mixing(self) -> None:
        main_merge = {"oid": "1" * 40, "messageHeadline": "Merge remote-tracking branch 'origin/main' into x"}
        bump = {"oid": "2" * 40, "messageHeadline": "Bump x from 1 to 2"}
        gh = fake(["www/index.html"])
        gh.pr["commits"] = [main_merge, bump, {"oid": "3" * 40, "messageHeadline": "own"}]
        gh.others = [
            {"number": 9, "author": {"login": "lnevo"}, "commits": [main_merge]},
            {"number": 10, "author": {"login": "app/dependabot"}, "commits": [bump]},
        ]
        code, out = land(gh)
        self.assertEqual(code, 0, out)

    def test_a_commit_moved_onto_the_pr_after_arming_is_refused(self) -> None:
        shared = {"oid": "e" * 40, "messageHeadline": "other"}
        gh = fake(["www/index.html"], body=REVIEWED)
        gh.others = [{"number": 9, "author": {"login": "lnevo"}, "commits": [shared]}]
        moved = BASE.new_head(BASE.NEW_HEAD)
        gh.polls = [moved, CLEAN, MERGED]

        def later(args: list[str]) -> str:
            if args[:2] == ["pr", "view"] and gh.armed:
                gh.pr["commits"] = [shared]
            return str(gh(args))

        buf = io.StringIO()
        with contextlib.redirect_stdout(buf):
            code = BASE.lander(Hooked(gh, later)).land(12, watch_main=False)
        self.assertEqual(code, 1, buf.getvalue())
        self.assertIn("of another open PR", buf.getvalue())
        self.assertIn("auto-merge turned off", buf.getvalue())


class Warned(unittest.TestCase):
    def assert_warned(self, gh: Any, *words: str) -> str:
        code, out = land(gh)
        self.assertEqual(code, 0, out)
        self.assertIn("WARNING: PR #12 changes", out)
        for w in words:
            self.assertIn(w, out)
        self.assertIsNotNone(gh.merge_call(), "a missing review line never stops the land")
        return out

    def test_risky_paths_without_a_review_line_land_with_a_warning_naming_them(self) -> None:
        gh = fake(["factory/agent/land.py", "www/index.html", "Makefile", ".claude/hooks/guard.py"], body="Lane x")
        out = self.assert_warned(gh, "PR #12 changes .claude/hooks/guard.py, Makefile, factory/agent/land.py and")
        self.assertIn(f"'{LAND.REVIEWED_EXAMPLE}'", out)
        self.assertNotIn("www/index.html", out.split("changes", 1)[1].split("and its")[0])

    def test_the_warning_is_a_note_event_for_the_portal(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            gh = fake(["factory/agent/land.py"], body="Lane x")
            with contextlib.redirect_stdout(io.StringIO()):
                BASE.lander(gh, events=True, events_folder=Path(tmp)).land(12, watch_main=False)
            notes = [
                json.loads(line)
                for f in Path(tmp).glob("*.jsonl")
                for line in f.read_text(encoding="utf-8").splitlines()
                if '"note"' in line
            ]
        self.assertEqual(len(notes), 1, notes)
        self.assertEqual(notes[0]["pr"], 12)
        self.assertIn("changes factory/agent/land.py and its description has no review line", notes[0]["text"])

    def test_each_risky_prefix_warns(self) -> None:
        for path in (
            ".claude/agents/tool-fixer.md",
            ".claude/settings.json",
            ".claude/workflows/lane.js",
            "wiki/rulings.toml",
            ".github/workflows/check.yml",
            "factory/ci/changed_kind.py",
            "tools/hosts/sync.sh",
            "tools/hartlib/src/hartlib/root.py",
            "jmri/build/schematic/draw.py",
            "www/scripts/deploy_hartrailroad.sh",
            "jmri/layouts/hart/output/tables.xml",
            "cats/panels/hart.xml",
            "factory/pipeline/map/domains.toml",
            "factory/audit/boundaries_baseline.csv",
            "factory/check.sh",
            "factory/mk/work.mk",
        ):
            with self.subTest(path=path):
                self.assert_warned(fake([path]), f"changes {path} and")

    def test_a_reviewed_line_without_a_count_of_findings_warns(self) -> None:
        for line in ("Reviewed: yes", "Reviewed: none", "Reviewed: no findings", "Reviewed: findings fixed"):
            with self.subTest(line=line):
                self.assert_warned(fake(["factory/agent/land.py"], body=f"Lane x\n{line}"), "no review line")

    def test_the_example_line_land_prints_does_not_count(self) -> None:
        self.assert_warned(fake(["factory/agent/land.py"], body=f"Lane x\n{LAND.REVIEWED_EXAMPLE}\n"), "no review line")

    def test_reviewed_mid_line_does_not_count(self) -> None:
        self.assert_warned(fake(["factory/ci/x.py"], body="Not Reviewed: 0 findings"), "no review line")

    def test_a_file_past_the_first_hundred_is_read(self) -> None:
        paths = [f"www/p{i}.html" for i in range(150)] + ["factory/ci/late.py"]
        self.assert_warned(fake(paths), "changes factory/ci/late.py and")

    def test_a_rename_out_of_a_risky_folder_counts_its_old_path(self) -> None:
        gh = fake([{"path": "www/moved.py", "previous_filename": "factory/agent/moved.py"}])
        self.assert_warned(gh, "changes factory/agent/moved.py and")

    def test_dependabot_under_github_warns(self) -> None:
        for login in LAND.DEPENDABOT:
            with self.subTest(login=login):
                self.assert_warned(fake([".github/workflows/check.yml"], login=login), "changes .github/")


class AfterArming(unittest.TestCase):
    def test_a_push_of_a_risky_path_after_arming_warns_once_and_lands(self) -> None:
        moved = {**BASE.new_head(BASE.NEW_HEAD), "files": [{"path": "factory/agent/land.py"}]}
        gh = fake(["www/index.html"], body="Lane x")
        gh.polls = [moved, CLEAN, MERGED]
        code, out = land(gh)
        self.assertEqual(code, 0, out)
        self.assertEqual(out.count("WARNING: PR #12 changes factory/agent/land.py"), 1, out)
        self.assertNotIn(["pr", "merge", "12", "--disable-auto"], gh.calls)
        self.assertIn("Merged #12", out)

    def test_a_reviewed_push_after_arming_lands(self) -> None:
        moved = {**BASE.new_head(BASE.NEW_HEAD), "files": [{"path": "factory/agent/land.py"}]}
        gh = fake(["www/index.html"], body=REVIEWED)
        gh.polls = [moved, MERGED]
        code, out = land(gh)
        self.assertEqual(code, 0, out)
        self.assertNotIn("WARNING: PR", out)
        self.assertEqual(sum(c[:2] == ["api", "--paginate"] for c in gh.calls), 2, "read again when the head moved")

    def test_a_network_error_on_a_head_move_is_retried_not_refused(self) -> None:
        moved = {**BASE.new_head(BASE.NEW_HEAD), "files": [{"path": "www/index.html"}]}
        gh = fake(["www/index.html"])
        gh.polls = [moved, moved, MERGED]
        flaky = FlakyFiles(gh, fail_on=2)
        buf = io.StringIO()
        with contextlib.redirect_stdout(buf):
            code = BASE.lander(flaky).land(12, watch_main=False)
        self.assertEqual(code, 0, buf.getvalue())
        self.assertIn("checked again at the next poll", buf.getvalue())
        self.assertEqual(sum(c[:2] == ["api", "--paginate"] for c in gh.calls), 2, "the failed read is retried")


class Lands(unittest.TestCase):
    def assert_lands(self, gh: Any) -> None:
        code, out = land(gh)
        self.assertEqual(code, 0, out)
        self.assertIsNotNone(gh.merge_call())

    def test_a_reviewed_line_lets_a_risky_pr_land(self) -> None:
        self.assert_lands(fake(["factory/agent/land.py"], body=f"Lane x\n\n## Update\n\n{REVIEWED}\n"))

    def test_the_lane_workflow_line_counts(self) -> None:
        line = "Reviewed: high review in the lane workflow, 0 finding(s), 0 fixed after finding-verifier"
        self.assert_lands(fake(["tools/hosts/x.sh"], body=line))

    def test_docs_under_a_risky_folder_need_no_review(self) -> None:
        self.assert_lands(fake(["factory/agent/AGENTS.md", ".github/pull_request_template.md", "wiki/home.md"]))

    def test_dependabot_outside_github_needs_no_review(self) -> None:
        for login in LAND.DEPENDABOT:
            with self.subTest(login=login):
                self.assert_lands(fake(["tools/hartlib/requirements.txt", "www/package.json"], login=login))

    def test_other_paths_need_no_review(self) -> None:
        self.assert_lands(fake(["www/index.html", "factory/audit/x.py", "wiki/home.md"]))

    def test_view_asks_for_body_and_author(self) -> None:
        self.assertTrue({"body", "author"} <= set(LAND.VIEW.split(",")))


class SharedList(unittest.TestCase):
    def test_lane_workflow_risky_list_is_the_same_set(self) -> None:
        text = (ROOT / ".claude/workflows/lane.js").read_text(encoding="utf-8")
        found = re.search(r"const RISKY = \[(.*?)\]", text, re.S)
        assert found, "lane.js has no RISKY list"
        lane = set(re.findall(r"['\"]([^'\"]+)['\"]", found.group(1)))
        self.assertEqual(lane, set(LAND.risky_paths(ROOT)), "lane.js's RISKY and risky_paths.csv differ")

    def test_a_missing_or_empty_list_refuses_every_pr(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            for text, words in (("", "cannot be read"), ("prefix,why\n", "names no path")):
                if text:
                    (root / LAND.RISKY).parent.mkdir(parents=True, exist_ok=True)
                    (root / LAND.RISKY).write_text(text, encoding="utf-8")
                with self.subTest(words=words):
                    gh = fake(["www/index.html"])
                    buf = io.StringIO()
                    with contextlib.redirect_stdout(buf):
                        code = BASE.lander(gh, root=root).land(12, watch_main=False)
                    self.assertEqual(code, 1, buf.getvalue())
                    self.assertIn(words, buf.getvalue())
                    self.assertIsNone(gh.merge_call())


class LaneLine(unittest.TestCase):
    # why: P-L47; #1781's body began "Lane: P-L44", so its merge event named no lane and the ETA stood
    def run_job(self, gh: Any) -> tuple[int, str, list[dict[str, Any]]]:
        with tempfile.TemporaryDirectory() as tmp:
            lnd = BASE.lander(gh, events=True, events_folder=Path(tmp) / "events", housekeeping=lambda root, **kw: [])
            buf = io.StringIO()
            with contextlib.redirect_stdout(buf):
                code = LAND.run_job(lnd, 12, log_dir=Path(tmp) / "land")
            evs = [json.loads(x) for f in (Path(tmp) / "events").glob("*.jsonl") for x in f.read_text().splitlines()]
        return code, buf.getvalue(), evs

    def test_a_lane_line_with_no_project_refuses_and_merges_nothing(self) -> None:
        gh = fake(["www/index.html"], body=f"Lane: P-L44\n\n{REVIEWED}")
        code, out, evs = self.run_job(gh)
        self.assertEqual(code, 1, out)
        self.assertIn("PR #12: the PR body starts 'Lane: P-L44'", out)
        self.assertIsNone(gh.merge_call())
        self.assertEqual([e["kind"] for e in evs], ["land"])

    def test_the_brief_lane_line_goes_on_the_merge_event(self) -> None:
        gh = fake(["www/index.html"], body=f"Lane: process-reset P-L44\n\n{REVIEWED}")

        def with_open_list(args: list[str]) -> str:
            return "[]" if args[:4] == ["pr", "list", "--state", "open"] else str(gh(args))

        code, out, evs = self.run_job(with_open_list)
        self.assertEqual(code, 0, out)
        merge = next(e for e in evs if e["kind"] == "merge")
        self.assertEqual(("process-reset", "P-L44", ""), (merge["project"], merge["lane"], merge.get("lane_open", "")))


if __name__ == "__main__":
    unittest.main()
