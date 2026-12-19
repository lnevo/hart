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
        self.assertEqual(resolver().branch("worktree-agent-abc12").topic, "abc12")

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
        self.assertEqual(r.branch("agent/claude/status-portal-fix").project, "")
        self.assertEqual(r.pr(pr("zzz", "agent/claude/status-portal-fix")).project, "")
        named = owners.Resolver(PAGES, lambda _p: ("status-portal", "A1"), None, old)
        self.assertEqual(named.pr(pr("zzz")).project, "status-portal")

    def test_a_tree_on_an_archived_slug_branch_stays_a_one_off(self) -> None:
        old = {"status-portal": "# Old\n\nStatus: done\n"}
        tree = unowned.Tree(
            folder="/w/status-portal-x", branch="agent/claude/status-portal-x", started="2026-12-11T08:00:00-05:00"
        )
        projects = work.build_projects([], [], PAGES, old, now=NOW, trees=[tree])
        self.assertNotIn("status-portal", [p.id for p in projects if p.lanes])
        self.assertTrue(all(p.status == "running" for p in projects if p.lanes), [(p.id, p.status) for p in projects])


class Build(unittest.TestCase):
    def built(self, prs: list[dict[str, Any]], files: dict[int, list[str]] | None = None) -> list[Any]:
        full = [
            {"state": "OPEN", "createdAt": "2026-12-11T08:00:00-05:00", "mergedAt": None, "closedAt": None,
             "url": "u", "isDraft": False, "statusCheckRollup": [], **p}
            for p in prs
        ]  # fmt: skip
        fn = (lambda n: (files or {}).get(n, [])) if files is not None else None
        return work.build_projects([], full, PAGES, now=NOW, files=fn)

    def test_an_unowned_pr_lands_in_its_project_and_the_rest_are_one_offs(self) -> None:
        projects = self.built(
            [pr("a", "agent/claude/site-index-x", number=1), pr("b", "agent/claude/zzz", number=2), pr("c", "agent/claude/yyy", number=3)],
            {3: ["www/index/a.html", "www/index/b.html"]},
        )  # fmt: skip
        got = {p.id: [ln.id for ln in p.lanes] for p in projects}
        self.assertEqual(got["site-index"], ["U-1", "U-3"])
        self.assertEqual(got["one-off-b"], ["U-2"])
        self.assertNotIn(unowned.ID, got)
        (one,) = [p for p in projects if p.id == "one-off-b"]
        self.assertEqual((one.title, one.wave), ("one-off: b", unowned.ID))

    def test_a_reconcile_event_naming_main_opens_no_second_lane(self) -> None:
        prs = [
            pr("a", "agent/claude/site-index-x", number=2751),
            pr("b", "agent/claude/zzz", number=2759),
        ]
        full = [
            {"state": "OPEN", "createdAt": "2026-12-11T08:00:00-05:00", "mergedAt": None, "closedAt": None,
             "url": "u", "isDraft": False, "statusCheckRollup": [], **p}
            for p in prs
        ]  # fmt: skip
        evs = [
            {"kind": "lane", "project": unowned.ID, "lane": f"U-{n}", "branch": "main", "at": "2026-12-11T09:00:00-05:00",
             "text": f"PR #{n} merged"}
            for n in (2751, 2759)
        ]  # fmt: skip
        projects = work.build_projects(evs, full, PAGES, now=NOW, files=lambda n: [])
        seen = [(p.id, ln.id) for p in projects for ln in p.lanes]
        self.assertEqual(len({lid for _, lid in seen}), len(seen), "a lane id repeats across projects")
        self.assertIn(("site-index", "U-2751"), seen)
        self.assertEqual([pid for pid, lid in seen if lid == "U-2759"], ["one-off-b"])

    def test_one_off_lanes_with_reconcile_events_on_main_keep_their_own_timelines(self) -> None:
        prs = [
            {"state": "OPEN", "createdAt": "2026-12-11T08:00:00-05:00", "mergedAt": None, "closedAt": None, "url": "u",
             "isDraft": False, "statusCheckRollup": [], **pr(t, f"agent/claude/{t}", number=n)}
            for t, n in (("alpha", 2759), ("beta", 2760))
        ]  # fmt: skip
        evs = [
            {"kind": "lane", "project": unowned.ID, "lane": f"U-{n}", "branch": "main", "at": "2026-12-11T09:00:00-05:00",
             "text": f"PR #{n} merged"}
            for n in (2759, 2760)
        ]  # fmt: skip
        projects = work.build_projects(evs, prs, PAGES, now=NOW, files=lambda n: [])
        groups = [p for p in projects if p.wave == unowned.ID]
        self.assertEqual(len(groups), 2)
        for p in groups:
            (ln,) = p.lanes
            self.assertNotEqual(ln.branch, "main")
            texts = [e.get("text") for e in p.timeline] if hasattr(p, "timeline") else []
            self.assertEqual(texts, [f"PR #{ln.id[2:]} merged"])


if __name__ == "__main__":
    unittest.main()
