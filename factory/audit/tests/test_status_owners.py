"""Lane F31 of wiki/projects/process-followups.md: owners for one-off work (owners.py), each rule and the build."""

from __future__ import annotations

import sys
import unittest
from datetime import datetime, timedelta, timezone
from pathlib import Path
from typing import Any

sys.path[:0] = [
    str(p / "tools/hartlib/src") for p in Path(__file__).resolve().parents if (p / "tools/hartlib/src").is_dir()
][:1] or sys.exit(f"no tools/hartlib/src above {__file__}")
import hartlib.root  # noqa: E402

hartlib.root.use("factory/status", "factory/agent", "factory/repo")
import owners  # noqa: E402
import unowned  # noqa: E402
import work  # noqa: E402

NOW = datetime(2026, 12, 11, 15, 0, tzinfo=timezone(timedelta(hours=-5)))
PAGES = {
    "lcos-standard-build": "# LCOS\n\nStatus: active\n\nFiles `jmri/lcos/` and `docs/lcos/notes.md`.\n",
    "site-index": "# Site\n\nStatus: active\n\nFiles `www/index/`.\n",
    "report-card-ratchet": "# Ratchet\n\nStatus: active\n",
}


def lane_of(pr: dict[str, Any]) -> tuple[str, str] | None:
    body = str(pr.get("body", ""))
    return ("report-card-ratchet", "B1") if "Lane B1 of report-card-ratchet" in body else None


def resolver(files: dict[int, list[str]] | None = None) -> owners.Resolver:
    return owners.Resolver(PAGES, lane_of, (lambda n: (files or {}).get(n, [])) if files is not None else None)


def pr(title: str = "PR", branch: str = "agent/claude/x", body: str = "", number: int = 1) -> dict[str, Any]:
    return {"number": number, "title": title, "headRefName": branch, "body": body}


class Rules(unittest.TestCase):
    def test_rule_1_a_lane_line_naming_a_known_page(self) -> None:
        got = resolver().pr(pr("zzz", "agent/claude/lcos-standard-build-x", "Lane B1 of report-card-ratchet"))
        self.assertEqual((got.project, got.rule), ("report-card-ratchet", "lane"), "the Lane line beats the branch")

    def test_rule_2_the_branch_name(self) -> None:
        self.assertEqual(
            resolver().pr(pr("zzz", "agent/claude/lcos-standard-build-fix")).project, "lcos-standard-build"
        )
        self.assertEqual(resolver().pr(pr("zzz", "agent/claude/fix-site-index-links")).project, "site-index")
        self.assertEqual(
            resolver().pr(pr("zzz", "agent/claude/fix-report-links")).project, "", "a part of a name is no match"
        )

    def test_rule_3_the_files_touched(self) -> None:
        files = {1: ["jmri/lcos/a.py", "jmri/lcos/b.py", "README.md"]}
        got = resolver(files).pr(pr("zzz"))
        self.assertEqual((got.project, got.rule), ("lcos-standard-build", "files"))
        self.assertEqual(resolver({1: ["jmri/lcos/a.py"]}).pr(pr("zzz")).project, "", "one file is no match")
        tie = {1: ["jmri/lcos/a.py", "jmri/lcos/b.py", "www/index/a.html", "www/index/b.html"]}
        self.assertEqual(resolver(tie).pr(pr("zzz")).project, "", "a tie is no match")
        page = {1: ["wiki/projects/site-index.md", "www/index/x.html"]}
        self.assertEqual(resolver(page).pr(pr("zzz")).project, "site-index")

    def test_rule_4_the_title(self) -> None:
        self.assertEqual(resolver().pr(pr("fix: lcos standard build gaps")).project, "lcos-standard-build")
        got = resolver().pr(pr("feat(report-card-ratchet): x"))
        self.assertEqual((got.project, got.rule), ("report-card-ratchet", "title"))
        self.assertEqual(resolver().pr(pr("fix: the ratchet")).project, "", "one word of a name is no match")

    def test_no_match_is_a_one_off_with_the_title_as_its_topic(self) -> None:
        got = resolver({}).pr(pr("fix(site): tidy the stray header.", "agent/claude/zzz"))
        self.assertEqual((got.project, got.topic, got.rule), ("", "tidy the stray header", "one-off"))
        long = resolver().pr(pr("word " * 30))
        self.assertLessEqual(len(long.topic), owners.TOPIC_MAX)
        self.assertEqual(resolver().pr(pr("", "worktree-agent-abc12")).topic, "abc12", "no title: the branch")

    def test_rules_run_in_order_and_are_repeatable(self) -> None:
        both = pr("fix: lcos standard build", "agent/claude/site-index-x")
        self.assertEqual({resolver().pr(both).project for _ in range(3)}, {"site-index"}, "branch before title")

    def test_a_bare_top_level_folder_on_a_page_is_no_project_path(self) -> None:
        pages = {"alpha": "`factory/` and `factory/status/x.py`\n", "beta": "`factory/`\n"}
        got = owners.Resolver(pages, lambda _p: None, lambda n: ["factory/ci/a.yml", "factory/ci/b.yml"])
        self.assertEqual(got.pr(pr("zzz")).project, "")
        self.assertEqual(owners.page_paths(pages), {"alpha": ["factory/status/x.py"], "beta": []})

    def test_an_archived_page_owns_no_branch_but_a_lane_line_may_name_it(self) -> None:
        old = {"status-portal": "# Old\n\nStatus: done\n"}
        r = owners.Resolver(PAGES, lambda _p: None, None, old)
        self.assertEqual(r.pr(pr("zzz", "agent/claude/status-portal-fix")).project, "")
        named = owners.Resolver(PAGES, lambda _p: ("status-portal", "A1"), None, old)
        self.assertEqual(named.pr(pr("zzz")).project, "status-portal")


