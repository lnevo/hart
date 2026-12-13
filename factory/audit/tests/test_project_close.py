"""make close-project and done projects' ETAs (wiki/projects/scores-uplift.md, S-L17)."""

from __future__ import annotations

import contextlib
import io
import os
import tempfile
import unittest
from datetime import date, datetime, timedelta
from pathlib import Path
from typing import Any
from unittest import mock

import sys

sys.path[:0] = [
    str(p / "tools/hartlib/src") for p in Path(__file__).resolve().parents if (p / "tools/hartlib/src").is_dir()
][:1] or sys.exit(f"no tools/hartlib/src above {__file__}")
import hartlib.root  # noqa: E402

hartlib.root.use("factory/agent", "factory/repo")
import eta  # noqa: E402
import events  # noqa: E402
import lanes  # noqa: E402
import project_close  # noqa: E402

NOW = datetime(2026, 12, 7, 12, 0).astimezone()
PAGE = "# Process reset\n\nStatus: active\nLead: hart-26, since 2026-12-06 20:38\n\nGoal: x\n"
RETRO = (
    "\n## Retro\n\nWhat worked:\n\n- Lanes through the workflow.\n\n"
    "What to fix, each a lane:\n\n- Stale ETAs: P-L45.\n- Dependabot stalls: #1900.\n- Nothing else: none.\n"
)
OUTCOMES = "Agent outcomes for process-reset's span: 18 lane PRs closed."


def no_outcomes(slug: str, root: Path, today: date) -> str:
    return OUTCOMES


NO_CACHE = mock.patch.dict(os.environ, {"HART_LANE_PRS": str(Path(tempfile.gettempdir()) / "hart-no-lane-prs.json")})


def setUpModule() -> None:
    NO_CACHE.start()


def tearDownModule() -> None:
    NO_CACHE.stop()


def ev(kind: str, minutes_ago: int, **fields: Any) -> dict[str, Any]:
    return {"at": (NOW - timedelta(minutes=minutes_ago)).isoformat(), "kind": kind, **fields}


def note(eta_text: str, lane: str = "", minutes_ago: int = 200) -> dict[str, Any]:
    return ev("note", minutes_ago, project="process-reset", eta=eta_text, **({"lane": lane} if lane else {}))


class ClosedText(unittest.TestCase):
    def test_an_active_page_becomes_done_and_loses_its_lead_line(self) -> None:
        self.assertEqual(
            "# Process reset\n\nStatus: done (2026-12-07)\n\nGoal: x\n", project_close.closed_text(PAGE, NOW.date())
        )

    def test_a_done_line_is_kept_as_written(self) -> None:
        page = "# P\n\nStatus: done (2026-12-06): release 1 live\nLead: hart-26, since 2026-12-06 20:38\n"
        self.assertEqual(
            "# P\n\nStatus: done (2026-12-06): release 1 live\n", project_close.closed_text(page, NOW.date())
        )

    def test_a_page_with_no_status_line_is_refused(self) -> None:
        with self.assertRaises(lanes.LaneError):
            project_close.closed_text("# P\n\nLead: hart-26, since 2026-12-06 20:38\n", NOW.date())


HOME = (
    "# Home\n\n**Active projects:** [LCOS](projects/lcos.md) · [Process reset](projects/process-reset.md) · "
    "[UX eight](projects/ux-eight.md)  \n**Open work**\n"
)


class Close(unittest.TestCase):
    def setUp(self) -> None:
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name) / "tree"
        (self.root / lanes.PROJECTS).mkdir(parents=True)
        (self.root / lanes.PROJECTS / "process-reset.md").write_text(PAGE + RETRO, encoding="utf-8")
        (self.root / project_close.HOME).write_text(HOME, encoding="utf-8")
        self.folder = Path(tmp.name) / "events"
        env = mock.patch.dict(os.environ, {"HART_EVENTS_DIR": str(self.folder)})
        env.start()
        self.addCleanup(env.stop)

    def test_a_close_rewrites_the_home_line_from_the_pages_and_a_second_close_finds_it_current(self) -> None:
        with mock.patch.object(lanes, "is_main_checkout", return_value=False):
            out = project_close.close("process-reset", self.root, NOW)
            again = project_close.close("process-reset", self.root, NOW)
        self.assertIn("  wiki/home.md: Active projects line rewritten from the pages", out)
        home = (self.root / project_close.HOME).read_text(encoding="utf-8")
        self.assertIn("**Active projects:** none  \n**Open work**", home)  # why: the trailing line break is kept
        self.assertIn("  wiki/home.md: Active projects line already current", again)

    def test_a_tree_with_no_home_page_still_closes(self) -> None:
        (self.root / project_close.HOME).unlink()
        with mock.patch.object(lanes, "is_main_checkout", return_value=False):
            out = project_close.close("process-reset", self.root, NOW)
        self.assertIn("  wiki/home.md: Active projects line already current", out)
        self.assertFalse((self.root / project_close.HOME).exists())

    def test_a_worktree_close_writes_the_page_and_logs_the_done_event(self) -> None:
        with mock.patch.object(lanes, "is_main_checkout", return_value=False):
            out = project_close.close("process-reset", self.root, NOW)
        self.assertIn("process-reset: done; its ETAs ended", out)
        text = (self.root / lanes.PROJECTS / "process-reset.md").read_text(encoding="utf-8")
        self.assertNotIn("Coordinator:", text)
        self.assertIn("Status: done (2026-12-07)", text)
        logged = list(events.read(date.min, self.folder))
        self.assertEqual(
            [("project", "process-reset", "done")], [(e["kind"], e["project"], e["status"]) for e in logged]
        )

    def test_the_main_checkout_is_refused_and_nothing_changes(self) -> None:
        with mock.patch.object(lanes, "is_main_checkout", return_value=True), self.assertRaises(lanes.LaneError):
            project_close.close("process-reset", self.root, NOW)
        self.assertEqual(PAGE + RETRO, (self.root / lanes.PROJECTS / "process-reset.md").read_text(encoding="utf-8"))
        self.assertEqual(HOME, (self.root / project_close.HOME).read_text(encoding="utf-8"))
        self.assertEqual([], list(events.read(date.min, self.folder)))