def full(prs: list[dict[str, Any]]) -> list[dict[str, Any]]:
    return [
        {"state": "OPEN", "createdAt": "2026-12-11T08:00:00-05:00", "mergedAt": None, "closedAt": None,
         "url": "u", "isDraft": False, "statusCheckRollup": [], **p}
        for p in prs
    ]  # fmt: skip


def owner_of(projects: list[Any]) -> dict[str, list[str]]:
    out: dict[str, list[str]] = {}
    for p in projects:
        for ln in p.lanes:
            out.setdefault(ln.id, []).append(p.id)
    return out


class MergedProject(unittest.TestCase):
    def test_the_lane_line_on_any_line_gives_the_project_an_open_lane_has(self) -> None:
        r = resolver()
        body = "Intro line\n\nLane B1 of report-card-ratchet\nBrief: x"
        self.assertEqual(owners.merged_project(pr("zzz", "agent/claude/x", body), r), "report-card-ratchet")

    def test_an_unowned_lane_line_gives_the_one_off_id_and_no_lane_line_gives_none(self) -> None:
        r = owners.Resolver(
            PAGES, lambda p: ("unowned", "U-1") if "Lane U-1 of unowned" in str(p.get("body")) else None
        )
        got = owners.merged_project(pr("Fix the thing", "agent/claude/fix-it", "x\ny\nLane U-1 of unowned"), r)
        self.assertEqual(got, "one-off-fix-the-thing")
        self.assertEqual(owners.merged_project(pr("Fix the thing", "agent/claude/fix-it", "no lane"), r), "")


class WithProjects(unittest.TestCase):
    def merges(self) -> list[dict[str, Any]]:
        return [
            {"number": 1, "at": "2026-12-11T10:00:00"},
            {"number": 2, "at": "2026-12-11T11:00:00"},
            {"number": 3, "at": "2026-12-01T11:00:00"},
            {"title": "no number", "at": "2026-12-11T12:00:00"},
        ]

    def test_a_merge_gets_its_project_from_the_read_then_the_late_search_and_a_gap_stays_plain(self) -> None:
        body = "x\ny\nLane B1 of report-card-ratchet"
        prs = [{**pr("a", "b", body, 1), "state": "MERGED"}]
        asked: list[Any] = []

        def late(since: Any) -> list[dict[str, Any]]:
            asked.append(since)
            return [{**pr("c", "d", body, 2), "state": "MERGED"}]

        got = work.with_projects(self.merges(), prs, resolver(), NOW, late)
        self.assertEqual([m.get("project") for m in got], ["report-card-ratchet", "report-card-ratchet", None, None])
        self.assertEqual(len(asked), 1, "one search, not one per PR")

    def test_no_search_when_the_read_has_every_recent_merge(self) -> None:
        prs = [{**pr("a", "b", "Lane B1 of report-card-ratchet", n), "state": "MERGED"} for n in (1, 2)]
        got = work.with_projects(self.merges()[:2], prs, resolver(), NOW, lambda since: self.fail("searched"))
        self.assertEqual(got[1]["project"], "report-card-ratchet")

    def test_an_empty_one_off_topic_gives_no_project(self) -> None:
        r = owners.Resolver(PAGES, lambda p: ("unowned", "U-1"))
        self.assertEqual(owners.merged_project(pr("", "", "Lane U-1 of unowned"), r), "")