class RetroRequired(unittest.TestCase):
    def setUp(self) -> None:
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name)
        (self.root / lanes.PROJECTS).mkdir(parents=True)
        env = mock.patch.dict(os.environ, {"HART_EVENTS_DIR": str(self.root / "events")})
        env.start()
        self.addCleanup(env.stop)
        checkout = mock.patch.object(lanes, "is_main_checkout", return_value=False)
        checkout.start()
        self.addCleanup(checkout.stop)

    def refused(self, page: str) -> str:
        (self.root / lanes.PROJECTS / "process-reset.md").write_text(page, encoding="utf-8")
        err = io.StringIO()
        with contextlib.redirect_stderr(err), self.assertRaises(lanes.LaneError) as caught:
            project_close.close("process-reset", self.root, NOW, outcomes=no_outcomes, retro="miss")
        self.assertEqual(page, (self.root / lanes.PROJECTS / "process-reset.md").read_text(encoding="utf-8"))
        self.assertEqual([], list(events.read(date.min, self.root / "events")))
        self.assertIn(OUTCOMES, err.getvalue())  # why: the retro starts from the numbers
        self.assertIn(project_close.TEMPLATE, str(caught.exception))
        return str(caught.exception)

    def test_a_page_with_no_retro_is_refused_and_the_outcomes_print(self) -> None:
        self.assertIn("no ## Retro section", self.refused(PAGE))

    def test_a_retro_with_no_worked_bullet_is_refused(self) -> None:
        self.assertIn('"What worked:" has no bullet', self.refused(PAGE + "\n## Retro\n\nWhat to fix:\n\n- none\n"))

    def test_a_retro_with_no_fix_part_is_refused(self) -> None:
        self.assertIn('"What to fix:" has no bullet', self.refused(PAGE + "\n## Retro\n\nWhat worked:\n\n- lanes\n"))

    def test_a_fix_that_names_no_lane_pr_or_none_is_refused(self) -> None:
        page = PAGE + "\n## Retro\n\nWhat worked:\n\n- lanes\n\nWhat to fix:\n\n- P-L45.\n- Agents should ask sooner.\n"
        self.assertIn('names no lane id, PR (#N) or "none": Agents should ask sooner.', self.refused(page))

    def test_the_unedited_template_is_refused(self) -> None:
        got = self.refused(PAGE + "\n" + project_close.TEMPLATE)
        self.assertIn("a bullet still holds a template placeholder: <what to keep doing>", got)
        self.assertIn("placeholder: <lane id such as P-L52", got)

    def test_none_or_a_pr_inside_a_sentence_is_not_a_fix_name(self) -> None:
        fixes = ["None of the lanes was slow, but review lost two days", "none of these are tracked"]
        for item in fixes:
            page = PAGE + f"\n## Retro\n\nWhat worked:\n\n- lanes\n\nWhat to fix:\n\n- {item}\n"
            self.assertEqual(
                [f'"What to fix" names no lane id, PR (#N) or "none": {item}'], project_close.retro_problems(page)
            )
        for item in ["none", "None.", "Nothing else: none.", "review was slow: #5"]:
            page = PAGE + f"\n## Retro\n\nWhat worked:\n\n- lanes\n\nWhat to fix:\n\n- {item}\n"
            self.assertEqual([], project_close.retro_problems(page), item)

    def test_parts_written_as_h2_headings_count(self) -> None:
        retro = "## Retro\n\n## What worked:\n\n- lanes\n\n## What to fix:\n\n- P-L45\n\n## Next\n\n- x\n"
        self.assertEqual({"worked": ["lanes"], "to fix": ["P-L45"]}, project_close.retro_parts(PAGE + retro))
        self.assertEqual([], project_close.retro_problems(PAGE + retro))

    def test_bullets_after_the_retro_section_do_not_count(self) -> None:
        page = PAGE + "\n## Retro\n\nWhat worked:\n\n- lanes\n\n## Next\n\nWhat to fix:\n\n- P-L45\n"
        self.assertIn('"What to fix:" has no bullet', self.refused(page))

    def test_a_complete_retro_closes(self) -> None:
        (self.root / lanes.PROJECTS / "process-reset.md").write_text(PAGE + RETRO, encoding="utf-8")
        out = project_close.close("process-reset", self.root, NOW, outcomes=no_outcomes)
        self.assertIn("process-reset: done; its ETAs ended", out)

    def test_the_inline_form_of_the_examples_counts(self) -> None:
        retro = "## Retro\n\n- What worked: lanes went through the workflow.\n- What to fix: none.\n"
        self.assertEqual([], project_close.retro_problems(PAGE + retro))

    def test_with_no_miss_incident_or_owner_ask_a_page_without_a_retro_closes(self) -> None:
        # why: owner D1213-8412: a retro only on a miss; other lessons go to wiki/lessons.md
        (self.root / lanes.PROJECTS / "process-reset.md").write_text(PAGE, encoding="utf-8")
        out = project_close.close("process-reset", self.root, NOW, outcomes=no_outcomes)
        self.assertIn("process-reset: done; its ETAs ended", out)
        self.assertTrue(any("lessons go in wiki/lessons.md" in line for line in out), out)

    def test_a_retro_the_page_holds_without_a_reason_is_still_checked(self) -> None:
        page = PAGE + "\n## Retro\n\nWhat worked:\n\n- lanes\n\nWhat to fix:\n\n- Agents should ask sooner.\n"
        (self.root / lanes.PROJECTS / "process-reset.md").write_text(page, encoding="utf-8")
        with contextlib.redirect_stderr(io.StringIO()), self.assertRaises(lanes.LaneError):
            project_close.close("process-reset", self.root, NOW, outcomes=no_outcomes)

    def test_more_than_three_fixes_are_refused_and_none_does_not_count(self) -> None:
        four = "".join(f"- fix {n}: #{n}\n" for n in range(1, 5))
        page = PAGE + f"\n## Retro\n\nWhat worked:\n\n- lanes\n\nWhat to fix:\n\n{four}"
        self.assertIn(
            '"What to fix" has 4 fixes; keep at most 3 and put the rest in wiki/lessons.md', self.refused(page)
        )
        three = "".join(f"- fix {n}: #{n}\n" for n in range(1, 4)) + "- Nothing else: none.\n"
        self.assertEqual(
            [], project_close.retro_problems(PAGE + f"\n## Retro\n\nWhat worked:\n\n- l\n\nWhat to fix:\n\n{three}")
        )

    def test_the_retro_reason_is_one_of_miss_incident_or_owner(self) -> None:
        with contextlib.redirect_stderr(io.StringIO()), self.assertRaises(SystemExit):
            project_close.main(["process-reset", "--retro", "lesson"])
        with mock.patch.object(project_close, "close", return_value=["ok"]) as close, mock.patch("builtins.print"):
            with mock.patch.object(lanes, "require_project", side_effect=lambda slug: slug):
                self.assertEqual(0, project_close.main(["process-reset", "--retro", "incident"]))
        close.assert_called_once_with("process-reset", retro="incident")

    def test_a_page_already_done_is_not_held_to_the_retro(self) -> None:
        page = "# P\n\nStatus: done (2026-12-06)\n\nGoal: x\n"
        (self.root / lanes.PROJECTS / "process-reset.md").write_text(page, encoding="utf-8")
        project_close.close("process-reset", self.root, NOW, outcomes=no_outcomes)
        self.assertEqual(page, (self.root / lanes.PROJECTS / "process-reset.md").read_text(encoding="utf-8"))


class OutcomesText(unittest.TestCase):
    def test_the_span_runs_from_the_page_added_day(self) -> None:
        seen: dict[str, Any] = {}

        def collect(**kw: Any) -> dict[str, Any]:
            seen.update(kw)
            return {"days": kw["days"], "turn_limits": {"total": 3}}

        with (
            mock.patch.object(project_close, "first_day", return_value=date(2026, 12, 4)),
            mock.patch.object(project_close.agent_outcomes, "collect", collect),
        ):
            text = project_close.outcomes_text("process-reset", Path("."), NOW.date())
        self.assertEqual(4, seen["days"])
        self.assertIn("process-reset's span, 2026-12-04 (page added) to 2026-12-07", text)
        self.assertIn("3 turn-limit stops", text)

    def test_with_no_start_day_it_counts_the_last_seven_days_and_says_so(self) -> None:
        with (
            mock.patch.object(project_close, "first_day", return_value=None),
            mock.patch.object(project_close.agent_outcomes, "collect", lambda **kw: {"days": kw["days"]}),
        ):
            text = project_close.outcomes_text("process-reset", Path("."), NOW.date())
        self.assertIn("the last 7 days; the page's start is not in git", text)


class DoneProjectEtas(unittest.TestCase):
    def test_a_done_event_ends_the_project_and_lane_etas(self) -> None:
        evs = [note("09:19"), note("10:00", "P-L1"), ev("project", 100, project="process-reset", status="done")]
        self.assertEqual({}, lanes.open_etas(evs, NOW, {}))
        self.assertEqual([], eta.late_lines(NOW, evs))

    def test_an_eta_noted_after_the_done_event_still_counts(self) -> None:
        evs = [ev("project", 300, project="process-reset", status="done"), note("09:19")]
        self.assertEqual(1, len(eta.late_lines(NOW, evs)))

    def test_orient_skips_a_project_whose_page_is_done(self) -> None:
        evs = [note("09:19")]
        self.assertIn("process-reset: ETA passed (project 09:19)", eta.late_lines(NOW, evs)[0])
        self.assertEqual([], eta.late_lines(NOW, evs, done={"process-reset"}))

    def test_done_slugs_reads_each_pages_status(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            (root / lanes.PROJECTS).mkdir(parents=True)
            (root / lanes.PROJECTS / "a.md").write_text("# A\n\nStatus: done (2026-12-07)\n", encoding="utf-8")
            (root / lanes.PROJECTS / "b.md").write_text("# B\n\nStatus: active\n", encoding="utf-8")
            self.assertEqual({"a"}, lanes.done_slugs(root))


if __name__ == "__main__":
    unittest.main()