class Build(unittest.TestCase):
    def built(
        self, prs: list[dict[str, Any]], files: dict[int, list[str]] | None = None, evs: list[dict[str, Any]] | None = None,
        trees: list[unowned.Tree] | None = None,
    ) -> list[Any]:  # fmt: skip
        fn = (lambda n: (files or {}).get(n, [])) if files is not None else None
        return work.build_projects(evs or [], full(prs), PAGES, now=NOW, files=fn, trees=trees)

    def test_each_rule_places_a_pr_lane_and_the_rest_are_named_one_offs(self) -> None:
        projects = self.built(
            [pr("a", "agent/claude/site-index-x", number=1), pr("b", "agent/claude/zzz", number=2),
             pr("c", "agent/claude/yyy", number=3), pr("fix: lcos standard build", "agent/claude/q", number=4),
             pr("e", "agent/claude/ww", "Lane B1 of report-card-ratchet", number=5)],
            {3: ["www/index/a.html", "www/index/b.html"]},
        )  # fmt: skip
        got = owner_of(projects)
        self.assertEqual(got, {
            "U-1": ["site-index"], "U-2": ["one-off-b"], "U-3": ["site-index"],
            "U-4": ["lcos-standard-build"], "B1": ["report-card-ratchet"],
        })  # fmt: skip
        (one,) = [p for p in projects if p.id == "one-off-b"]
        self.assertEqual((one.title, one.wave), ("one-off: b", unowned.ID))
        self.assertNotIn(unowned.ID, [p.id for p in projects])

    def test_worktree_only_lanes_and_lane_less_notes_stay_unowned(self) -> None:
        tree = unowned.Tree("site-index-x", "agent/claude/site-index-x", "2026-12-11T08:00:00-05:00")
        note = {"kind": "note", "project": unowned.ID, "text": "n", "at": "2026-12-11T09:00:00-05:00"}
        projects = self.built([pr("zzz", "agent/claude/zzz", number=2)], files={}, evs=[note], trees=[tree])
        self.assertEqual(owner_of(projects)["U-2"], ["one-off-zzz"])
        (waveless,) = [p for p in projects if p.wave == unowned.ID and p.id.startswith("unowned")]
        self.assertEqual([ln.id for ln in waveless.lanes], ["U-site-index-x"])
        self.assertEqual([e["text"] for e in waveless.timeline], ["n"])
        for p in projects:
            if p.id != waveless.id:
                self.assertNotIn("n", [e.get("text") for e in p.timeline], "a lane-less note files under no project")

    def test_reconcile_events_naming_main_make_no_second_copy_of_a_lane(self) -> None:
        prs = [pr("a", "agent/claude/site-index-x", number=2751), pr("b", "agent/claude/zzz", number=2759)]
        evs = [
            {"kind": "lane", "project": unowned.ID, "lane": f"U-{n}", "branch": "main", "at": "2026-12-11T09:00:00-05:00",
             "text": f"PR #{n} merged"}
            for n in (2751, 2759)
        ]  # fmt: skip
        projects = self.built(prs, files={}, evs=evs)
        got = owner_of(projects)
        self.assertTrue(all(len(v) == 1 for v in got.values()), got)
        self.assertEqual(got, {"U-2751": ["site-index"], "U-2759": ["one-off-b"]})
        (one,) = [p for p in projects if p.id == "one-off-b"]
        self.assertEqual([e["text"] for e in one.timeline], ["PR #2759 merged"])
        (other,) = [p for p in projects if p.id == "site-index"]
        self.assertNotIn("PR #2759 merged", [e.get("text") for e in other.timeline])

    def test_an_owner_page_with_no_built_project_gives_a_one_off(self) -> None:
        # why: paused and done pages build no project; their PR lanes get a named one-off, once
        pages = {**PAGES, "paused-page": "# P\n\nStatus: paused\n", "done-page": "# D\n\nStatus: done\n"}
        prs = [pr("fix: paused work", "agent/claude/paused-page-x", number=7),
               pr("fix: done work", "agent/claude/done-page-y", number=8)]  # fmt: skip
        built = work.build_projects([], full(prs), pages, now=NOW, files=None)
        self.assertEqual(owner_of(built), {"U-7": ["one-off-paused-work"], "U-8": ["one-off-done-work"]})
        self.assertNotIn(unowned.ID, [p.id for p in built])


if __name__ == "__main__":
    unittest.main()
